"""Capture sessions, recorded broker calls and the replay fixture manifest.

A fixture directory holds `manifest.json` (written last), `initial-state.json`,
`events.jsonl`, `broker.jsonl`, `payloads/<sha256>`, `sip-enrichment.jsonl` and, for
checked-in synthetic days, `expected.json` plus labelled `overlays/*.jsonl`.
"""

from datetime import date
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from trading_desk.contracts.events import Record

CaptureStatus = Literal["capturing", "complete", "incomplete"]
Designation = Literal["genuine", "synthetic"]
Outcome = Literal["result", "error", "marker"]

# Marker operations in broker.jsonl: supervision cycles, kill requests and process restarts.
CYCLE, KILL_REQUEST, RESTART = "cycle", "kill_request", "restart"


class CaptureSession(Record):
    capture_id: str = Field(min_length=1)
    session: date
    designation: Designation
    started_at: AwareDatetime
    start_seq: int = Field(ge=0)
    end_seq: int | None = None
    directory: str
    config_hashes: dict[str, str]
    initial_state_hash: str
    status: CaptureStatus
    coverage: dict[str, str] = {}
    updated_at: AwareDatetime


class BrokerCall(BaseModel):
    """One broker operation (or marker) in invocation order. Errors are redacted text."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    seq: int
    operation: str
    arguments: str  # canonical JSON
    invoked_at: AwareDatetime
    completed_at: AwareDatetime
    outcome: Outcome
    result: str  # canonical JSON: a typed result, a redacted error or marker detail


class Manifest(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    format_version: Literal[1] = 1
    schema_versions: tuple[int, ...]
    capture_id: str
    designation: Designation
    session: date
    status: CaptureStatus
    complete: bool
    start_seq: int
    end_seq: int | None
    code_hash: str
    lock_hash: str
    config_hashes: dict[str, str]
    feeds: dict[str, str]
    coverage: dict[str, str]
    artifacts: dict[str, str]  # relative path -> sha256 (payloads included)
    exported_at: AwareDatetime
