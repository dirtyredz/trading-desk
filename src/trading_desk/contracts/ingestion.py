"""Source envelopes, feed recovery state and gaps. Every time is observed, never inferred."""

import re
from typing import Annotated, Literal

from pydantic import AfterValidator, AwareDatetime, Field

from trading_desk.contracts.events import Record, RunRecord

SHA256 = re.compile(r"^[0-9a-f]{64}$")


def _digest(value: str) -> str:
    if not SHA256.match(value):
        raise ValueError("expected a lowercase sha256 hex digest")
    return value


Sha256 = Annotated[str, AfterValidator(_digest)]


class EventEnvelope(RunRecord):
    """One provider revision of one article, as first observed by this desk.

    `revision` is assigned by the adapter (Alpaca exposes `updated_at`, not a counter).
    `content_hash` covers normalized content; `raw_hash` addresses the retained raw payload.
    The same provider revision with a different `content_hash` is an integrity error.
    """

    provider: str = Field(min_length=1)
    feed: str = Field(min_length=1)
    article_id: str = Field(min_length=1)
    revision: str = Field(min_length=1)
    published_at: AwareDatetime
    updated_at: AwareDatetime
    received_at: AwareDatetime
    symbols: tuple[str, ...]
    transport: Literal["stream", "rest"]
    headline: str
    summary: str = ""
    content: str = ""
    url: str = ""
    author: str = ""
    content_hash: Sha256
    raw_hash: Sha256

    @property
    def event_id(self) -> str:
        """Stable identity: one row per provider revision, whichever transport saw it first."""
        return f"{self.feed}:{self.provider}:{self.article_id}:{self.revision}"


FeedStatus = Literal["unready", "recovering", "caught_up"]


class FeedState(Record):
    """Durable recovery position for one feed.

    `cursor` is completed coverage: everything published or updated before it is durable.
    `recovery_upper` is fixed when a recovery starts; `continuation` is the next page to read.
    `generation` increments on every (re)connection so stale buffered work can be refused.
    """

    feed: str
    cursor: AwareDatetime | None = None
    generation: int = Field(default=0, ge=0)
    recovery_upper: AwareDatetime | None = None
    continuation: str | None = None
    status: FeedStatus = "unready"
    updated_at: AwareDatetime


class FeedGap(Record):
    """A period of possibly missing input; open until recovery evidence closes it."""

    gap_id: int
    feed: str
    generation: int
    cause: str
    started_at: AwareDatetime
    ended_at: AwareDatetime | None = None
    recovery: str | None = None
    unresolved: str | None = None
