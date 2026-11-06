"""News catch-up state machine. Runs on the writer thread and performs no network I/O.

Per (re)connection: fix the handoff instant `target` (first subscription acknowledgment),
then run recovery passes over [cursor - overlap, upper] by provider page token. A page and
its continuation commit together; completed coverage (`cursor`) moves only when a pass
ends. When a pass reaches `target`, the stream is drained once more (the generation
barrier) and the feed is marked caught up in one transaction. Disconnect, queue overflow or
a persistence failure invalidates readiness and recovery starts again from durable state.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from trading_desk.broker.feeds.ingestion import Article, NewsPage, StreamSignal, TokenExpired
from trading_desk.broker.throttle import BudgetDeferred
from trading_desk.config.ingestion import IngestionPolicy
from trading_desk.contracts.ingestion import FeedState
from trading_desk.storage.database import Database
from trading_desk.storage.ingestion.feed_store import FeedStore
from trading_desk.storage.ingestion.ingestion_store import IngestionStore, IntegrityError

DEFERRED_RETRY = timedelta(seconds=4)  # background budget refused: try again shortly
MAX_RETRY = timedelta(seconds=60)


@dataclass(frozen=True)
class FetchRequest:
    generation: int
    start: datetime
    end: datetime
    token: str | None


@dataclass(frozen=True)
class FetchResult:
    request: FetchRequest
    page: NewsPage | None = None
    error: BaseException | None = None


class NewsRecovery:
    def __init__(
        self,
        db: Database,
        journal: IngestionStore,
        feeds: FeedStore,
        policy: IngestionPolicy,
        drain: Callable[[], list[StreamSignal[Article]]],
        clock: Callable[[], datetime],
    ):
        self.db, self.journal, self.feeds, self.policy = db, journal, feeds, policy
        self.drain, self.clock = drain, clock
        self.feed = policy.news_feed
        self.connected = False  # the stream's last connection signal
        self.target: datetime | None = None  # this connection's handoff instant
        self.pending: FetchRequest | None = None
        self.not_before: datetime | None = None
        self.failures = 0  # consecutive failed or refused fetches
        self.pages = 0
        self.duplicates = 0
        self.conflicts = 0

    # -- state -------------------------------------------------------------------------

    def state(self) -> FeedState:
        return self.feeds.state(self.feed, self.clock())

    @property
    def ready(self) -> bool:
        return (
            self.target is not None
            and self.state().status == "caught_up"
            and not self.feeds.gaps(self.feed, open_only=True)
        )

    def _pass_start(self, state: FeedState) -> datetime:
        if state.cursor is not None:
            return state.cursor - timedelta(minutes=self.policy.overlap_minutes)
        assert state.recovery_upper is not None
        return state.recovery_upper - timedelta(hours=self.policy.initial_lookback_hours)

    # -- stream signals ----------------------------------------------------------------

    def on_signal(self, signal: StreamSignal[Article]) -> None:
        if signal.kind == "item" and signal.item is not None:
            self._persist((signal.item,))
        elif signal.kind == "connected":
            self.connected = True
            self.begin(signal.at)
        elif signal.kind == "disconnected":
            self.connected = False
            self.invalidate(signal.at, "disconnect")
        elif signal.kind == "overflow":
            # Items were dropped but the stream is still live: recover up to now.
            self.invalidate(signal.at, "queue overflow")
            self.begin(signal.at)

    def begin(self, at: datetime) -> None:
        """A new generation: resume an unfinished pass, else start one ending at `at`."""
        with self.db.transaction():
            state = self.state()
            # A pass interrupted mid-pagination keeps its bound and token, so the provider
            # continues exactly where the last durable page ended.
            unfinished = state.recovery_upper is not None and state.continuation is not None
            self.feeds.save(
                state.model_copy(
                    update={
                        "generation": state.generation + 1,
                        "status": "recovering",
                        "recovery_upper": state.recovery_upper if unfinished else at,
                        "continuation": state.continuation if unfinished else None,
                        "updated_at": self.clock(),
                    }
                )
            )
        self.target, self.pending, self.not_before, self.failures = at, None, None, 0

    def invalidate(self, at: datetime, cause: str) -> None:
        """Readiness off; durable progress (cursor, pass bound, continuation) is kept."""
        with self.db.transaction():
            state = self.state()
            self.feeds.save(state.model_copy(update={"status": "unready", "updated_at": at}))
            if not self.feeds.gaps(self.feed, open_only=True):
                self.feeds.open_gap(self.feed, state.generation, cause, at)
        self.target, self.pending = None, None

    def _persist(self, articles: tuple[Article, ...]) -> None:
        for envelope, raw in articles:
            try:
                if not self.journal.append_news(envelope, raw, self.clock()).new:
                    self.duplicates += 1
            except IntegrityError as exc:
                # Same provider revision, different content: keep the first, record the loss.
                self.conflicts += 1
                self.feeds.record_loss(
                    self.feed, self.state().generation, "revision conflict", self.clock(), str(exc)
                )

    # -- REST recovery -----------------------------------------------------------------

    def next_request(self, now: datetime) -> FetchRequest | None:
        if self.target is None or self.pending is not None:
            return None
        if self.not_before is not None and now < self.not_before:
            return None
        state = self.state()
        if state.status != "recovering" or state.recovery_upper is None:
            return None
        self.pending = FetchRequest(
            state.generation, self._pass_start(state), state.recovery_upper, state.continuation
        )
        return self.pending

    def on_result(self, result: FetchResult) -> None:
        if result.request != self.pending:
            return  # a superseded generation's page; its work is redone from durable state
        self.pending = None
        now = self.clock()
        if result.error is not None:
            self.failures += 1
            if isinstance(result.error, TokenExpired):
                with self.db.transaction():
                    state = self.state()
                    self.feeds.save(state.model_copy(update={"continuation": None}))
            delay = (
                DEFERRED_RETRY
                if isinstance(result.error, BudgetDeferred)
                else min(MAX_RETRY, timedelta(seconds=2**self.failures))
            )
            self.not_before = now + delay
            return
        assert result.page is not None
        self.failures, self.not_before = 0, None
        if result.page.next_token is not None:
            with self.db.transaction():
                self._persist(result.page.articles)
                state = self.state()
                self.feeds.save(
                    state.model_copy(
                        update={"continuation": result.page.next_token, "updated_at": now}
                    )
                )
            self.pages += 1
            return
        self._finish_pass(result.page)

    def _finish_pass(self, page: NewsPage) -> None:
        # Generation barrier: everything the stream delivered so far is handled first.
        generation = self.state().generation
        for signal in self.drain():
            self.on_signal(signal)
        if self.target is None or self.state().generation != generation:
            return  # invalidated meanwhile; the page will be read again by the new pass
        with self.db.transaction():
            self._persist(page.articles)
            state = self.state()
            assert state.recovery_upper is not None
            upper = state.recovery_upper
            cursor = max(upper, state.cursor) if state.cursor else upper
            done = upper >= self.target
            self.feeds.save(
                state.model_copy(
                    update={
                        "cursor": cursor,
                        "continuation": None,
                        "recovery_upper": None if done else self.target,
                        "status": "caught_up" if done else "recovering",
                        "updated_at": self.clock(),
                    }
                )
            )
            if done:
                self.feeds.close_gaps(
                    self.feed,
                    self.clock(),
                    f"generation {generation}: backfilled through {upper.isoformat()}",
                )
        self.pages += 1

    def tick(self, drained_at: datetime) -> None:
        """While caught up on an unbroken connection, completed coverage follows the stream.

        `drained_at` must be taken before the step drained the stream, so every message the
        stream received earlier is already durable; the next recovery's overlap covers any
        message still in flight from the provider.
        """
        if self.target is None:
            return
        state = self.state()
        if state.status != "caught_up" or state.cursor is None:
            return
        if drained_at - state.cursor < timedelta(seconds=self.policy.cursor_flush_seconds):
            return
        with self.db.transaction():
            self.feeds.save(state.model_copy(update={"cursor": drained_at}))
