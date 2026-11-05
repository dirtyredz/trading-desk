"""Immutable, hash-addressed raw payloads on local disk.

A blob is fsynced before `put` returns, so a database row committed afterwards never names a
missing blob. A crash between the two leaves an orphan blob, which is harmless.
"""

import hashlib
import os
from pathlib import Path

from trading_desk.contracts.ingestion import SHA256


class BlobError(ValueError):
    """A referenced blob is missing or its bytes no longer match its address."""


class BlobStore:
    def __init__(self, root: Path):
        self.root = root

    def _path(self, digest: str) -> Path:
        if not SHA256.match(digest):
            raise BlobError(f"not a sha256 address: {digest!r}")
        return self.root / digest[:2] / digest

    def put(self, data: bytes) -> str:
        digest = hashlib.sha256(data).hexdigest()
        path = self._path(digest)
        if path.exists():
            return digest  # immutable: same address, same bytes
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f"{digest}.{os.getpid()}.tmp")
        with temporary.open("wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        return digest

    def has(self, digest: str) -> bool:
        return self._path(digest).is_file()

    def get(self, digest: str) -> bytes:
        path = self._path(digest)
        if not path.is_file():
            raise BlobError(f"missing referenced blob {digest}")
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise BlobError(f"blob {digest} does not match its hash")
        return data
