"""Alpaca news: raw articles to envelopes, and one REST page per call (no SDK auto-paging).

`NewsClient.get_news` follows every `next_page_token` itself, which hides the continuation
this desk must persist; so `page` issues one SDK `get` per call and returns the token.
"""

from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from typing import Any, Literal

from alpaca.common.exceptions import APIError
from alpaca.data.historical.news import NewsClient
from alpaca.data.requests import NewsRequest

from trading_desk.broker.feeds.stream_thread import utc_now
from trading_desk.broker.throttle import Permit
from trading_desk.broker.transport import bounded
from trading_desk.contracts.content import canonical_json, content_hash
from trading_desk.contracts.feeds import NEWS_FEED, Article, NewsPage, TokenExpired
from trading_desk.contracts.ingestion import EventEnvelope

_CONTENT = ("headline", "summary", "content", "url", "author", "source")


def provider_time(value: Any) -> datetime:
    """Provider timestamp (ISO string, datetime or msgpack Timestamp) as aware UTC."""
    if isinstance(value, datetime):
        parsed = value
    elif hasattr(value, "to_datetime"):  # msgpack Timestamp in raw stream messages
        parsed = value.to_datetime()
    else:
        parsed = datetime.fromisoformat(str(value))
    if parsed.tzinfo is None:
        raise ValueError("provider timestamp lacks a time zone")
    return parsed.astimezone(UTC)


def envelope_from_raw(
    raw: Mapping[str, Any],
    received_at: datetime,
    transport: Literal["stream", "rest"],
    run_id: str,
) -> Article:
    """Build the envelope; revision = provider `updated_at`; content hash ignores transport."""
    published, updated = provider_time(raw["created_at"]), provider_time(raw["updated_at"])
    symbols = tuple(sorted(str(s) for s in raw.get("symbols") or ()))
    content = {key: str(raw.get(key) or "") for key in _CONTENT}
    normalized = content | {
        "symbols": list(symbols),
        "created_at": published.isoformat(),
        "updated_at": updated.isoformat(),
    }
    blob = canonical_json(dict(raw), spaced=True, default=str).encode()
    article_id = str(raw["id"])
    envelope = EventEnvelope(
        correlation_id=f"{NEWS_FEED}:{article_id}",
        run_id=run_id,
        provider=content["source"].lower() or "unknown",
        feed=NEWS_FEED,
        article_id=article_id,
        revision=updated.isoformat(),
        published_at=published,
        updated_at=updated,
        received_at=received_at,
        symbols=symbols,
        transport=transport,
        headline=content["headline"],
        summary=content["summary"],
        content=content["content"],
        url=content["url"],
        author=content["author"],
        content_hash=content_hash(canonical_json(normalized, spaced=True)),
        raw_hash=content_hash(blob),
    )
    return envelope, blob


class AlpacaNews:
    """Background news history. `permit` is normally a BackgroundLane over the shared budget."""

    def __init__(
        self,
        key: str,
        secret: str,
        permit: Permit,
        run_id: str,
        page_size: int = 50,
        clock: Callable[[], datetime] = utc_now,
    ):
        self.client = NewsClient(key, secret)
        bounded(self.client, permit)
        self.run_id, self.page_size, self.clock = run_id, page_size, clock

    def page(self, start: datetime, end: datetime, token: str | None) -> NewsPage:
        request = NewsRequest(
            start=start,
            end=end,
            sort="asc",
            limit=self.page_size,
            include_content=True,
            page_token=token,
        )
        try:
            response = self.client.get("/news", request.to_request_fields())
        except APIError as exc:
            if token is not None and exc.status_code in (400, 422):
                raise TokenExpired("news page token refused") from exc
            raise
        received = self.clock()
        assert isinstance(response, dict)
        articles = tuple(
            envelope_from_raw(raw, received, "rest", self.run_id)
            for raw in response.get("news") or ()
        )
        return NewsPage(articles, response.get("next_page_token") or None)

    def close(self) -> None:
        self.client._session.close()
