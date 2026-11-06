"""Owner `record-day`: the normal supervised writer with ingestion and recording enabled.

No automatic entries exist: existing positions get the usual protection and reconciliation
while news, IEX data, broker calls and supervision cycles are captured. The writer lock is
held by `open_desk`, so a second writer is refused. `finalize` runs after the close plus more
than 15 minutes: SIP enrichment, export, hash verification and the latency report.
"""

import hashlib
import json
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path

from trading_desk.broker.feeds.market_data import AlpacaMarketData
from trading_desk.broker.feeds.market_stream import IexStream
from trading_desk.broker.feeds.news import AlpacaNews
from trading_desk.broker.feeds.news_stream import NewsStream
from trading_desk.broker.throttle import BackgroundLane
from trading_desk.config.gates import load_gates
from trading_desk.config.ingestion import IngestionPolicy, load_ingestion
from trading_desk.config.strategy import load_strategy
from trading_desk.contracts.recording import CaptureSession, Manifest
from trading_desk.evaluation.replay.artifacts import config_hashes, write_atomic
from trading_desk.evaluation.replay.enrichment import enrich
from trading_desk.evaluation.replay.latency import summarize
from trading_desk.evaluation.replay.recorder import Recorder
from trading_desk.evaluation.replay.recording_broker import RecordingBroker
from trading_desk.runtime.assembly import Desk
from trading_desk.runtime.ingestion import Ingestion
from trading_desk.runtime.pipeline import build_pipeline
from trading_desk.runtime.supervisor import run
from trading_desk.signals.data.calendars import load_calendar
from trading_desk.signals.strategy.daily_plan import load_plan, problems
from trading_desk.storage.ingestion.blob_store import BlobStore
from trading_desk.storage.ingestion.feed_store import FeedStore
from trading_desk.storage.ingestion.ingestion_store import IngestionStore
from trading_desk.storage.recording_store import RecordingStore
from trading_desk.storage.signals.watcher_store import WatcherStore


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _recorder(desk: Desk) -> tuple[Recorder, IngestionStore, RecordingStore]:
    state = desk.root / "state"
    journal = IngestionStore(desk.db, BlobStore(state / "blobs"))
    recordings = RecordingStore(desk.db)
    recorder = Recorder(desk.db, recordings, journal, FeedStore(desk.db), state / "recordings")
    return recorder, journal, recordings


def _lane(desk: Desk, policy: IngestionPolicy) -> BackgroundLane:
    return BackgroundLane(desk.broker.budget, policy.background_per_minute)


def record_day(
    desk: Desk,
    session: date,
    plan_path: Path,
    once: bool = False,
    clock: Callable[[], datetime] = _utc_now,
) -> CaptureSession:
    root, state, now = desk.root, desk.root / "state", clock()
    plan = load_plan(plan_path)
    found = problems(plan, session, now, desk.settings.universe)
    if found:
        raise ValueError("morning plan rejected: " + "; ".join(found))
    calendar = load_calendar(root / "config/calendars.json")
    calendar_input = calendar if calendar.label == "owner" else None  # examples drive nothing
    recorder, journal, _ = _recorder(desk)
    hashes = config_hashes(root) | {
        "uv.lock": hashlib.sha256((root / "uv.lock").read_bytes()).hexdigest(),
        "plan": hashlib.sha256(plan_path.read_bytes()).hexdigest(),
    }
    # Inputs first, so the boundary snapshot carries the plan and calendar replay will use.
    with desk.db.transaction():
        inputs = WatcherStore(desk.db)
        inputs.snapshot(
            "plan",
            session.isoformat(),
            str(plan_path.name),
            plan.created_at,
            plan.model_dump_json(),
            "validated for this session: owner label, unexpired, universe-only",
            now,
        )
        if calendar_input is not None:
            inputs.snapshot(
                "calendar",
                session.isoformat(),
                calendar_input.source,
                calendar_input.retrieved_at,
                calendar_input.model_dump_json(),
                f"owner snapshot covering {calendar_input.coverage_start}.."
                f"{calendar_input.coverage_end}",
                now,
            )
    capture = recorder.start(session, hashes, now)
    run_id = f"capture:{capture.capture_id}"
    recording = RecordingBroker(desk.broker, recorder.sink(capture.capture_id), clock)
    executor = desk.executor(recording)
    policy = load_ingestion(root)
    key, secret = desk.secrets.key.get_secret_value(), desk.secrets.secret.get_secret_value()
    ingestion = Ingestion(
        desk.db,
        journal,
        recorder.feeds,
        policy,
        AlpacaNews(key, secret, _lane(desk, policy), run_id, policy.page_size),
        NewsStream(key, secret, run_id, policy.queue_size),
        IexStream(key, secret, run_id, policy.queue_size),
    )
    pipeline = build_pipeline(
        executor,
        desk.db,
        journal,
        desk.settings,
        load_strategy(root),
        load_gates(root),
        run_id,
        plan,
        calendar_input,
        policy.index_symbol,
        ingestion,
    )

    def background(at: datetime) -> None:
        pipeline.step(at)
        stats = desk.broker.budget.stats
        desk.store.set(
            "rest_budget",
            json.dumps(
                {
                    "requests": stats.requests,
                    "waits": stats.waits,
                    "waited_seconds": round(stats.waited_seconds, 3),
                    "deferred": stats.deferred,
                },
                sort_keys=True,
            ),
        )

    ingestion.start()
    desk.broker.updates.start()
    try:
        run(
            executor,
            state,
            once,
            updates=recording.drain_updates(desk.broker.updates.drain),
            background=background,
            clock=recorder.cycle_clock(capture.capture_id, clock, state),
        )
    finally:
        ingestion.close()
    return capture


def finalize(desk: Desk, directory: Path, clock: Callable[[], datetime] = _utc_now) -> Manifest:
    """SIP enrichment (strictly delayed), export, verification and the latency report."""
    recorder, journal, recordings = _recorder(desk)
    capture = recordings.capture(directory.name)
    if capture is None or Path(capture.directory).resolve() != directory.resolve():
        raise ValueError(f"no capture recorded for {directory}")
    session = next(
        (
            s
            for s in desk.broker.sessions(capture.session, capture.session)
            if s.day == capture.session
        ),
        None,
    )
    if session is None:
        raise ValueError(f"{capture.session} was not an exchange session")
    policy = load_ingestion(desk.root)
    rows = journal.rows(capture.start_seq, None)
    symbols = {json.loads(r["payload"])["symbol"] for r in rows if r["kind"] == "market"} | {
        policy.index_symbol
    }
    key, secret = desk.secrets.key.get_secret_value(), desk.secrets.secret.get_secret_value()
    history = AlpacaMarketData(key, secret, _lane(desk, policy), f"capture:{capture.capture_id}")
    try:
        sip = enrich(journal, history, symbols, session, clock())
    finally:
        history.close()
    omitted = desk.store.get("subscription_omitted", "not recorded")
    manifest = recorder.finalize(capture, clock(), {"sip": sip, "subscription_omitted": omitted})
    report = summarize(
        journal.rows(capture.start_seq, manifest.end_seq),
        recorder.gaps(capture),
        json.loads(desk.store.get("rest_budget", "{}")) or None,
        omitted,
    )
    write_atomic(directory / "latency.json", (json.dumps(report, indent=2) + "\n").encode())
    return manifest
