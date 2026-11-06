"""Feed seams: names, stream signals, news pages and the provider protocols.

What signals/, runtime/ and evaluation/ may ask of the news and market feeds, kept free of
the Alpaca SDK; broker/feeds/ implements the protocols.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Protocol

from trading_desk.contracts.ingestion import EventEnvelope
from trading_desk.contracts.market_data import MarketObservation

NEWS_FEED = "alpaca-news"
MARKET_FEED = "iex-stream"  # feed name for gap records; IEX is the only live market feed

Article = tuple[EventEnvelope, bytes]  # envelope plus the exact raw payload it was built from


class BudgetDeferred(RuntimeError):
    """Background work was refused before sending; its durable continuation stays valid."""


class TokenExpired(RuntimeError):
    """The provider refused a continuation token; restart the pass from its overlap start."""


@dataclass(frozen=True)
class NewsPage:
    articles: tuple[Article, ...]
    next_token: str | None


SignalKind = Literal["connected", "disconnected", "overflow", "item"]


@dataclass(frozen=True)
class StreamSignal[T]:
    """One stream event, stamped on the stream thread when it happened.

    `connected` fires on the first subscription acknowledgment after each (re)connect, so
    everything the provider sends afterwards reaches this stream. `overflow` means items were
    dropped between drains. `connection` counts connections of this process.
    """

    kind: SignalKind
    connection: int
    at: datetime
    item: T | None = None


class NewsHistory(Protocol):
    """Paginated REST news. Raises BudgetDeferred before sending when background budget is out."""

    def page(self, start: datetime, end: datetime, token: str | None) -> NewsPage: ...


class Stream[T](Protocol):
    def start(self) -> None: ...
    def drain(self) -> list[StreamSignal[T]]: ...
    def close(self) -> None: ...


class MarketStream(Stream[MarketObservation], Protocol):
    def change(self, remove: Iterable[str], add: Iterable[str]) -> None: ...


class MarketHistory(Protocol):
    def latest_quotes(self, symbols: Iterable[str]) -> list[MarketObservation]: ...
    def sip_bars(
        self, symbols: Iterable[str], start: datetime, end: datetime, token: str | None = None
    ) -> tuple[list[MarketObservation], str | None]: ...
