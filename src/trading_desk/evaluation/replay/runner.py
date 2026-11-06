"""Offline replay: the same supervisor, executor, strategy, watchers and gates, in virtual time.

Scratch storage only (a new directory; never the live desk database), recorded broker
responses only, and outbound network refused. Each recorded process lifetime (split at
`restart` markers) gets a fresh executor and pipeline over the same scratch database. In each
cycle's background step the inputs persisted before the next recorded cycle are journaled
with their original times, then the pipeline runs: operational replay never sees an input
before the instant the live desk had it. SIP enrichment is not an operational input.
"""

import socket
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from trading_desk.config.gates import GatePolicy
from trading_desk.config.settings import Settings
from trading_desk.config.strategy import StrategyPolicy
from trading_desk.contracts.watchers import CalendarSnapshot, DailyPlan
from trading_desk.evaluation.replay.clock import Cycle, VirtualClock, segments
from trading_desk.evaluation.replay.fixture import Fixture
from trading_desk.evaluation.replay.latency import summarize
from trading_desk.evaluation.replay.recorded_broker import RecordedBroker
from trading_desk.execution.service import Executor
from trading_desk.runtime.pipeline import build_pipeline
from trading_desk.runtime.supervisor import run
from trading_desk.storage.database import Database
from trading_desk.storage.execution.event_store import EventStore
from trading_desk.storage.execution.execution_store import ExecutionStore
from trading_desk.storage.ingestion.blob_store import BlobStore
from trading_desk.storage.ingestion.feed_store import FeedStore
from trading_desk.storage.ingestion.ingestion_store import IngestionStore
from trading_desk.storage.recording_store import RecordingStore, logical_state
from trading_desk.storage.signals.opportunity_store import OpportunityStore
from trading_desk.storage.signals.watcher_store import WatcherStore

# A cycle's background step persists inputs shortly after the cycle starts; anything written
# later than this would let replay see an input before the live desk had it.
LOOK_AHEAD = timedelta(seconds=60)
COMPARED = (
    "intents",
    "orders",
    "fills",
    "activity",
    "consumer_offsets",
    "feed_gaps",
    "news_facts",
    "opportunities",
    "opportunity_dispositions",
    "gate_dedupe",
    "gate_jobs",
    "gate_cooldowns",
    "gate_transitions",
    "budget_reservations",
    "trigger_outbox",
    "schedule_slots",
    "watcher_state",
)


class ReplayError(RuntimeError):
    """Replay refused to run (unsafe storage) or diverged from the recording."""


@contextmanager
def no_network() -> Iterator[None]:
    """Refuse every outbound connection for the duration of the replay."""

    def refuse(*args: object, **kwargs: object) -> None:
        raise ReplayError("network access is forbidden during replay")

    saved = (socket.socket.connect, socket.create_connection, socket.getaddrinfo)
    socket.socket.connect = refuse  # type: ignore[method-assign]
    socket.create_connection = refuse  # type: ignore[assignment]
    socket.getaddrinfo = refuse  # type: ignore[assignment]
    try:
        yield
    finally:
        socket.socket.connect, socket.create_connection, socket.getaddrinfo = saved  # type: ignore[method-assign]


def _inputs(fixture: Fixture) -> list[tuple[datetime, int, str, dict[str, Any]]]:
    """Observations at their durable-write time, gap opens/closes at their own times."""
    items: list[tuple[datetime, int, str, dict[str, Any]]] = []
    for order, row in enumerate(fixture.observations):
        items.append((datetime.fromisoformat(row["written_at"]), order, "observation", row))
    for gap in fixture.gaps:
        opened = {**gap, "ended_at": None, "recovery": None, "unresolved": None}
        items.append((datetime.fromisoformat(gap["started_at"]), -1, "gap", opened))
        if gap["ended_at"]:
            items.append((datetime.fromisoformat(gap["ended_at"]), -1, "gap", gap))
    return sorted(items, key=lambda item: (item[0], item[1]))


def _inputs_snapshot(
    db: Database, session: str
) -> tuple[DailyPlan | None, CalendarSnapshot | None]:
    store = WatcherStore(db)
    plan = store.latest_snapshot("plan", session)
    calendar = store.latest_snapshot("calendar", session)
    return (
        DailyPlan.model_validate_json(plan) if plan else None,
        CalendarSnapshot.model_validate_json(calendar) if calendar else None,
    )


def replay(
    fixture: Fixture,
    scratch: Path,
    settings: Settings,
    strategy: StrategyPolicy,
    gates: GatePolicy,
    until: datetime | None = None,
) -> dict[str, Any]:
    """Run the fixture in `scratch` (a new, empty directory) and return the normalized output."""
    if scratch.exists() and any(scratch.iterdir()):
        raise ReplayError(f"replay scratch directory must be new or empty: {scratch}")
    state = scratch / "state"
    state.mkdir(parents=True)
    with no_network():
        db = Database(scratch / "replay.sqlite3")
        try:
            return _replay(fixture, scratch, state, db, settings, strategy, gates, until)
        finally:
            db.close()


def _replay(
    fixture: Fixture,
    scratch: Path,
    state: Path,
    db: Database,
    settings: Settings,
    strategy: StrategyPolicy,
    gates: GatePolicy,
    until: datetime | None,
) -> dict[str, Any]:
    RecordingStore(db).restore_state(fixture.initial_state)
    blobs = BlobStore(scratch / "blobs")
    for row in fixture.observations:
        if row["raw_hash"]:
            blobs.put((fixture.directory / "payloads" / str(row["raw_hash"])).read_bytes())
    journal, feeds = IngestionStore(db, blobs), FeedStore(db)
    with db.transaction():
        journal.continue_after(fixture.manifest.start_seq)
    broker = RecordedBroker(fixture.calls)
    plan, calendar = _inputs_snapshot(db, fixture.manifest.session.isoformat())
    pending = _inputs(fixture)
    lifetimes = segments(fixture.calls)
    refused: list[ReplayError] = []
    starts = sorted(c.at for lifetime in lifetimes for c in lifetime)

    def inject(now: datetime) -> None:
        later = [t for t in starts if t > now]
        upper = later[0] if later else None
        while pending and (upper is None or pending[0][0] < upper):
            at, _, kind, row = pending.pop(0)
            if until is not None and at >= until:
                pending.clear()  # replay stops here: nothing at or after `until` is visible
                return
            if at - now > LOOK_AHEAD:
                raise ReplayError(
                    f"input written at {at.isoformat()} would be visible at {now.isoformat()}; "
                    "inputs must belong to the cycle that persisted them"
                )
            with db.transaction():
                if kind == "observation":
                    journal.restore({k: v for k, v in row.items() if k != "overlay"})
                else:
                    feeds.restore_gap(row)

    for lifetime in lifetimes:
        cycles: list[Cycle] = lifetime
        clock = VirtualClock(cycles, state, until)
        if not clock.cycles:
            break
        executor = Executor(
            settings,
            ExecutionStore(db),
            EventStore(db),
            broker,
            clock=clock.now,
            opportunities=OpportunityStore(db),
        )
        # The capture's own run identity: replay output compares with the recorded run.
        run_id = f"capture:{fixture.manifest.capture_id}"
        pipeline = build_pipeline(
            executor, db, journal, settings, strategy, gates, run_id, plan, calendar
        )

        def background(now: datetime, pipeline: Any = pipeline) -> None:
            try:
                inject(now)
            except ReplayError as exc:
                refused.append(exc)  # the supervisor records and continues; replay must not
                raise
            pipeline.step(now)

        run(
            executor,
            state,
            updates=broker.updates(),
            sleep=lambda seconds: None,
            until=clock.done,
            background=background,
            clock=clock.next,
        )
        if refused:
            raise refused[0]
        error = executor.store.get("signals_error")
        if error:
            raise ReplayError(f"signal step failed during replay: {error}")
    final = logical_state(db.connection, COMPARED)
    return {
        "capture_id": fixture.manifest.capture_id,
        "designation": fixture.manifest.designation,
        "session": fixture.manifest.session.isoformat(),
        "overlays": list(fixture.overlays),
        "broker": {
            "served": broker.served,
            "unconsumed": broker.remaining() if until is None else [],
        },
        "state": final,
        "latency": summarize(fixture.observations, fixture.gaps),
    }


def differences(expected: dict[str, Any], actual: dict[str, Any]) -> list[str]:
    """Top-level and per-table differences between two replay outputs (normalized)."""
    found: list[str] = []
    for key in sorted(set(expected) | set(actual)):
        if key == "state":
            tables = set(expected.get("state", {})) | set(actual.get("state", {}))
            for table in sorted(tables):
                if expected.get("state", {}).get(table) != actual.get("state", {}).get(table):
                    found.append(f"state.{table}")
        elif expected.get(key) != actual.get(key):
            found.append(key)
    return found
