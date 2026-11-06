"""Builds the checked-in synthetic replay day by recording a scripted session with fakes.

The world (fills, news, quotes, bars, a reconnect gap) is scripted per supervision cycle and
recorded through the real Recorder, RecordingBroker, supervisor and signal pipeline, with one
process restart. Regenerate the checked-in fixture with:

    uv run --locked --offline python -m tests.unit.synthetic_day tests/fixtures/scenarios

Everything is synthetic (designation `synthetic`); the stale-quote overlay is labelled.
"""

import hashlib
import json
import shutil
import sys
from collections.abc import Callable
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from tests.unit.fakes import FakeBroker
from trading_desk.config.gates import GatePolicy
from trading_desk.config.settings import Settings, load_settings
from trading_desk.config.strategy import StrategyPolicy
from trading_desk.contracts.content import canonical_json
from trading_desk.contracts.decisions import Proposal
from trading_desk.contracts.events import NEW_YORK, Event
from trading_desk.contracts.ingestion import EventEnvelope
from trading_desk.contracts.market_data import MarketObservation
from trading_desk.contracts.watchers import DailyPlan, Level, MoveRule
from trading_desk.evaluation.replay.fixture import load_fixture
from trading_desk.evaluation.replay.recorder import Recorder
from trading_desk.evaluation.replay.recording_broker import RecordingBroker
from trading_desk.evaluation.replay.runner import COMPARED, replay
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

ROOT = Path(__file__).resolve().parents[2]
DAY = date(2026, 11, 2)  # a Monday in EST, matching the fake broker's calendar
CAPTURE = "synthetic-day"
RUN = "synthetic"


def ny(hour: int, minute: int = 0, second: float = 0) -> datetime:
    whole = int(second)
    micro = round((second - whole) * 1_000_000)
    return datetime.combine(DAY, time(hour, minute, whole, micro), NEW_YORK)


def settings() -> Settings:
    return load_settings(ROOT).model_copy(update={"expected_account_id": "paper-id"})


def news(
    article_id: str,
    symbol: str,
    headline: str,
    published: datetime,
    updated: datetime,
    received: datetime,
    transport: str = "stream",
) -> tuple[EventEnvelope, bytes]:
    raw = canonical_json(
        {
            "id": article_id,
            "headline": headline,
            "symbols": [symbol],
            "source": "benzinga",
            "created_at": published.isoformat(),
            "updated_at": updated.isoformat(),
        }
    ).encode()
    envelope = EventEnvelope(
        correlation_id=f"alpaca-news:{article_id}",
        run_id=RUN,
        provider="benzinga",
        feed="alpaca-news",
        article_id=article_id,
        revision=updated.isoformat(),
        published_at=published,
        updated_at=updated,
        received_at=received,
        symbols=(symbol,),
        transport="rest" if transport == "rest" else "stream",
        headline=headline,
        content_hash=hashlib.sha256(headline.encode()).hexdigest(),
        raw_hash=hashlib.sha256(raw).hexdigest(),
    )
    return envelope, raw


def quote(symbol: str, price: str, at: datetime, acquired: datetime) -> MarketObservation:
    return MarketObservation(
        correlation_id=f"iex:{symbol}",
        run_id=RUN,
        observation_id=f"quote:{symbol}:{at.isoformat()}",
        symbol=symbol,
        feed="iex",
        kind="quote",
        purpose="live",
        event_at=at,
        acquired_at=acquired,
        available_at=acquired,
        bid=Decimal(price),
        ask=Decimal(price) + Decimal(".02"),
    )


def bar(symbol: str, at: datetime, open_: str, close: str, volume: str) -> MarketObservation:
    end = at + timedelta(minutes=1)
    return MarketObservation(
        correlation_id=f"iex:{symbol}",
        run_id=RUN,
        observation_id=f"bar:{symbol}:{at.isoformat()}",
        symbol=symbol,
        feed="iex",
        kind="bar",
        purpose="live",
        event_at=at,
        acquired_at=end,
        available_at=end,
        bar_seconds=60,
        open=Decimal(open_),
        high=max(Decimal(open_), Decimal(close)),
        low=min(Decimal(open_), Decimal(close)),
        close=Decimal(close),
        volume=Decimal(volume),
    )


PLAN = DailyPlan(
    label="owner",
    session=DAY,
    created_at=ny(9),
    expires_at=ny(16, 30),
    watchlist=("AAPL", "MSFT", "NVDA", "GOOGL"),
    levels=(Level(symbol="AAPL", price=Decimal(101), direction="above"),),
    moves=(
        MoveRule(
            symbol="SPY", window_minutes=5, threshold_pct=Decimal(".01"), min_volume=Decimal(1000)
        ),
    ),
    notes="synthetic replay day; not a strategy setting",
)
EPS = "{symbol} Q3 EPS $3.10 Beats $2.90 Estimate"

SEGMENTS = (
    (
        ny(10, 0, 10),
        ny(10, 0, 20),
        ny(10, 1, 5),
        ny(10, 5, 5),
        ny(10, 6, 5),
        ny(10, 7, 5),
        ny(10, 16, 5),
        ny(10, 55, 5),
        ny(11, 0, 5),
    ),
    (
        ny(12, 0, 5),
        ny(13, 0, 5),
        ny(14, 0, 5),
        ny(15, 0, 5),
        ny(15, 45, 5),
        ny(15, 45, 10),
        ny(16, 15, 5),
    ),
)


class World:
    """Scripted broker events before each tick and inputs persisted in each background step."""

    def __init__(self, broker: FakeBroker, db: Database, journal: IngestionStore):
        self.broker, self.db, self.journal, self.feeds = broker, db, journal, FeedStore(db)

    def before_tick(self, at: datetime) -> None:
        self.broker.now = self.broker.quote_at = at
        entry = next(i for i in self.broker.submitted if i.kind == "entry")
        if at == ny(10, 0, 10):
            self.broker.fill(entry, 5)  # partial: the desk must re-protect 5 shares
        if at == ny(15, 45, 10):
            exit_intent = next(i for i in self.broker.submitted if i.kind == "exit")
            self.broker.fill(exit_intent, exit_intent.qty)

    def persist(self, at: datetime) -> None:
        written = at + timedelta(seconds=1)
        a1 = news("a1", "MSFT", EPS.format(symbol="MSFT"), ny(10, 1), ny(10, 1), ny(10, 1, 2))
        steps: dict[datetime, list[Callable[[], Any]]] = {
            ny(10, 1, 5): [
                lambda: self.journal.append_news(*a1, written),
                lambda: self.journal.append_market(
                    quote("AAPL", "100.50", ny(10, 1, 4), ny(10, 1, 4.2)), written
                ),
            ],
            ny(10, 5, 5): [
                # The REST copy of the same revision is a duplicate; the revision is new.
                lambda: self.journal.append_news(
                    *news(
                        "a1",
                        "MSFT",
                        EPS.format(symbol="MSFT"),
                        ny(10, 1),
                        ny(10, 1),
                        ny(10, 5, 1),
                        "rest",
                    ),
                    written,
                ),
                lambda: self.journal.append_news(
                    *news(
                        "a1",
                        "MSFT",
                        EPS.format(symbol="MSFT") + " (updated)",
                        ny(10, 1),
                        ny(10, 4, 30),
                        ny(10, 5, 2),
                    ),
                    written,
                ),
                lambda: self.journal.append_market(
                    quote("AAPL", "101.20", ny(10, 5, 3), ny(10, 5, 3.1)), written
                ),
            ],
            ny(10, 6, 5): [lambda: self._gap_open(ny(10, 6, 5.5))],
            ny(10, 7, 5): [
                lambda: self._gap_close(ny(10, 7, 5.5)),
                lambda: self.journal.append_news(
                    *news(
                        "b1",
                        "NVDA",
                        EPS.format(symbol="NVDA"),
                        ny(10, 6, 30),
                        ny(10, 6, 30),
                        ny(10, 7, 1),
                        "rest",
                    ),
                    written,
                ),
                lambda: self.journal.append_market(
                    quote("SPY", "500.00", ny(10, 6, 50), ny(10, 7, 4)), written
                ),
            ],
            ny(10, 16, 5): [
                lambda n=n: self.journal.append_market(  # type: ignore[misc]
                    bar("SPY", ny(10, 10 + n), "500" if n == 0 else "506", "506", "300"), written
                )
                for n in range(5)
            ],
            ny(10, 55, 5): [
                lambda: self.journal.append_news(
                    *news(
                        "c1",
                        "MSFT",
                        EPS.format(symbol="MSFT"),
                        ny(10, 50),
                        ny(10, 50),
                        ny(10, 55, 0.000001),
                    ),
                    written,
                ),
                lambda: self.journal.append_news(
                    *news(
                        "d1",
                        "GOOGL",
                        EPS.format(symbol="GOOGL"),
                        ny(10, 50),
                        ny(10, 50),
                        ny(10, 55),
                    ),
                    written,
                ),
            ],
        }
        for step in steps.get(at, []):
            step()

    def _gap_open(self, at: datetime) -> None:
        with self.db.transaction():
            self.feeds.open_gap("alpaca-news", 2, "disconnect", at)

    def _gap_close(self, at: datetime) -> None:
        with self.db.transaction():
            self.feeds.close_gaps("alpaca-news", at, "generation 3: backfilled through 10:07:05")


def _desk(
    db: Database, broker: Any, store: ExecutionStore, clock: Callable[[], datetime]
) -> Executor:
    return Executor(
        settings(), store, EventStore(db), broker, clock=clock, opportunities=OpportunityStore(db)
    )


def record(work: Path) -> tuple[Path, dict[str, Any]]:
    """Record the scripted day; returns the capture directory and the live final state."""
    db = Database(work / "live.sqlite3")
    try:
        broker = FakeBroker()
        broker.now = broker.quote_at = ny(10)
        store = ExecutionStore(db)
        store.set("account_id", "paper-id")
        events = EventStore(db)
        events.put(
            Event(
                correlation_id="diag-1",
                event_id="diag-1",
                provider="benzinga",
                revision="1",
                published_at=ny(9, 40),
                received_at=ny(9, 40, 3),
                symbols=("AAPL",),
                category="earnings",
                primary=True,
                quantified=True,
                raw="AAPL Q3 EPS $1.10 Beats $1.00 Estimate (owner-attested diagnostic)",
            )
        )
        before = _desk(db, broker, store, lambda: broker.now)
        before.enter(
            Proposal(
                correlation_id="diag-aapl",
                proposal_id="diag-aapl",
                event_id="diag-1",
                symbol="AAPL",
                expires_at=ny(10, 5),
            ),
            ny(10),
        )
        journal = IngestionStore(db, BlobStore(work / "blobs"))
        with db.transaction():
            WatcherStore(db).snapshot(
                "plan",
                DAY.isoformat(),
                "synthetic-plan.json",
                PLAN.created_at,
                PLAN.model_dump_json(),
                "synthetic owner plan",
                ny(10, 0, 5),
            )
        recorder = Recorder(
            db, RecordingStore(db), journal, FeedStore(db), work / "recordings", "synthetic"
        )
        world = World(broker, db, journal)
        hashes = {"synthetic": "no live configuration"}
        for index, cycles in enumerate(SEGMENTS):
            start = ny(10, 0, 5) if index == 0 else ny(12)
            capture = recorder.start(DAY, hashes, start, CAPTURE)
            recording = RecordingBroker(broker, recorder.sink(CAPTURE), lambda: broker.now)
            executor = _desk(db, recording, store, lambda: broker.now)
            pipeline = build_pipeline(
                executor,
                db,
                journal,
                settings(),
                StrategyPolicy(),
                GatePolicy(),
                f"capture:{CAPTURE}",
                PLAN,
                None,
            )
            pending = list(cycles)

            def scripted(pending: list[datetime] = pending) -> datetime:
                at = pending.pop(0)
                world.before_tick(at)
                return at

            def background(at: datetime, pipeline: Any = pipeline) -> None:
                world.persist(at)
                pipeline.step(at)

            run(
                executor,
                work,
                updates=recording.drain_updates(lambda: []),
                sleep=lambda s: None,
                until=lambda pending=pending: not pending,  # type: ignore[misc]
                background=background,
                clock=recorder.cycle_clock(CAPTURE, scripted, work),
            )
        manifest = recorder.finalize(
            capture, ny(16, 40), {"sip": "not requested for the synthetic day"}
        )
        assert manifest.complete, manifest
        live = logical_state(db.connection, COMPARED)
        return Path(capture.directory), live
    finally:
        db.close()


def overlay(directory: Path) -> None:
    """The labelled synthetic fault: one 15-second-stale IEX quote at a recorded cycle."""
    stale = quote("MSFT", "410.00", ny(10, 54, 50), ny(10, 55, 5.2))
    row = {
        "type": "observation",
        "event_id": f"iex:live:{stale.observation_id}",
        "kind": "market",
        "run_id": RUN,
        "correlation_id": stale.correlation_id,
        "source": "alpaca",
        "feed": "iex",
        "event_at": stale.event_at.isoformat(),
        "received_at": stale.acquired_at.isoformat(),
        "written_at": ny(10, 55, 6).isoformat(),
        "payload_hash": hashlib.sha256(stale.model_dump_json().encode()).hexdigest(),
        "raw_hash": None,
        "payload": stale.model_dump_json(),
    }
    (directory / "overlays").mkdir(exist_ok=True)
    (directory / "overlays" / "stale-quote.jsonl").write_text(
        canonical_json(row) + "\n", encoding="utf-8"
    )


def build(target: Path, work: Path) -> Path:
    """Record, add the overlay, and write expected.json from a replay of the result."""
    captured, _ = record(work)
    destination = target / CAPTURE
    if destination.exists():
        shutil.rmtree(destination)
    shutil.copytree(captured, destination)
    overlay(destination)
    result = replay(
        load_fixture(destination), work / "golden", settings(), StrategyPolicy(), GatePolicy()
    )
    (destination / "expected.json").write_text(
        json.dumps(result, indent=1, sort_keys=True) + "\n", encoding="utf-8"
    )
    return destination


if __name__ == "__main__":
    import tempfile

    with tempfile.TemporaryDirectory() as scratch:
        print(build(Path(sys.argv[1]).resolve(), Path(scratch)))
