"""Durable recording: boundary snapshot, ordered redacted broker calls, resumable export."""

import json
from collections.abc import Iterable
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from tests.unit.fakes import NOW, Rig
from tests.unit.ingestion_fakes import RUN, article, quote
from trading_desk.contracts.execution import Session
from trading_desk.contracts.market_data import MarketObservation
from trading_desk.evaluation.replay.artifacts import EVENTS, SIP, verify
from trading_desk.evaluation.replay.enrichment import enrich
from trading_desk.evaluation.replay.recorder import Recorder
from trading_desk.evaluation.replay.recording_broker import RecordingBroker
from trading_desk.runtime.supervisor import run
from trading_desk.storage.ingestion.blob_store import BlobStore
from trading_desk.storage.ingestion.feed_store import FeedStore
from trading_desk.storage.ingestion.ingestion_store import IngestionStore
from trading_desk.storage.recording_store import RecordingStore


class Capture:
    def __init__(self, rig: Rig):
        self.rig = rig
        self.journal = IngestionStore(rig.db, BlobStore(rig.root / "blobs"))
        self.store = RecordingStore(rig.db)
        self.recorder = Recorder(
            rig.db, self.store, self.journal, FeedStore(rig.db), rig.root / "recordings"
        )

    def start(self, at: datetime = NOW) -> str:
        return self.recorder.start(NOW.date(), {"paper.toml": "x"}, at).capture_id

    def lines(self, capture_id: str, name: str) -> list[dict[str, object]]:
        capture = self.store.capture(capture_id)
        assert capture is not None
        text = (Path(capture.directory) / name).read_text(encoding="utf-8")
        return [json.loads(line) for line in text.splitlines()]


def test_boundary_snapshot_and_resume(rig: Rig) -> None:
    rig.executor.enter(rig.proposal(), NOW)  # state before the boundary
    capture = Capture(rig)
    capture_id = capture.start()
    session = capture.store.capture(capture_id)
    assert session is not None and session.status == "capturing"
    initial = json.loads((Path(session.directory) / "initial-state.json").read_text())
    assert len(initial["intents"]["rows"]) == 1 and "capture_sessions" not in initial
    assert capture.start(NOW + timedelta(minutes=5)) == capture_id  # interrupted: resumed
    assert [c.operation for c in capture.store.calls(capture_id)] == ["restart"]


def test_broker_calls_are_ordered_and_redacted(rig: Rig) -> None:
    capture = Capture(rig)
    capture_id = capture.start()
    recording = RecordingBroker(rig.broker, capture.recorder.sink(capture_id), lambda: NOW)

    def leak(symbol: str) -> object:
        raise RuntimeError("denied key=PKSECRET123 for " + symbol)

    rig.broker.quote = leak  # type: ignore[assignment,method-assign]
    executor = rig.executor
    executor.broker = recording
    (rig.root / "kill.request").touch()
    run(
        executor,
        rig.root,
        once=True,
        updates=recording.drain_updates(lambda: []),
        clock=capture.recorder.cycle_clock(capture_id, lambda: NOW, rig.root),
    )
    with pytest.raises(RuntimeError):
        recording.quote("AAA")
    calls = capture.store.calls(capture_id)
    operations = [c.operation for c in calls]
    assert operations[:3] == ["kill_request", "cycle", "updates"]
    assert operations[3:6] == ["account", "orders", "positions"]
    error = calls[-1]
    assert error.outcome == "error" and "PKSECRET123" not in error.result
    assert json.loads(error.result)["type"] == "RuntimeError"
    account = next(c for c in calls if c.operation == "account")
    assert json.loads(account.result)["account_id"] == "paper-id"


def bars(start: datetime, symbols: Iterable[str]) -> list[MarketObservation]:
    return [
        MarketObservation.model_validate(
            {
                "correlation_id": "s",
                "run_id": RUN,
                "observation_id": f"bar:{s}:{start.isoformat()}",
                "symbol": s,
                "feed": "sip",
                "kind": "bar",
                "purpose": "enrichment",
                "event_at": start,
                "acquired_at": start + timedelta(hours=2),
                "available_at": start + timedelta(hours=2),
                "bar_seconds": 60,
                "open": "1",
                "high": "1",
                "low": "1",
                "close": "1",
                "volume": "5",
            }
        )
        for s in symbols
    ]


class History:
    def __init__(self) -> None:
        self.calls = 0

    def latest_quotes(self, symbols: Iterable[str]) -> list[MarketObservation]:
        return []

    def sip_bars(
        self, symbols: Iterable[str], start: datetime, end: datetime, token: str | None = None
    ) -> tuple[list[MarketObservation], str | None]:
        self.calls += 1
        return bars(start, symbols), None


SESSION = Session(
    correlation_id="s",
    day=NOW.date(),
    opens=NOW.replace(hour=14, minute=30),
    closes=NOW.replace(hour=21),
)


def test_sip_enrichment_waits_and_never_rewrites_the_timeline(rig: Rig) -> None:
    capture = Capture(rig)
    capture_id = capture.start()
    envelope, raw = article("1", headline="AAA Q3 EPS $1.10 Beats $1.00 Estimate")
    capture.journal.append_news(envelope, raw, NOW + timedelta(seconds=2))
    capture.journal.append_market(quote("AAA", NOW), NOW + timedelta(seconds=1))
    history = History()
    early = SESSION.closes + timedelta(minutes=15)
    assert enrich(capture.journal, history, ["AAA"], SESSION, early).startswith("not yet")
    assert history.calls == 0
    session = capture.store.capture(capture_id)
    assert session is not None
    before = capture.recorder.export(session, early, False, {})
    assert not before.complete and before.status == "capturing"
    events_before = (Path(session.directory) / EVENTS).read_bytes()
    late = early + timedelta(seconds=1)
    assert enrich(capture.journal, history, ["AAA", "SPY"], SESSION, late) == (
        "complete: 2 bars for 2 symbols"
    )
    manifest = capture.recorder.finalize(session, late, {"sip": "complete"})
    assert manifest.complete and manifest.status == "complete"
    assert (Path(session.directory) / EVENTS).read_bytes() == events_before
    sip_rows = capture.lines(capture_id, SIP)
    assert len(sip_rows) == 2
    assert all(json.loads(str(r["payload"]))["purpose"] == "enrichment" for r in sip_rows)
    assert f"payloads/{envelope.raw_hash}" in manifest.artifacts
    assert verify(Path(session.directory)) == []
    assert capture.store.capture(capture_id).status == "complete"  # type: ignore[union-attr]


def test_tampered_or_missing_artifacts_fail_verification(rig: Rig) -> None:
    capture = Capture(rig)
    capture_id = capture.start()
    envelope, raw = article("1")
    capture.journal.append_news(envelope, raw, NOW)
    session = capture.store.capture(capture_id)
    assert session is not None
    capture.recorder.finalize(session, NOW, {})
    directory = Path(session.directory)
    (directory / "broker.jsonl").write_text("{}\n")
    (directory / "payloads" / envelope.raw_hash).unlink()
    assert verify(directory) == [
        "broker.jsonl does not match its hash",
        f"payloads/{envelope.raw_hash} missing",
    ]
    (directory / "manifest.json").unlink()
    assert verify(directory) == ["manifest.json missing"]
