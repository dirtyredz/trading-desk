"""The capture/fixture artifact format: names, atomic writes, byte hashes and verification.

A capture directory holds `initial-state.json`, `events.jsonl`, `broker.jsonl`,
`sip-enrichment.jsonl`, `payloads/<sha256>` and `manifest.json`, which is written last and
names every other artifact with the sha256 of its exact bytes. JSON lines are canonical JSON.
Code and configuration hashes normalize line endings so a checkout's EOL setting cannot change
them.
"""

import hashlib
import os
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import trading_desk
from trading_desk.contracts.content import canonical_json
from trading_desk.contracts.recording import Manifest

INITIAL, EVENTS, BROKER, SIP = (
    "initial-state.json",
    "events.jsonl",
    "broker.jsonl",
    "sip-enrichment.jsonl",
)
MANIFEST = "manifest.json"


def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_atomic(path: Path, data: bytes) -> str:
    """Write through a flushed temporary file, then replace; returns the bytes' sha256."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)
    return hashlib.sha256(data).hexdigest()


def write_manifest(directory: Path, manifest: Manifest) -> None:
    write_atomic(directory / MANIFEST, (manifest.model_dump_json(indent=2) + "\n").encode())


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
    return "".join(canonical_json(r) + "\n" for r in rows).encode()


def verify(directory: Path) -> list[str]:
    """Problems with a fixture directory: missing manifest, missing or altered artifacts."""
    manifest_path = directory / MANIFEST
    if not manifest_path.is_file():
        return [f"{MANIFEST} missing"]
    manifest = Manifest.model_validate_json(manifest_path.read_bytes())
    problems: list[str] = []
    for name, digest in sorted(manifest.artifacts.items()):
        path = directory / name
        if not path.is_file():
            problems.append(f"{name} missing")
        elif file_hash(path) != digest:
            problems.append(f"{name} does not match its hash")
    return problems
