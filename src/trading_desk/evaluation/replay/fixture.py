"""Load and validate a replay fixture (a finalized capture or a checked-in synthetic day).

Every artifact named by the manifest must exist and match its hash; a fixture from a newer
schema than this code is refused. Overlays (`overlays/<label>.jsonl`) are separately labelled
synthetic inputs: each row is an observation and carries its file's label; they never edit
the recorded files. A missing or corrupt artifact fails clearly, never falls back.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from trading_desk.contracts.recording import BrokerCall, Manifest
from trading_desk.evaluation.replay.artifacts import BROKER, EVENTS, INITIAL, verify
from trading_desk.storage.migrate import load

OBSERVATION_FIELDS = {
    "event_id",
    "kind",
    "run_id",
    "correlation_id",
    "source",
    "feed",
    "event_at",
    "received_at",
    "written_at",
    "payload_hash",
    "raw_hash",
    "payload",
}


class FixtureError(ValueError):
    """The fixture cannot be replayed as recorded."""


@dataclass(frozen=True)
class Fixture:
    directory: Path
    manifest: Manifest
    initial_state: dict[str, Any]
    observations: list[dict[str, Any]]  # live inputs (overlays included, labelled)
    gaps: list[dict[str, Any]]
    calls: list[BrokerCall]
    overlays: tuple[str, ...]
    expected: dict[str, Any] | None


def _lines(path: Path) -> list[dict[str, Any]]:
    try:
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    except (OSError, ValueError) as exc:
        raise FixtureError(f"{path.name} is unreadable: {exc}") from exc


def load_fixture(directory: Path, overlays: bool = True) -> Fixture:
    problems = verify(directory)
    if problems:
        raise FixtureError("fixture failed verification: " + "; ".join(problems))
    manifest = Manifest.model_validate_json((directory / "manifest.json").read_bytes())
    known = {m.version for m in load()}
    newer = sorted(set(manifest.schema_versions) - known)
    if newer:
        raise FixtureError(f"fixture schema {newer} is newer than this code supports")
    events = _lines(directory / EVENTS)
    observations = [
        {k: v for k, v in e.items() if k != "type"} for e in events if e["type"] == "observation"
    ]
    gaps = [{k: v for k, v in e.items() if k != "type"} for e in events if e["type"] == "gap"]
    labels: list[str] = []
    if overlays:
        for path in sorted((directory / "overlays").glob("*.jsonl")):
            for row in _lines(path):
                missing = OBSERVATION_FIELDS - set(row)
                if row.get("type") != "observation" or missing:
                    raise FixtureError(f"overlay {path.name} has a row that is not an observation")
                observations.append(
                    {k: row[k] for k in sorted(OBSERVATION_FIELDS)} | {"overlay": path.stem}
                )
            labels.append(path.stem)
    for row in observations:
        if row["raw_hash"] and not (directory / "payloads" / str(row["raw_hash"])).is_file():
            raise FixtureError(f"payload {row['raw_hash']} missing")
    expected_path = directory / "expected.json"
    return Fixture(
        directory=directory,
        manifest=manifest,
        initial_state=json.loads((directory / INITIAL).read_text(encoding="utf-8")),
        observations=observations,
        gaps=gaps,
        calls=[BrokerCall.model_validate(c) for c in _lines(directory / BROKER)],
        overlays=tuple(labels),
        expected=json.loads(expected_path.read_text(encoding="utf-8"))
        if expected_path.is_file()
        else None,
    )
