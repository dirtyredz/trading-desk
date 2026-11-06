"""Narrow store seams: what the signal consumers may ask of durable storage.

signals/ depends on contracts/ only. runtime/ wires the concrete storage stores, which satisfy
these protocols structurally; tests may pass the same stores or fakes.
"""

from contextlib import AbstractContextManager
from datetime import datetime
from decimal import Decimal
from typing import Any, Protocol

from trading_desk.contracts.gates import AdmissionCheck, BudgetKind, Reservation, Usage
from trading_desk.contracts.ingestion import (
    Appended,
    EventEnvelope,
    FeedGap,
    FeedState,
    Observation,
)
from trading_desk.contracts.opportunities import NewsFacts, Opportunity
from trading_desk.contracts.watchers import ScheduleSlot, Trigger


class UnitOfWork(Protocol):
    """One write transaction; everything a step writes inside it commits together."""

    def transaction(self) -> AbstractContextManager[None]: ...


class JournalConsumer(Protocol):
    """Read the observation journal after a named consumer's durable checkpoint."""

    def read(
        self, after: int = 0, limit: int = 500, kind: str | None = None
    ) -> list[Observation]: ...
    def offset(self, consumer: str) -> int: ...
    def advance(self, consumer: str, seq: int, at: datetime) -> None: ...


class NewsJournal(JournalConsumer, Protocol):
    def news(self, seq: int) -> EventEnvelope: ...
    def revisions(self, provider: str, article_id: str) -> list[tuple[str, datetime, int]]: ...


class NewsWriter(Protocol):
    def append_news(
        self, envelope: EventEnvelope, raw: bytes, written_at: datetime
    ) -> Appended: ...


class GapReader(Protocol):
    def gaps(self, feed: str | None = None, open_only: bool = False) -> list[FeedGap]: ...


class FeedLedger(GapReader, Protocol):
    """Feed recovery state and gap records."""

    def state(self, feed: str, now: datetime) -> FeedState: ...
    def save(self, state: FeedState) -> None: ...
    def open_gap(self, feed: str, generation: int, cause: str, started_at: datetime) -> int: ...
    def close_gaps(
        self, feed: str, ended_at: datetime, recovery: str, unresolved: str | None = None
    ) -> int: ...
    def record_loss(
        self, feed: str, generation: int, cause: str, at: datetime, unresolved: str
    ) -> int: ...


class OpportunityLedger(Protocol):
    def put_facts(self, facts: NewsFacts) -> bool: ...
    def put(self, opportunity: Opportunity, at: datetime) -> bool: ...


class WatcherLedger(Protocol):
    """Versioned watcher state, the trigger outbox and schedule slots."""

    def state(self, watcher: str, key: str) -> tuple[int, dict[str, Any]]: ...
    def put_state(
        self, watcher: str, key: str, version: int, state: dict[str, Any], at: datetime
    ) -> int: ...
    def emit(self, trigger: Trigger) -> bool: ...
    def record_slot(self, slot: ScheduleSlot, status: str, at: datetime) -> bool: ...
    def slots(self, session: str | None = None) -> dict[str, str]: ...


class BudgetLedger(Protocol):
    """Reservations whose admission check runs while the store holds the write lock."""

    def reserve(
        self,
        operation_id: str,
        kind: BudgetKind,
        cost: Decimal,
        now: datetime,
        check: AdmissionCheck,
    ) -> Reservation | str: ...
    def dispatch(
        self, operation_id: str, attempt_id: str, now: datetime, check: AdmissionCheck
    ) -> str | None: ...
    def settle(self, operation_id: str, actual: Decimal, now: datetime) -> Reservation: ...
    def release(self, operation_id: str, now: datetime) -> None: ...
    def usage(self, now: datetime) -> Usage: ...
