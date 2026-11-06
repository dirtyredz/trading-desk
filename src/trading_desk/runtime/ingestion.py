"""Coordinates ingestion read workers with the single writer.

Stream threads and the backfill thread only enqueue. `Ingestion.step` runs on the writer
thread, persists what they produced and returns without waiting on the network, so a slow
backfill or a 429 pause never holds up supervision. A persistence failure invalidates news
readiness and restarts recovery from durable state on the next step.
"""

import sqlite3
from collections.abc import Callable, Iterable
from datetime import datetime
from queue import Empty, Full, Queue
from threading import Thread

from trading_desk.broker.errors import describe_error
from trading_desk.broker.feeds.ingestion import Article, MarketStream, NewsHistory, Stream
from trading_desk.broker.feeds.market_stream import FEED as MARKET_FEED
from trading_desk.broker.feeds.stream_thread import utc_now
from trading_desk.config.ingestion import IngestionPolicy
from trading_desk.contracts.market_data import MarketObservation
from trading_desk.signals.data.freshness import Readiness, readiness
from trading_desk.signals.data.news import FetchRequest, FetchResult, NewsRecovery
from trading_desk.signals.data.subscriptions import Selection, changes, select
from trading_desk.storage.database import Database
from trading_desk.storage.ingestion.blob_store import BlobError
from trading_desk.storage.ingestion.feed_store import FeedStore
from trading_desk.storage.ingestion.ingestion_store import IngestionStore, IntegrityError

PERSISTENCE_ERRORS = (sqlite3.Error, OSError, BlobError)


class Fetcher:
    """One background thread performing REST page reads, one request at a time."""

    def __init__(self, source: NewsHistory):
        self.source = source
        self.requests: Queue[FetchRequest | None] = Queue(maxsize=1)
        self.results: Queue[FetchResult] = Queue()
        self.thread = Thread(target=self._run, name="news-backfill", daemon=True)

    def start(self) -> None:
        self.thread.start()

    def submit(self, request: FetchRequest) -> None:
        """Queue the newest request; a not-yet-started request it supersedes is dropped."""
        try:
            self.requests.get_nowait()
        except Empty:
            pass
        self.requests.put_nowait(request)  # only the writer submits, so this cannot fill

    def collect(self) -> list[FetchResult]:
        collected: list[FetchResult] = []
        while True:
            try:
                collected.append(self.results.get_nowait())
            except Empty:
                return collected

    def _run(self) -> None:
        while (request := self.requests.get()) is not None:
            try:
                page = self.source.page(request.start, request.end, request.token)
                self.results.put(FetchResult(request, page=page))
            except Exception as exc:  # reported to the writer, never raised on this thread
                self.results.put(FetchResult(request, error=exc))

    def close(self) -> None:
        try:
            self.requests.put(None, timeout=1)
        except Full:
            pass
        if self.thread.is_alive():
            self.thread.join(5)


class Ingestion:
    def __init__(
        self,
        db: Database,
        journal: IngestionStore,
        feeds: FeedStore,
        policy: IngestionPolicy,
        news_history: NewsHistory,
        news_stream: Stream[Article],
        market_stream: MarketStream,
        clock: Callable[[], datetime] = utc_now,
    ):
        self.journal, self.feeds, self.policy, self.clock = journal, feeds, policy, clock
        self.news_stream, self.market_stream = news_stream, market_stream
        self.news = NewsRecovery(db, journal, feeds, policy, news_stream.drain, clock)
        self.fetcher = Fetcher(news_history)
        self.selection: Selection | None = None
        self.streamed: tuple[str, ...] = ()
        self.market_connected = False
        self.persistence_failures = 0
        self.market_conflicts = 0
        self.last_error = ""
        self.queue_depth = 0  # signals drained by the last step: the backlog it found
        self._restart = False

    def start(self) -> None:
        self.fetcher.start()
        self.news_stream.start()
        self.market_stream.start()

    def close(self) -> None:
        self.fetcher.close()
        self.news_stream.close()
        self.market_stream.close()

    def step(self) -> None:
        """One bounded writer step; never blocks on the network."""
        drained_at = self.clock()
        try:
            if self._restart and self.news.connected:
                self.news.invalidate(drained_at, "persistence failure")
                self.news.begin(drained_at)
                self._restart = False
            news = self.news_stream.drain()
            for signal in news:
                self.news.on_signal(signal)
            for result in self.fetcher.collect():
                self.news.on_result(result)
            request = self.news.next_request(drained_at)
            if request is not None:
                self.fetcher.submit(request)
            self.news.tick(drained_at)
            market_signals = self.market_stream.drain()
            self.queue_depth = len(news) + len(market_signals)
            for market in market_signals:
                self._market(market.kind, market.at, market.item)
        except PERSISTENCE_ERRORS as exc:
            self.persistence_failures += 1
            self.last_error = describe_error(exc)
            self.news.target, self.news.pending = None, None
            self._restart = True

    def _market(self, kind: str, at: datetime, item: MarketObservation | None) -> None:
        if kind == "item" and item is not None:
            try:
                self.journal.append_market(item, self.clock())
            except IntegrityError:
                self.market_conflicts += 1  # same identity, different values; first kept
        elif kind == "connected":
            self.market_connected = True
            self.feeds.close_gaps(
                MARKET_FEED,
                at,
                "stream reconnected",
                "stream observations inside the gap are not recovered",
            )
        elif kind == "disconnected":
            self.market_connected = False
            if not self.feeds.gaps(MARKET_FEED, open_only=True):
                self.feeds.open_gap(MARKET_FEED, 0, "disconnect", at)
        elif kind == "overflow":
            self.feeds.record_loss(
                MARKET_FEED, 0, "queue overflow", at, "dropped stream observations"
            )

    def resubscribe(
        self, held: Iterable[str], opportunities: Iterable[tuple[str, datetime]]
    ) -> Selection:
        """Stream the actual union of held names, SPY and active opportunities (max 30)."""
        selection = select(
            held, opportunities, self.policy.stream_capacity, self.policy.index_symbol
        )
        remove, add = changes(self.streamed, selection.symbols)
        if remove or add:
            self.market_stream.change(remove, add)
        self.selection, self.streamed = selection, selection.symbols
        return selection

    def stats(self) -> dict[str, int | str]:
        """Counters for health reporting; budget counters live on the shared budget."""
        return {
            "news_pages": self.news.pages,
            "news_duplicates": self.news.duplicates,
            "news_conflicts": self.news.conflicts,
            "news_fetch_failures": self.news.failures,
            "market_conflicts": self.market_conflicts,
            "persistence_failures": self.persistence_failures,
            "omitted_symbols": len(self.selection.omitted) if self.selection else 0,
            "queue_depth": self.queue_depth,
            "last_error": self.last_error,
        }

    def readiness(self) -> Readiness:
        return readiness(
            self.news.state(),
            self.news.connected and self.news.target is not None,
            self.feeds.gaps(open_only=True),
            self.market_connected,
            self.selection,
        )
