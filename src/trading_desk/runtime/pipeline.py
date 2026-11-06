"""The noncritical signal step the supervisor runs after protection, on the writer thread.

Order: ingestion persists what the read threads produced; the strategy consumer turns news
revisions into opportunities (an eligible one offers its gate job in the same transaction);
watchers consume market observations, the executor's reconciled view and due schedule slots;
the trigger outbox is handed to the gates (offer and acknowledgment commit together); expired
jobs are recorded; subscriptions follow held names and active opportunities; health is
published. Nothing here can submit an order: jobs are informational in Phase 1.
"""

import json
from collections.abc import Callable
from datetime import datetime

from trading_desk.config.gates import GatePolicy
from trading_desk.config.settings import Settings
from trading_desk.config.strategy import StrategyPolicy
from trading_desk.contracts.gates import JobKind
from trading_desk.contracts.opportunities import Opportunity
from trading_desk.contracts.watchers import CalendarSnapshot, DailyPlan, Trigger
from trading_desk.execution.service import Executor
from trading_desk.runtime.ingestion import Ingestion
from trading_desk.signals.gates.budget import Budgets
from trading_desk.signals.gates.deduplication import news_request, request
from trading_desk.signals.strategy.opportunities import OpportunityBuilder
from trading_desk.signals.watchers.runner import Watchers
from trading_desk.storage.database import Database
from trading_desk.storage.ingestion.feed_store import FeedStore
from trading_desk.storage.ingestion.ingestion_store import IngestionStore
from trading_desk.storage.signals.budget_store import BudgetStore
from trading_desk.storage.signals.gate_store import GateStore
from trading_desk.storage.signals.opportunity_store import OpportunityStore
from trading_desk.storage.signals.watcher_store import WatcherStore


def trigger_kind(trigger: Trigger, held: set[str]) -> JobKind:
    """Held names' triggers are held-position work; other configured triggers rank as
    schedules (plan levels/moves and calendar slots)."""
    if trigger.kind in {"position", "order"} or (trigger.symbol in held):
        return "held_position"
    return "schedule"


class SignalPipeline:
    def __init__(
        self,
        executor: Executor,
        db: Database,
        opportunities: OpportunityStore,
        builder: OpportunityBuilder,
        watchers: Watchers,
        outbox: WatcherStore,
        gates: GateStore,
        policy: GatePolicy,
        budgets: Budgets | None = None,
        ingestion: Ingestion | None = None,
        publish: Callable[[str, str], None] | None = None,
    ):
        self.executor, self.db, self.opportunities = executor, db, opportunities
        self.builder, self.watchers, self.outbox = builder, watchers, outbox
        self.gates, self.policy, self.budgets, self.ingestion = gates, policy, budgets, ingestion
        self.publish = publish or executor.store.set
        self.builder.on_created = self._offer_news
        self.delivered = 0

    def _offer_news(self, opportunity: Opportunity) -> None:
        job = news_request(self.policy, opportunity)
        if job is not None:
            self.gates.offer(job, opportunity.observation_cutoff)

    def deliver(self, held: set[str], now: datetime) -> int:
        """Outbox -> gates, exactly once per trigger ID even across a crash."""
        count = 0
        for trigger in self.outbox.pending():
            with self.db.transaction():
                self.gates.offer(
                    request(
                        self.policy,
                        trigger_kind(trigger, held),
                        trigger.trigger_id,
                        f"trigger:{trigger.trigger_id}",
                        trigger.symbol,
                        trigger.at,
                        trigger.deadline,
                    ),
                    now,
                )
                self.outbox.acknowledge(trigger.trigger_id, now)
            count += 1
        self.delivered += count
        return count

    def step(self, now: datetime) -> None:
        if self.ingestion is not None:
            self.ingestion.step()
        self.builder.step()
        self.watchers.market()
        positions, orders = self.executor.view
        self.watchers.holdings(positions, orders, now)
        self.watchers.schedules(self.executor.session(now), now)
        held = {p.symbol for p in positions if p.qty != 0}
        self.deliver(held, now)
        with self.db.transaction():
            self.gates.expire(now)
        if self.ingestion is not None:
            self.ingestion.resubscribe(
                held,
                [(o.symbol, o.expires_at) for o in self.opportunities.active(now) if o.expires_at],
            )
        self._health(now)

    def _health(self, now: datetime) -> None:
        values: dict[str, str] = {
            "signals_at": now.isoformat(),
            "opportunities_created": str(self.builder.created),
            "opportunities_excluded": str(self.builder.excluded),
            "triggers_emitted": str(self.watchers.emitted),
            "triggers_delivered": str(self.delivered),
        }
        if self.ingestion is not None:
            readiness = self.ingestion.readiness()
            values["ingestion_ready"] = str(readiness.entries_allowed).lower()
            values["ingestion_reasons"] = "; ".join(readiness.reasons) or "none"
            stats = self.ingestion.stats()
            values["ingestion_stats"] = json.dumps(stats, sort_keys=True)
            values["queue_depth"] = str(stats["queue_depth"])
            selection = self.ingestion.selection
            values["subscription_omitted"] = ", ".join(selection.omitted) if selection else ""
        else:
            values["ingestion_ready"] = "false"
            values["ingestion_reasons"] = "ingestion not running"
        if self.budgets is not None:
            values.update(self.budgets.pressure(now))
        for key, value in values.items():
            self.publish(key, value)


def build_pipeline(
    executor: Executor,
    db: Database,
    journal: IngestionStore,
    settings: Settings,
    strategy: StrategyPolicy,
    policy: GatePolicy,
    run_id: str,
    plan: DailyPlan | None,
    calendar: CalendarSnapshot | None,
    index_symbol: str = "SPY",
    ingestion: Ingestion | None = None,
) -> SignalPipeline:
    """The one signal stack used by record-day and by offline replay."""
    opportunities = executor.opportunities or OpportunityStore(db)
    builder = OpportunityBuilder(
        db,
        journal,
        FeedStore(db),
        opportunities,
        settings,
        strategy,
        executor.broker.sessions,  # recorded like every other broker read
    )
    outbox = WatcherStore(db)
    watchers = Watchers(db, journal, outbox, run_id, plan, calendar, index_symbol)
    return SignalPipeline(
        executor,
        db,
        opportunities,
        builder,
        watchers,
        outbox,
        GateStore(db),
        policy,
        Budgets(BudgetStore(db), policy.budget),
        ingestion,
    )
