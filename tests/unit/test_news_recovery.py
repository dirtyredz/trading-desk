"""Reconnect/backfill: no fixture article is lost and cursors never outrun persistence."""

import threading
import time
from datetime import datetime, timedelta

import pytest

from tests.unit.fakes import NOW, Rig
from tests.unit.ingestion_fakes import article
from trading_desk.broker.feeds.ingestion import Article, NewsPage, StreamSignal, TokenExpired
from trading_desk.broker.throttle import BudgetDeferred
from trading_desk.config.ingestion import IngestionPolicy
from trading_desk.runtime.ingestion import Ingestion
from trading_desk.signals.data.news import FetchResult, NewsRecovery
from trading_desk.storage.ingestion.blob_store import BlobStore
from trading_desk.storage.ingestion.feed_store import FeedStore
from trading_desk.storage.ingestion.ingestion_store import IngestionStore

POLICY = IngestionPolicy(page_size=2)
FEED = POLICY.news_feed


class FakeHistory:
    """Provider history ordered by update time; tokens are offsets into one query."""

    def __init__(self, articles: list[Article]):
        self.articles = articles
        self.calls: list[tuple[datetime, datetime, str | None]] = []
        self.expired: set[str] = set()
        self.deferred = 0

    def page(self, start: datetime, end: datetime, token: str | None) -> NewsPage:
        self.calls.append((start, end, token))
        if self.deferred:
            self.deferred -= 1
            raise BudgetDeferred("background budget")
        if token in self.expired:
            raise TokenExpired("expired")
        rows = sorted(
            (a for a in self.articles if start <= a[0].updated_at <= end),
            key=lambda a: a[0].updated_at,
        )
        offset = int(token) if token else 0
        chunk = rows[offset : offset + POLICY.page_size]
        more = offset + POLICY.page_size < len(rows)
        return NewsPage(tuple(chunk), str(offset + POLICY.page_size) if more else None)


class FakeStream:
    def __init__(self) -> None:
        self.queue: list[StreamSignal[Article]] = []
        self.connection = 0

    def connect(self, at: datetime) -> None:
        self.connection += 1
        self.queue.append(StreamSignal("connected", self.connection, at))

    def push(self, kind: str, at: datetime, item: Article | None = None) -> None:
        self.queue.append(StreamSignal(kind, self.connection, at, item))  # type: ignore[arg-type]

    def drain(self) -> list[StreamSignal[Article]]:
        drained, self.queue = self.queue, []
        return drained

    def start(self) -> None: ...
    def close(self) -> None: ...


class Desk:
    def __init__(self, rig: Rig, history: FakeHistory):
        self.rig, self.history, self.stream = rig, history, FakeStream()
        self.now = NOW
        self.open()

    def open(self) -> None:
        self.journal = IngestionStore(self.rig.db, BlobStore(self.rig.root / "blobs"))
        self.feeds = FeedStore(self.rig.db)
        self.recovery = NewsRecovery(
            self.rig.db, self.journal, self.feeds, POLICY, self.stream.drain, lambda: self.now
        )

    def restart(self) -> None:
        self.rig.restart()
        self.stream = FakeStream()
        self.open()

    def pump(self) -> None:
        for signal in self.stream.drain():
            self.recovery.on_signal(signal)

    def fetch(self, steps: int = 50) -> int:
        """Run fetches synchronously until idle; return how many were issued."""
        issued = 0
        for _ in range(steps):
            self.pump()
            request = self.recovery.next_request(self.now)
            if request is None:
                return issued
            issued += 1
            try:
                result = FetchResult(request, page=self.history.page(*request_args(request)))
            except Exception as exc:
                result = FetchResult(request, error=exc)
            self.recovery.on_result(result)
        raise AssertionError("recovery did not settle")

    def stored(self) -> set[str]:
        return {self.journal.news(o.seq).event_id for o in self.journal.read(kind="news")}


def request_args(request: object) -> tuple[datetime, datetime, str | None]:
    return request.start, request.end, request.token  # type: ignore[attr-defined]


def history(count: int, start: datetime, step: timedelta) -> list[Article]:
    return [article(str(n), f"headline {n}", updated=start + step * n) for n in range(count)]


def test_first_startup_backfills_the_overnight_window_page_by_page(rig: Rig) -> None:
    old = article("old", "too old", updated=NOW - timedelta(hours=27))
    fixture = history(5, NOW - timedelta(hours=20), timedelta(hours=1)) + [old]
    desk = Desk(rig, FakeHistory(fixture))
    desk.stream.connect(NOW)
    assert desk.fetch() == 3
    state = desk.feeds.state(FEED, NOW)
    assert state.status == "caught_up" and state.cursor == NOW and desk.recovery.ready
    assert desk.history.calls[0][:2] == (NOW - timedelta(hours=26), NOW)
    assert desk.stored() == {a[0].event_id for a in fixture[:5]}
    assert not desk.feeds.gaps(FEED, open_only=True)


def test_crash_mid_pagination_resumes_the_durable_continuation(rig: Rig) -> None:
    fixture = history(5, NOW - timedelta(hours=1), timedelta(minutes=10))
    desk = Desk(rig, FakeHistory(fixture))
    desk.stream.connect(NOW)
    desk.pump()
    request = desk.recovery.next_request(NOW)
    assert request is not None
    desk.recovery.on_result(FetchResult(request, page=desk.history.page(*request_args(request))))
    durable = desk.feeds.state(FEED, NOW)
    assert durable.continuation == "2" and durable.cursor is None  # cursor never moves mid-pass
    assert len(desk.stored()) == 2
    desk.restart()  # crash: the second page was never fetched
    later = NOW + timedelta(minutes=30)
    desk.now = later
    late = article("late", "after the crash", updated=NOW + timedelta(minutes=10))
    desk.history.articles.append(late)
    desk.stream.connect(later)
    desk.fetch()
    assert desk.history.calls[1] == (NOW - timedelta(hours=26), NOW, "2")  # resumed exactly
    assert desk.history.calls[-1][:2] == (NOW - timedelta(minutes=5), later)  # overlap pass
    assert desk.stored() == {a[0].event_id for a in fixture} | {late[0].event_id}
    assert desk.feeds.state(FEED, later).cursor == later and desk.recovery.ready


def test_disconnect_discards_in_flight_pages_and_records_the_gap(rig: Rig) -> None:
    fixture = history(4, NOW - timedelta(hours=1), timedelta(minutes=10))
    desk = Desk(rig, FakeHistory(fixture))
    desk.stream.connect(NOW)
    desk.fetch()
    assert desk.recovery.ready
    gone = NOW + timedelta(minutes=2)
    desk.now = gone
    desk.stream.push("disconnected", gone)
    desk.pump()
    assert not desk.recovery.ready
    assert desk.feeds.state(FEED, gone).status == "unready"
    assert [g.cause for g in desk.feeds.gaps(FEED, open_only=True)] == ["disconnect"]
    missed = article("missed", "published while disconnected", updated=gone + timedelta(minutes=1))
    desk.history.articles.append(missed)
    back = gone + timedelta(minutes=3)
    desk.now = back
    desk.stream.connect(back)
    desk.pump()
    stale = desk.recovery.next_request(back)
    assert stale is not None
    desk.stream.connect(back + timedelta(seconds=1))  # flaps before the page returns
    desk.pump()
    desk.recovery.on_result(FetchResult(stale, page=desk.history.page(*request_args(stale))))
    assert desk.feeds.state(FEED, back).cursor == NOW  # the stale page moved nothing
    desk.fetch()
    assert missed[0].event_id in desk.stored() and desk.recovery.ready
    gap = desk.feeds.gaps(FEED)[0]
    assert gap.ended_at is not None and gap.recovery and "backfilled" in gap.recovery


def test_stream_first_receipt_survives_rest_duplicates_and_revisions_stay_separate(
    rig: Rig,
) -> None:
    streamed = article("7", "AAA raises guidance", updated=NOW - timedelta(minutes=2))
    revised = article("7", "AAA raises guidance (updated)", updated=NOW - timedelta(minutes=1))
    rest_copy = (
        streamed[0].model_copy(update={"received_at": NOW, "transport": "rest"}),
        streamed[1],
    )
    desk = Desk(rig, FakeHistory([rest_copy, revised]))
    desk.stream.connect(NOW)
    desk.stream.push("item", NOW - timedelta(minutes=2), streamed)
    desk.fetch()
    revisions = desk.journal.revisions("benzinga", "7")
    assert [r[0] for r in revisions] == [streamed[0].revision, revised[0].revision]
    assert revisions[0][1] == streamed[0].received_at  # stream receipt, not the REST refetch
    assert desk.journal.news(revisions[0][2]).transport == "stream"
    assert desk.recovery.duplicates == 1


def test_expired_token_restarts_the_overlap_and_equal_timestamps_survive(rig: Rig) -> None:
    same = NOW - timedelta(minutes=30)
    fixture = [article(str(n), f"tie {n}", updated=same) for n in range(5)]
    desk = Desk(rig, FakeHistory(fixture))
    desk.history.expired.add("4")
    desk.stream.connect(NOW)
    desk.pump()
    for _ in range(2):
        request = desk.recovery.next_request(NOW)
        assert request is not None
        desk.recovery.on_result(
            FetchResult(request, page=desk.history.page(*request_args(request)))
        )
    request = desk.recovery.next_request(NOW)
    assert request is not None and request.token == "4"
    desk.recovery.on_result(FetchResult(request, error=TokenExpired("expired")))
    assert desk.feeds.state(FEED, NOW).continuation is None
    desk.history.expired.clear()
    desk.now = NOW + timedelta(minutes=1)  # after the retry backoff
    desk.fetch()
    assert desk.history.calls[-3][2] is None  # restarted from the pass start, not a timestamp
    assert desk.stored() == {a[0].event_id for a in fixture}


def test_queue_overflow_invalidates_and_recovers_up_to_the_overflow(rig: Rig) -> None:
    desk = Desk(rig, FakeHistory(history(2, NOW - timedelta(hours=1), timedelta(minutes=1))))
    desk.stream.connect(NOW)
    desk.fetch()
    generation = desk.feeds.state(FEED, NOW).generation
    dropped = article("dropped", "lost from the queue", updated=NOW + timedelta(minutes=4))
    desk.history.articles.append(dropped)
    overflow = NOW + timedelta(minutes=5)
    desk.now = overflow
    desk.stream.push("overflow", overflow)
    desk.pump()
    state = desk.feeds.state(FEED, overflow)
    assert state.status == "recovering" and state.generation == generation + 1
    assert state.recovery_upper == overflow and not desk.recovery.ready
    desk.fetch()
    assert dropped[0].event_id in desk.stored() and desk.recovery.ready


def test_refused_background_budget_keeps_the_continuation_and_retries_later(rig: Rig) -> None:
    desk = Desk(rig, FakeHistory(history(3, NOW - timedelta(hours=1), timedelta(minutes=1))))
    desk.history.deferred = 1
    desk.stream.connect(NOW)
    assert desk.fetch() == 1  # refused, then waits instead of hammering
    assert desk.recovery.next_request(NOW + timedelta(seconds=1)) is None
    desk.now = NOW + timedelta(seconds=5)
    desk.fetch()
    assert desk.recovery.ready and len(desk.stored()) == 3


def test_barrier_refuses_caught_up_when_the_stream_dropped_meanwhile(rig: Rig) -> None:
    desk = Desk(rig, FakeHistory(history(1, NOW - timedelta(hours=1), timedelta(minutes=1))))
    desk.stream.connect(NOW)
    desk.pump()
    request = desk.recovery.next_request(NOW)
    assert request is not None
    desk.stream.push("disconnected", NOW + timedelta(seconds=1))  # arrives with the last page
    desk.recovery.on_result(FetchResult(request, page=desk.history.page(*request_args(request))))
    state = desk.feeds.state(FEED, NOW)
    assert state.status == "unready" and state.cursor is None and not desk.recovery.ready


def test_caught_up_coverage_follows_the_stream_and_conflicts_are_recorded(rig: Rig) -> None:
    desk = Desk(rig, FakeHistory([]))
    desk.stream.connect(NOW)
    desk.fetch()
    desk.recovery.tick(NOW + timedelta(seconds=30))
    assert desk.feeds.state(FEED, NOW).cursor == NOW  # below the flush interval
    desk.recovery.tick(NOW + timedelta(minutes=2))
    assert desk.feeds.state(FEED, NOW).cursor == NOW + timedelta(minutes=2)
    first = article("9", "original", updated=NOW)
    forged = article("9", "different text, same revision", updated=NOW)
    desk.stream.push("item", NOW, first)
    desk.stream.push("item", NOW, forged)
    desk.pump()
    assert desk.recovery.conflicts == 1
    loss = desk.feeds.gaps(FEED)[-1]
    assert loss.cause == "revision conflict" and loss.unresolved and loss.ended_at is not None
    assert desk.recovery.ready  # recorded loss is reported, not an open gap


class BlockingHistory(FakeHistory):
    def __init__(self) -> None:
        super().__init__([])
        self.release = threading.Event()
        self.entered = threading.Event()

    def page(self, start: datetime, end: datetime, token: str | None) -> NewsPage:
        self.entered.set()
        self.release.wait(10)  # a slow broker read or a 429 pause on the backfill thread
        return super().page(start, end, token)


class IdleMarket:
    def __init__(self) -> None:
        self.changes: list[tuple[list[str], list[str]]] = []

    def drain(self) -> list[StreamSignal[object]]:
        return []

    def change(self, remove: list[str], add: list[str]) -> None:
        self.changes.append((list(remove), list(add)))

    def start(self) -> None: ...
    def close(self) -> None: ...


def test_writer_steps_promptly_while_backfill_blocks(rig: Rig) -> None:
    slow = BlockingHistory()
    stream = FakeStream()
    ingestion = Ingestion(
        rig.db,
        IngestionStore(rig.db, BlobStore(rig.root / "blobs")),
        FeedStore(rig.db),
        POLICY,
        slow,
        stream,
        IdleMarket(),  # type: ignore[arg-type]
        clock=lambda: NOW,
    )
    ingestion.start()
    try:
        stream.connect(NOW)
        ingestion.step()
        assert slow.entered.wait(5)
        started = time.monotonic()
        for _ in range(20):
            ingestion.step()  # the writer keeps going; supervision would tick here
        assert time.monotonic() - started < 1.0
        assert not ingestion.readiness().news_ready
        slow.release.set()
        deadline = time.monotonic() + 5
        while not ingestion.news.ready and time.monotonic() < deadline:
            ingestion.step()
            time.sleep(0.01)
        assert ingestion.news.ready
    finally:
        slow.release.set()
        ingestion.close()


def test_persistence_failure_invalidates_and_restarts_recovery(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    stream = FakeStream()
    journal = IngestionStore(rig.db, BlobStore(rig.root / "blobs"))
    ingestion = Ingestion(
        rig.db,
        journal,
        FeedStore(rig.db),
        POLICY,
        FakeHistory([]),
        stream,
        IdleMarket(),  # type: ignore[arg-type]
        clock=lambda: NOW,
    )
    stream.connect(NOW)
    ingestion.step()
    generation = ingestion.news.state().generation

    def broken(*args: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(journal, "append_news", broken)
    stream.push("item", NOW, article())
    ingestion.step()
    assert ingestion.persistence_failures == 1 and not ingestion.news.ready
    monkeypatch.undo()
    ingestion.step()
    state = ingestion.news.state()
    assert state.generation == generation + 1 and state.status == "recovering"
    assert [g.cause for g in ingestion.feeds.gaps(FEED, open_only=True)] == ["persistence failure"]


def test_shipped_policy_loads_and_newer_requests_supersede_queued_ones() -> None:
    from pathlib import Path

    from trading_desk.config.ingestion import load_ingestion
    from trading_desk.runtime.ingestion import Fetcher
    from trading_desk.signals.data.news import FetchRequest

    shipped = load_ingestion(Path(__file__).resolve().parents[2])
    assert shipped.background_per_minute == 15 and shipped.stream_capacity == 30
    fetcher = Fetcher(FakeHistory([]))  # not started: requests stay queued
    old = FetchRequest(1, NOW, NOW, None)
    new = FetchRequest(2, NOW, NOW, None)
    fetcher.submit(old)
    fetcher.submit(new)
    assert fetcher.requests.get_nowait() == new
