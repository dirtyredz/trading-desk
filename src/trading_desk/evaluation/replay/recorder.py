"""Capture lifecycle and export: start at a writer boundary, mark cycles, export, verify.

`start` dumps the logical state in one transaction with the journal position, so every
input after the boundary is in the journal and nothing before it is missing. A capture
interrupted by a crash stays `capturing` and resumes with a `restart` marker. The export
writes each artifact atomically and `manifest.json` last; only a finalized, verified export
says `complete`. SIP enrichment is appended later as `enrichment` and exported separately.
"""

import hashlib
import os
import time
from collections.abc import Callable, Iterable
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import trading_desk
from trading_desk.broker.errors import describe_error
from trading_desk.broker.feeds.ingestion import MarketHistory
from trading_desk.broker.throttle import BudgetDeferred
from trading_desk.contracts.execution import Session
from trading_desk.contracts.market_data import SIP_DELAY
from trading_desk.contracts.recording import (
    CYCLE,
    KILL_REQUEST,
    RESTART,
    CaptureSession,
    Designation,
    Manifest,
)
from trading_desk.evaluation.replay.latency import is_enrichment
from trading_desk.evaluation.replay.recording_broker import Sink, canonical
from trading_desk.storage.database import Database
from trading_desk.storage.ingestion.ingestion_store import IngestionStore
from trading_desk.storage.recording_store import RecordingStore

FEEDS = {
    "live_quotes": "iex (stream + REST snapshots)",
    "news": "alpaca-news (benzinga via Alpaca, stream + REST)",
    "enrichment": "sip historical bars, retrieved > 15 min after the data, never executable",
}
INITIAL, EVENTS, BROKER, SIP = (
    "initial-state.json",
    "events.jsonl",
    "broker.jsonl",
    "sip-enrichment.jsonl",
)


def write_atomic(path: Path, data: bytes) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)
    return hashlib.sha256(data).hexdigest()


def hash_files(paths: Iterable[Path], base: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(paths):
        digest.update(path.relative_to(base).as_posix().encode())
        digest.update(path.read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()


def code_hash() -> str:
    package = Path(trading_desk.__file__).parent
    return hash_files(
        [p for p in package.rglob("*") if p.suffix in {".py", ".sql"} and p.is_file()], package
    )


def config_hashes(root: Path) -> dict[str, str]:
    return {
        p.name: hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        for p in sorted((root / "config").glob("*"))
        if p.suffix in {".toml", ".json"}
    }


def jsonl(rows: Iterable[dict[str, Any]]) -> bytes:
    return "".join(canonical(r) + "\n" for r in rows).encode()


def verify(directory: Path) -> list[str]:
    """Problems with a fixture directory: missing manifest, missing or altered artifacts."""
    manifest_path = directory / "manifest.json"
    if not manifest_path.is_file():
        return ["manifest.json missing"]
    manifest = Manifest.model_validate_json(manifest_path.read_bytes())
    problems: list[str] = []
    for name, digest in sorted(manifest.artifacts.items()):
        path = directory / name
        if not path.is_file():
            problems.append(f"{name} missing")
        elif hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            problems.append(f"{name} does not match its hash")
    return problems


class Recorder:
    def __init__(
        self,
        db: Database,
        store: RecordingStore,
        journal: IngestionStore,
        recordings: Path,
        designation: Designation = "genuine",
    ):
        self.db, self.store, self.journal = db, store, journal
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
            state = self.store.logical_state()
            digest = write_atomic(directory / INITIAL, (canonical(state) + "\n").encode())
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
            self.store.artifact(capture_id, INITIAL, digest, len(canonical(state)) + 1, True, now)
        return capture

    def marker(self, capture_id: str, kind: str, at: datetime, detail: str = "") -> None:
        self.store.call(capture_id, kind, "{}", at, at, "marker", canonical({"detail": detail}))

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

    def enrich(
        self,
        history: MarketHistory,
        symbols: Iterable[str],
        session: Session,
        now: datetime,
        sleep: Callable[[float], None] = time.sleep,
        max_pages: int = 50,
    ) -> str:
        """Historical SIP bars for the session, strictly after the free-data delay."""
        if now - session.closes <= SIP_DELAY:
            return "not yet available: data must be strictly older than 15 minutes"
        wanted = sorted(set(symbols))
        if not wanted:
            return "no symbols observed"
        token: str | None = None
        bars = 0
        for _ in range(max_pages):
            try:
                page, token = history.sip_bars(
                    wanted, session.opens, session.closes - timedelta(minutes=1), token
                )
            except BudgetDeferred:
                sleep(4)
                continue
            except Exception as exc:  # entitlement, network: reported, never substituted
                return f"unavailable: {describe_error(exc)}"
            for bar in page:
                self.journal.append_market(bar, now)
                bars += 1
            if token is None:
                return f"complete: {bars} bars for {len(wanted)} symbols"
        return f"partial: {bars} bars; page limit reached"

    def export(
        self, capture: CaptureSession, now: datetime, final: bool, coverage: dict[str, str]
    ) -> Manifest:
        directory = Path(capture.directory)
        end_seq = self.journal.latest_seq()
        rows = self.store.observations(capture.start_seq, end_seq)
        sip = [r for r in rows if is_enrichment(r)]
        live = [r for r in rows if not is_enrichment(r)]
        gaps = [{"type": "gap", **g} for g in self.store.gaps() if touches(g, capture.started_at)]
        calls = [c.model_dump(mode="json") for c in self.store.calls(capture.capture_id)]
        artifacts: dict[str, str] = {}
        initial = directory / INITIAL
        artifacts[INITIAL] = hashlib.sha256(initial.read_bytes()).hexdigest()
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
        write_atomic(
            directory / "manifest.json", (manifest.model_dump_json(indent=2) + "\n").encode()
        )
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
            write_atomic(
                Path(capture.directory) / "manifest.json",
                (manifest.model_dump_json(indent=2) + "\n").encode(),
            )
        self.store.finish(capture.capture_id, status, manifest.end_seq or 0, coverage, now)
        return manifest

    def _gap_coverage(self, capture: CaptureSession) -> dict[str, str]:
        gaps = [g for g in self.store.gaps() if touches(g, capture.started_at)]
        open_gaps = [g for g in gaps if g["ended_at"] is None]
        lost = [g for g in gaps if g["unresolved"]]
        return {
            "gaps": f"{len(gaps)} during capture, {len(open_gaps)} still open",
            "unrecovered": "; ".join(sorted({f"{g['feed']}: {g['unresolved']}" for g in lost}))
            or "none recorded",
        }


def touches(gap: dict[str, Any], started: datetime) -> bool:
    """Open at some point during the capture (or still open)."""
    ended = gap["ended_at"]
    return ended is None or datetime.fromisoformat(str(ended)) >= started
