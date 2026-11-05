"""Sole order authority. A writer lock covers reconciliation through broker I/O."""

import hashlib
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_CEILING, Decimal
from zoneinfo import ZoneInfo

from trading_desk.accounting.fills import record_fill, total_cost
from trading_desk.broker.base import Broker, SubmissionExpired
from trading_desk.broker.errors import describe_error
from trading_desk.config.settings import Settings
from trading_desk.contracts.decisions import Proposal
from trading_desk.contracts.events import require_aware
from trading_desk.contracts.execution import TERMINAL, Account, Intent, Order, Position, Session
from trading_desk.execution.limits import capacity, entry_reasons, may_exit, submission_deadline
from trading_desk.execution.partial import attach_protection
from trading_desk.execution.protection import requires_recovery
from trading_desk.execution.reconciliation import reconcile, settled
from trading_desk.execution.session_exit import exit_deadline, overdue
from trading_desk.execution.sizing import size
from trading_desk.storage.event_store import EventStore
from trading_desk.storage.execution_store import ExecutionStore

# Supervision cadence. Each exposed tick costs ~4 REST calls (account, open orders, positions,
# one nested order read), so 2 s stays near 120 requests/minute against Alpaca's 200.
EXPOSED_POLL_SECONDS = 2.0
IDLE_POLL_SECONDS = 5.0


class Executor:
    def __init__(
        self,
        settings: Settings,
        store: ExecutionStore,
        events: EventStore,
        broker: Broker,
        clock: Callable[[], datetime] | None = None,
    ):
        self.settings, self.store, self.events, self.broker = settings, store, events, broker
        self.clock = clock or (lambda: datetime.now(UTC))
        self.store.set("ready", "0")
        self._account: Account | None = None
        self._sessions: dict[date, list[Session]] = {}
        # Positions and flattened orders from the latest refresh, for supervisors and owner
        # commands that must judge broker state without paying for a second read.
        self.view: tuple[list[Position], list[Order]] = ([], [])

    def refresh(self, now: datetime) -> tuple[list[Position], list[Order], list[str]]:
        require_aware(now)
        self._account = self.broker.account()  # one account read per refresh, shared with tick
        positions, orders, problems = reconcile(
            self.store, self.broker, self.settings, now, self._account
        )
        self.view = (positions, orders)
        return positions, orders, problems

    def kill(self, reason: str, now: datetime) -> None:
        self.store.set("kill", reason or "owner kill")  # persist before any fallible I/O
        self.store.activity("kill", now, reason)
        for intent in self.store.intents():
            if intent.kind == "entry" and intent.state not in TERMINAL:
                order = self.broker.lookup(intent.client_id)
                if order is not None and order.status not in TERMINAL:
                    self.broker.cancel(order.order_id)

    def reset_kill(self, now: datetime) -> None:
        self.tick(now)
        if self.store.get("ready") != "1":
            raise ValueError("kill reset requires successful reconciliation")
        if (
            self.store.get("loss_halt_day")
            == now.astimezone(ZoneInfo("America/New_York")).date().isoformat()
        ):
            raise ValueError("daily loss halt cannot reset this session")
        self.store.set("kill", "")
        self.store.activity("owner_reset", now, "explicit reset")

    def ingest_update(self, order: Order) -> None:
        with self.store.db.transaction():
            record_fill(self.store, order, self.settings.haircut_bps)
        self.store.set("ready", "0")  # REST must reconcile positions before authority returns

    def submit_intent(self, intent: Intent) -> Intent:
        stored = next((i for i in self.store.intents() if i.intent_id == intent.intent_id), None)
        if stored != intent or intent.state != "prepared":
            raise ValueError("submission requires an unsubmitted durable reservation")
        # Persist 'submitting' before the call. A crash/timeout has only one client ID.
        intent = intent.model_copy(update={"state": "submitting"})
        self.store.save(intent)
        try:
            if intent.kind == "entry" and (
                intent.submit_before is None or self.clock() >= intent.submit_before
            ):
                raise SubmissionExpired("entry validation expired before POST")
            self.broker.submit(intent)
        except SubmissionExpired:
            self.store.save(intent.model_copy(update={"state": "rejected"}))
            self.store.activity("rejection", self.clock(), intent.intent_id)
        except Exception:
            self.store.save(intent.model_copy(update={"state": "unknown"}))
            self.store.set("ready", "0")
            # Never retry a POST, including SDK/transport errors that look definitive.
        return next(i for i in self.store.intents() if i.intent_id == intent.intent_id)

    def enter(self, proposal: Proposal, now: datetime) -> Intent:
        require_aware(now)
        now = now.astimezone(UTC)
        existing = next(
            (i for i in self.store.intents() if i.intent_id == proposal.proposal_id), None
        )
        if existing:
            if (
                existing.symbol != proposal.symbol
                or existing.correlation_id != proposal.correlation_id
            ):
                self.kill("intent identity collision", now)
                raise ValueError("intent identity collision")
            self.store.activity("duplicate", now, proposal.proposal_id)
            if self.store.count("duplicate", now - timedelta(minutes=1)) >= 3:
                self.kill("three duplicate intent requests in one minute", now)
            return existing
        self.tick(now)
        positions, _, problems = self.refresh(now)
        account = self.broker.account()
        self.settings.verify_account(account.account_id)
        day = now.astimezone(ZoneInfo("America/New_York")).date()
        sessions = self.broker.sessions(day, day + timedelta(days=10))
        sessions = sorted((s for s in sessions if s.day >= day), key=lambda s: s.day)
        session = next((s for s in sessions if s.day == day), None)
        quote = self.broker.quote(proposal.symbol)
        now = max(now, self.clock()).astimezone(UTC)
        intents = self.store.intents()
        calendar_known = (
            self.settings.calendar_verified_through is not None
            and self.settings.calendar_verified_through >= day + timedelta(days=5)
            and proposal.symbol in self.settings.earnings_known
        )
        reasons = entry_reasons(
            self.settings,
            proposal,
            self.events.get(proposal.event_id),
            quote,
            now,
            session,
            intents,
            positions,
            bool(self.store.get("kill")),
            not problems,
            calendar_known,
        )
        if account.blocked:
            reasons.append("broker account blocked")
        if reasons or session is None:
            raise ValueError("entry denied: " + "; ".join(reasons))
        risk_settings = self.settings.model_copy(
            update={"equity": min(self.settings.equity, account.equity)}
        )
        start_equity = Decimal(
            self.store.get("start_equity:" + day.isoformat(), str(self.settings.equity))
        )
        available = capacity(
            risk_settings,
            intents,
            positions,
            session,
            account.cash,
            account.buying_power,
            start_equity,
        )
        tick = Decimal(".01") if quote.ask >= 1 else Decimal(".0001")
        price = quote.ask.quantize(tick, rounding=ROUND_CEILING)
        qty, stop, target = size(risk_settings, price, available, proposal.holding == "multi_day")
        if qty < 1:
            raise ValueError("abstain: one share exceeds risk/notional/cash/gross/turnover cap")
        intent = Intent(
            correlation_id=proposal.correlation_id,
            intent_id=proposal.proposal_id,
            client_id="td-" + hashlib.sha256(proposal.proposal_id.encode()).hexdigest()[:40],
            symbol=proposal.symbol,
            qty=qty,
            limit=price,
            stop=stop,
            target=target,
            created_at=now,
            session=day,
            cancel_at=now + timedelta(seconds=self.settings.entry_seconds),
            submit_before=submission_deadline(self.settings, proposal, quote, session),
            exit_at=exit_deadline(sessions, proposal.holding == "multi_day"),
            holding=proposal.holding,
        )
        with self.store.db.transaction():
            self.store.save(intent)
            self.store.activity("entry_attempt", now, intent.intent_id)
        self.submit_intent(intent)
        self.refresh(now)
        return next(i for i in self.store.intents() if i.intent_id == intent.intent_id)

    def reduce(self, symbol: str, now: datetime, reason: str = "emergency") -> None:
        positions, orders, _ = self.refresh(now)
        position = next((p for p in positions if p.symbol == symbol and p.qty != 0), None)
        if position is None:
            return
        entry = next(
            (
                i
                for i in reversed(self.store.intents())
                if i.symbol == symbol and i.kind == "entry" and i.closed_at is None
            ),
            None,
        )
        if reason == "discretionary" and (entry is None or entry.opened_at is None):
            raise ValueError("unknown minimum hold")
        if not may_exit(
            entry.opened_at if entry and entry.opened_at else now, now, reason, self.settings
        ):
            raise ValueError("minimum hold or invalid exit reason")
        active_exits = [
            i
            for i in self.store.intents()
            if i.kind == "exit" and i.symbol == symbol and i.state not in TERMINAL
        ]
        if active_exits:
            return  # ambiguous or working exit owns the quantity
        if any(
            i.symbol == symbol and i.state in {"prepared", "submitting", "unknown"}
            for i in self.store.intents()
        ):
            self.store.set("ready", "0")
            return
        # Cancel parents AND exits, then wait for explicit terminal confirmation.
        working = [o for o in orders if o.symbol == symbol and o.status not in TERMINAL]
        for order in working:
            try:
                self.broker.cancel(order.order_id)
            except Exception as exc:
                # Cancelling one bracket leg cancels its OCO sibling, so the next cancel can be
                # refused. Never abort before the exit: re-read the book and decide from that.
                detail = f"{order.order_id}: {describe_error(exc)}"
                self.store.activity("cancel_refused", now, detail)
        if working:
            positions, orders, _ = self.refresh(now)
            if any(o.symbol == symbol and o.status not in TERMINAL for o in orders):
                self.store.set("ready", "0")
                return
            position = next((p for p in positions if p.symbol == symbol and p.qty != 0), None)
            if position is None:
                return
        if abs(position.qty) != int(abs(position.qty)):
            self.store.set("kill", "fractional unexpected position requires owner recovery")
            return
        serial = sum(i.kind == "exit" and i.symbol == symbol for i in self.store.intents())
        identifier = f"exit-{symbol}-{serial}"
        # Market reductions must remain available when market-data reads fail.
        reference = max(Decimal(".01"), abs(position.market_value / position.qty))
        intent = Intent(
            correlation_id=identifier,
            intent_id=identifier,
            client_id="td-" + hashlib.sha256(identifier.encode()).hexdigest()[:40],
            symbol=symbol,
            kind="exit",
            side="sell" if position.qty > 0 else "buy",
            qty=int(abs(position.qty)),
            limit=reference,
            stop=reference,
            target=reference,
            created_at=now,
            session=now.astimezone(ZoneInfo("America/New_York")).date(),
            cancel_at=now + timedelta(seconds=30),
            exit_at=now,
        )
        self.store.save(intent)
        self.submit_intent(intent)

    def tick(self, now: datetime) -> None:
        positions, orders, problems = self.refresh(now)
        day = now.astimezone(ZoneInfo("America/New_York")).date()
        if day not in self._sessions:
            self._sessions = {day: self.broker.sessions(day, day)}  # one calendar read per day
        session = next((s for s in self._sessions[day] if s.day == day), None)
        if session:
            self.check_loss(session, now, self._account)
        acted = False
        if self.store.get("kill") or problems:
            self.kill(self.store.get("kill") or "reconciliation failed", now)
        for intent in self.store.intents():
            if (
                intent.kind != "entry"
                or intent.closed_at is not None
                or (intent.state in TERMINAL and intent.filled_qty == 0)
            ):
                continue
            if intent.state not in TERMINAL and now >= intent.cancel_at:
                order = self.broker.lookup(intent.client_id)
                if order and order.status not in TERMINAL:
                    self.broker.cancel(order.order_id)
                    acted = True
            position = next((p for p in positions if p.symbol == intent.symbol), None)
            if now >= intent.exit_at + timedelta(minutes=10) and position:
                self.store.set("close_breach", intent.symbol + ": flat confirmation overdue")
            if position and requires_recovery(intent, position, orders, now):
                acted = True
                if not attach_protection(self, intent, position, now):
                    self.kill("missing protection; recovery", now)
                    self.reduce(intent.symbol, now)
            elif overdue(intent, now):
                acted = True
                self.reduce(intent.symbol, now, "session")
        for position in positions:
            if position.qty < 0:
                acted = True
                self.kill("unintended short exposure", now)
                self.reduce(position.symbol, now)
        if acted:
            # Reconcile again after protective work; do not treat a submitted exit as flat.
            self.refresh(now)

    def poll_interval(self) -> float:
        """Seconds between supervision ticks: fast only while exposure or orders are live."""
        live = any(
            not (settled(i) or (i.kind == "entry" and i.state in TERMINAL and i.filled_qty == 0))
            for i in self.store.intents()
        )
        return EXPOSED_POLL_SECONDS if live else IDLE_POLL_SECONDS

    def check_loss(self, session: Session, now: datetime, account: Account | None = None) -> None:
        account = account or self.broker.account()
        key = "start_equity:" + session.day.isoformat()
        if not self.store.get(key):
            if account.last_equity <= 0:
                self.kill("missing previous-session equity", now)
                return
            self.store.set(key, str(account.last_equity))
        loss = (
            Decimal(self.store.get(key))
            - account.equity
            + total_cost(self.store, session.opens.astimezone(UTC).isoformat())
        )
        if loss >= self.settings.equity * self.settings.loss_cap:
            self.store.set("loss_halt_day", session.day.isoformat())
            self.kill("daily net marked-to-market loss halt", now)
