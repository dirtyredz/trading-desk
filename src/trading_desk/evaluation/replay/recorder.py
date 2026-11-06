"""Capture lifecycle and export: start at a writer boundary, mark cycles, export, finalize.

`start` dumps the logical state in one transaction with the journal position, so every
input after the boundary is in the journal and nothing before it is missing. A capture
interrupted by a crash stays `capturing` and resumes with a `restart` marker. The export
writes each artifact atomically and `manifest.json` last; only a finalized, verified export
says `complete`. SIP enrichment (`enrichment.py`) is journaled later and exported separately;
the artifact format itself lives in `artifacts.py`.
"""

from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from trading_desk.contracts.content import canonical_json
from trading_desk.contracts.recording import (
    CYCLE,
    KILL_REQUEST,
    RESTART,
    CaptureSession,
    Designation,
    Manifest,
)
from trading_desk.evaluation.replay.artifacts import (
    BROKER,
    EVENTS,
    INITIAL,
    SIP,
    code_hash,
    file_hash,
    jsonl,
    verify,
    write_atomic,
    write_manifest,
)
from trading_desk.evaluation.replay.latency import is_enrichment
from trading_desk.evaluation.replay.recording_broker import Sink
from trading_desk.storage.database import Database
from trading_desk.storage.ingestion.feed_store import FeedStore
from trading_desk.storage.ingestion.ingestion_store import IngestionStore
from trading_desk.storage.recording_store import RecordingStore

FEEDS = {
    "live_quotes": "iex (stream + REST snapshots)",
    "news": "alpaca-news (benzinga via Alpaca, stream + REST)",
    "enrichment": "sip historical bars, retrieved > 15 min after the data, never executable",
}


class Recorder:
    def __init__(
        self,
        db: Database,
        store: RecordingStore,
        journal: IngestionStore,
        feeds: FeedStore,
        recordings: Path,
        designation: Designation = "genuine",
    ):
        self.db, self.store, self.journal, self.feeds = db, store, journal, feeds
        self.recordings, self.designation = recordings, designation

    def start(
        self, session: date, hashes: dict[str, str], now: datetime, capture_id: str | None = None
    ) -> CaptureSession:
        """Resume this session's interrupted capture, or begin one at this boundary."""
        unfinished = self.store.unfinished(session.isoformat())
        if unfinished is not None:
            self.marker(unfinished.capture_id, RESTART, now, "process restarted; capture resumed")
            return unfinished
        capture_id = capture_id or f"{session.isoformat()}-{uuid4().hex[:8]}"
        directory = self.recordings / session.isoformat() / capture_id
        with self.db.transaction():
            state = canonical_json(self.store.logical_state()) + "\n"
            digest = write_atomic(directory / INITIAL, state.encode())
            capture = CaptureSession(
                correlation_id=capture_id,
                capture_id=capture_id,
                session=session,
                designation=self.designation,
                started_at=now,
                start_seq=self.journal.latest_seq(),
                directory=str(directory),
                config_hashes=hashes,
                initial_state_hash=digest,
                status="capturing",
                updated_at=now,
            )
            self.store.create(capture)
            self.store.artifact(capture_id, INITIAL, digest, len(state), True, now)
        return capture

    def marker(self, capture_id: str, kind: str, at: datetime, detail: str = "") -> None:
        result = canonical_json({"detail": detail})
        self.store.call(capture_id, kind, "{}", at, at, "marker", result)

    def sink(self, capture_id: str) -> Sink:
        def record(
            operation: str,
            arguments: str,
            invoked: datetime,
            completed: datetime,
            outcome: str,
            result: str,
        ) -> None:
            self.store.call(capture_id, operation, arguments, invoked, completed, outcome, result)

        return record

    def cycle_clock(
        self, capture_id: str, clock: Callable[[], datetime], state: Path
    ) -> Callable[[], datetime]:
        """The supervisor's clock: each read starts a cycle and is recorded as its marker."""

        def now() -> datetime:
            at = clock()
            if (state / "kill.request").exists():
                self.marker(capture_id, KILL_REQUEST, at, "owner kill request present")
            self.marker(capture_id, CYCLE, at)
            return at

        return now

    def gaps(self, capture: CaptureSession) -> list[dict[str, Any]]:
        """Feed gaps open at some point during the capture (or still open)."""
        return self.feeds.gap_rows(touching=capture.started_at)

    def export(
        self, capture: CaptureSession, now: datetime, final: bool, coverage: dict[str, str]
    ) -> Manifest:
        directory = Path(capture.directory)
        end_seq = self.journal.latest_seq()
        rows = self.journal.rows(capture.start_seq, end_seq)
        sip = [r for r in rows if is_enrichment(r)]
        live = [r for r in rows if not is_enrichment(r)]
        gaps = [{"type": "gap", **g} for g in self.gaps(capture)]
        calls = [c.model_dump(mode="json") for c in self.store.calls(capture.capture_id)]
        artifacts: dict[str, str] = {INITIAL: file_hash(directory / INITIAL)}
        for name, data in (
            (EVENTS, jsonl([{"type": "observation", **r} for r in live] + gaps)),
            (BROKER, jsonl(calls)),
            (SIP, jsonl(sip)),
        ):
            artifacts[name] = write_atomic(directory / name, data)
        for row in live:
            if row["raw_hash"]:
                raw = self.journal.blobs.get(str(row["raw_hash"]))
                artifacts[f"payloads/{row['raw_hash']}"] = write_atomic(
                    directory / "payloads" / str(row["raw_hash"]), raw
                )
        for name, digest in artifacts.items():
            size = (directory / name).stat().st_size
            self.store.artifact(capture.capture_id, name, digest, size, final, now)
        manifest = Manifest(
            schema_versions=self.store.schema_versions(),
            capture_id=capture.capture_id,
            designation=capture.designation,
            session=capture.session,
            status="complete" if final else "capturing",
            complete=final,
            start_seq=capture.start_seq,
            end_seq=end_seq,
            code_hash=code_hash(),
            lock_hash=capture.config_hashes.get("uv.lock", "unknown"),
            config_hashes=capture.config_hashes,
            feeds=FEEDS,
            coverage=coverage,
            artifacts=artifacts,
            exported_at=now,
        )
        write_manifest(directory, manifest)
        return manifest

    def finalize(
        self, capture: CaptureSession, now: datetime, coverage: dict[str, str]
    ) -> Manifest:
        """Export everything, verify every hash, and mark the capture complete or incomplete."""
        coverage = {**coverage, **self._gap_coverage(capture)}
        manifest = self.export(capture, now, True, coverage)
        problems = verify(Path(capture.directory))
        status = "incomplete" if problems else "complete"
        if problems:
            coverage = {**coverage, "verification": "; ".join(problems)}
            manifest = manifest.model_copy(update={"status": status, "complete": False})
            write_manifest(Path(capture.directory), manifest)
        self.store.finish(capture.capture_id, status, manifest.end_seq or 0, coverage, now)
        return manifest

    def _gap_coverage(self, capture: CaptureSession) -> dict[str, str]:
        gaps = self.gaps(capture)
        open_gaps = [g for g in gaps if g["ended_at"] is None]
        lost = [g for g in gaps if g["unresolved"]]
        return {
            "gaps": f"{len(gaps)} during capture, {len(open_gaps)} still open",
            "unrecovered": "; ".join(sorted({f"{g['feed']}: {g['unresolved']}" for g in lost}))
            or "none recorded",
        }
