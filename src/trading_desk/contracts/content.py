"""Content identity: canonical JSON, the sha256 content hash and its digest format.

The single implementation behind every stored `payload_hash`, `content_hash` and content ID,
and behind the canonical JSON of recorded broker calls and fixture artifacts. Stored hashes
dedupe against data already written, so neither form may change: `canonical_json` is sorted
and compact; `spaced=True` keeps `json.dumps`'s default separators, the form news content and
raw-payload hashes were first written with. Artifact byte hashing lives with the artifacts.
"""

import hashlib
import json
import re
from collections.abc import Callable
from typing import Annotated, Any

from pydantic import AfterValidator

SHA256 = re.compile(r"^[0-9a-f]{64}$")


class IntegrityError(ValueError):
    """A stable identity was stored again with different content."""


def canonical_json(
    value: Any, *, spaced: bool = False, default: Callable[[Any], Any] | None = None
) -> str:
    separators = (", ", ": ") if spaced else (",", ":")
    return json.dumps(value, sort_keys=True, separators=separators, default=default)


def content_hash(content: str | bytes) -> str:
    """Lowercase sha256 hex of the content (text is hashed as UTF-8)."""
    data = content.encode() if isinstance(content, str) else content
    return hashlib.sha256(data).hexdigest()


def _digest(value: str) -> str:
    if not SHA256.match(value):
        raise ValueError("expected a lowercase sha256 hex digest")
    return value


Sha256 = Annotated[str, AfterValidator(_digest)]
