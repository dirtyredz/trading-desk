"""Durable driver for the pure watchers, on the writer thread.

For each journaled market observation, the level/move states it changes, the triggers it
produced and the watcher's journal checkpoint commit in one transaction. Position and
schedule steps commit their state, slots and triggers the same way. Triggers go to the
outbox; the gates take them from there.
"""

from datetime import datetime, timedelta

from trading_desk.contracts.execution import Order, Position, Session
from trading_desk.contracts.market_data import MarketObservation
from trading_desk.contracts.watchers import CalendarSnapshot, DailyPlan, Trigger
from trading_desk.signals.watchers import levels, market_moves, positions, schedule
from trading_desk.storage.database import Database
from trading_desk.storage.ingestion.ingestion_store import IngestionStore
from trading_desk.storage.signals.watcher_store import WatcherStore

CONSUMER = "watcher:market"
BATCH = 500


class Watchers:
    def __init__(
        self,
        db: Database,
        journal: IngestionStore,
        store: WatcherStore,
        run_id: str,
        plan: DailyPlan | None = None,
        calendar: CalendarSnapshot | None = None,
        index_symbol: str = "SPY",
        level_cooldown: timedelta = timedelta(minutes=15),
    ):
        self.db, self.journal, self.store, self.run_id = db, journal, store, run_id
        self.plan, self.calendar, self.index_symbol = plan, calendar, index_symbol
        self.level_cooldown = level_cooldown
        self.emitted = 0

    def _emit(self, trigger: Trigger | None) -> None:
        if trigger is not None and self.store.emit(trigger):
            self.emitted += 1

    def market(self, until_seq: int | None = None) -> int:
        """Consume journaled market observations after this watcher's checkpoint."""
        handled = 0
        for row in self.journal.read(self.journal.offset(CONSUMER), BATCH, kind="market"):
            if until_seq is not None and row.seq > until_seq:
                break
            observation = MarketObservation.model_validate_json(row.payload)
            with self.db.transaction():
                for level in self.plan.levels if self.plan else ():
                    version, state = self.store.state(levels.WATCHER, levels.key(level))
                    new, trigger = levels.step(
                        level, state, observation, self.level_cooldown, self.run_id
                    )
                    if new != state:
                        self.store.put_state(
                            levels.WATCHER, levels.key(level), version, new, row.written_at
                        )
                    self._emit(trigger)
                for rule in self.plan.moves if self.plan else ():
                    key = market_moves.key(rule)
                    version, state = self.store.state(market_moves.WATCHER, key)
                    new, trigger = market_moves.step(
                        rule, state, observation, self.index_symbol, self.run_id
                    )
                    if new != state:
                        self.store.put_state(
                            market_moves.WATCHER, key, version, new, row.written_at
                        )
                    self._emit(trigger)
                self.journal.advance(CONSUMER, row.seq, row.written_at)
            handled += 1
        return handled

    def holdings(self, held: list[Position], orders: list[Order], now: datetime) -> None:
        """Reconciled positions and order statuses (the executor's latest view)."""
        with self.db.transaction():
            version, state = self.store.state(positions.WATCHER, "account")
            new, triggers = positions.step(state, held, orders, now, self.run_id)
            if new != state:
                self.store.put_state(positions.WATCHER, "account", version, new, now)
            for trigger in triggers:
                self._emit(trigger)

    def schedules(self, session: Session | None, now: datetime) -> list[tuple[str, str]]:
        """Record each due slot once: fired slots emit a trigger, late ones are missed."""
        if session is None:
            return []
        recorded = set(self.store.slots(session.day.isoformat()))
        outcomes: list[tuple[str, str]] = []
        with self.db.transaction():
            for slot, status in schedule.due(schedule.slots(session, self.calendar), recorded, now):
                if not self.store.record_slot(slot, status, now):
                    continue
                outcomes.append((slot.slot_id, status))
                if status == "fired":
                    self._emit(
                        Trigger(
                            correlation_id=slot.slot_id,
                            run_id=self.run_id,
                            trigger_id=f"schedule:{slot.slot_id}",
                            watcher="schedule",
                            kind="schedule",
                            symbol=slot.symbol,
                            at=slot.due_at,
                            deadline=slot.deadline,
                            detail=slot.kind,
                        )
                    )
        return outcomes
