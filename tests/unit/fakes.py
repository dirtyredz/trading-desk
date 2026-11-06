"""Stateful broker fake: separates acceptance, fills and cancellation acknowledgment."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from trading_desk.config.settings import Settings
from trading_desk.contracts.decisions import Proposal, Quote
from trading_desk.contracts.events import Event
from trading_desk.contracts.execution import TERMINAL, Account, Intent, Order, Position, Session
from trading_desk.execution.service import Executor
from trading_desk.storage.database import Database
from trading_desk.storage.execution.event_store import EventStore
from trading_desk.storage.execution.execution_store import ExecutionStore
from trading_desk.storage.signals.opportunity_store import OpportunityStore

D = Decimal
NOW = datetime(2026, 11, 2, 16, tzinfo=UTC)  # 11am New York, after DST transition


class FakeBroker:
    def __init__(self) -> None:
        self.now = NOW
        self.balance = Account(
            correlation_id="a",
            account_id="paper-id",
            equity=D(25000),
            last_equity=D(25000),
            cash=D(25000),
            buying_power=D(100000),
        )
        self.book: dict[str, Order] = {}
        self.holdings: dict[str, Position] = {}
        self.submitted: list[Intent] = []
        self.canceled: list[str] = []
        self.timeout = False
        self.accept = True
        self.reject = False
        self.cancel_ack = True
        self.price = D(100)
        self.quote_at = NOW
        self.calendar = [
            Session(
                correlation_id=str(n),
                day=(NOW + timedelta(days=n)).date(),
                opens=NOW.replace(hour=14, minute=30) + timedelta(days=n),
                closes=NOW.replace(hour=21) + timedelta(days=n),
            )
            for n in range(5)
        ]

    def account(self) -> Account:
        return self.balance

    def positions(self) -> list[Position]:
        return [p for p in self.holdings.values() if p.qty != 0]

    def orders(self) -> list[Order]:
        return [o for o in self.book.values() if o.status not in TERMINAL]

    def lookup(self, client_id: str) -> Order | None:
        return self.book.get(client_id)

    def submit(self, intent: Intent) -> Order:
        assert not any(i.client_id == intent.client_id for i in self.submitted), "duplicate POST"
        self.submitted.append(intent)
        order = Order(
            correlation_id=intent.intent_id,
            order_id=intent.client_id,
            client_id=intent.client_id,
            symbol=intent.symbol,
            side=intent.side,
            qty=D(intent.qty),
            status="rejected" if self.reject else "new",
            updated_at=self.now,
        )
        if intent.kind == "protect" and not self.reject:
            order = order.model_copy(
                update={
                    "limit_price": intent.target,
                    "legs": (
                        Order(
                            correlation_id="oco-stop",
                            order_id=intent.client_id + "stop",
                            client_id=intent.client_id + "stop",
                            symbol=intent.symbol,
                            side="sell",
                            qty=D(intent.qty),
                            status="held",
                            order_type="stop",
                            stop_price=intent.stop,
                            updated_at=self.now,
                        ),
                    ),
                }
            )
        if self.accept:
            self.book[intent.client_id] = order
        if self.timeout:
            raise TimeoutError("synthetic ambiguous timeout")
        return order

    def cancel(self, order_id: str) -> None:
        self.canceled.append(order_id)
        if not self.cancel_ack:
            return
        for key, order in list(self.book.items()):
            # Cancelling a parent cancels its legs at Alpaca (AMD incident); a leg cancel hits
            # only that leg here.
            legs = tuple(
                leg.model_copy(update={"status": "canceled"})
                if order_id in {leg.order_id, order.order_id}
                else leg
                for leg in order.legs
            )
            self.book[key] = order.model_copy(
                update={
                    "status": "canceled" if order.order_id == order_id else order.status,
                    "legs": legs,
                    "updated_at": self.now,
                }
            )

    def sessions(self, start: date, end: date) -> list[Session]:
        return [s for s in self.calendar if start <= s.day <= end]

    def quote(self, symbol: str) -> Quote:
        return Quote(
            correlation_id=symbol, symbol=symbol, at=self.quote_at, bid=self.price, ask=self.price
        )

    def fill(self, intent: Intent, qty: int, protection: bool = False) -> None:
        order = self.book[intent.client_id]
        legs: tuple[Order, ...] = ()
        if protection:
            legs = tuple(
                Order(
                    correlation_id="leg",
                    order_id=intent.client_id + kind,
                    client_id=intent.client_id + kind,
                    symbol=intent.symbol,
                    side="sell",
                    qty=D(qty),
                    status="new",
                    order_type=kind,
                    stop_price=intent.stop if kind == "stop" else None,
                    limit_price=intent.target if kind == "limit" else None,
                    updated_at=self.now,
                )
                for kind in ("stop", "limit")
            )
        delta = D(qty) - order.filled_qty
        self.book[intent.client_id] = order.model_copy(
            update={
                "filled_qty": D(qty),
                "filled_notional": D(qty) * intent.limit,
                "status": "filled" if qty == intent.qty else "partially_filled",
                "updated_at": self.now,
                "legs": legs,
            }
        )
        old = self.holdings.get(intent.symbol)
        quantity = (old.qty if old else D(0)) + (delta if intent.side == "buy" else -delta)
        self.holdings[intent.symbol] = Position(
            correlation_id="pos",
            symbol=intent.symbol,
            qty=quantity,
            market_value=quantity * self.price,
        )


class Rig:
    def __init__(self, root: Path):
        self.root = root
        self.db = Database(root / "test.sqlite3")
        self.store = ExecutionStore(self.db)
        self.events = EventStore(self.db)
        self.opportunities = OpportunityStore(self.db)
        self.settings = Settings(
            expected_account_id="paper-id", universe=("AAA", "BBB", "CCC", "DDD")
        )
        self.broker = FakeBroker()
        self.executor = Executor(
            self.settings,
            self.store,
            self.events,
            self.broker,
            clock=lambda: self.broker.now,
            opportunities=self.opportunities,
        )
        self.events.put(
            Event(
                correlation_id="e",
                event_id="e",
                provider="benzinga",
                revision="1",
                published_at=NOW - timedelta(minutes=15),
                received_at=NOW - timedelta(minutes=15),
                symbols=self.settings.universe,
                category="earnings",
                primary=True,
                quantified=True,
                raw="EPS 1.10 vs estimate 1.00; revenue 2.02B vs 2B",
            )
        )

    def proposal(self, symbol: str = "AAA", identifier: str = "p") -> Proposal:
        return Proposal(
            correlation_id=identifier,
            proposal_id=identifier,
            event_id="e",
            symbol=symbol,
            expires_at=NOW + timedelta(hours=8),
        )

    def restart(self) -> None:
        self.db.close()
        self.db = Database(self.root / "test.sqlite3")
        self.store = ExecutionStore(self.db)
        self.events = EventStore(self.db)
        self.opportunities = OpportunityStore(self.db)
        self.executor = Executor(
            self.settings,
            self.store,
            self.events,
            self.broker,
            clock=lambda: self.broker.now,
            opportunities=self.opportunities,
        )
