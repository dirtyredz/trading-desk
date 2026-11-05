"""broker/feeds adapters: envelopes, one-page news reads, stream signalling. No network."""

import asyncio
import json
from datetime import UTC, datetime
from typing import Any
from unittest.mock import Mock

import pytest
from alpaca.common.exceptions import APIError

from tests.unit.fakes import NOW
from trading_desk.broker.feeds.ingestion import TokenExpired
from trading_desk.broker.feeds.news import AlpacaNews, envelope_from_raw
from trading_desk.broker.feeds.news_stream import NewsStream
from trading_desk.broker.feeds.stream_thread import SignalHooks, StreamThread
from trading_desk.broker.throttle import BackgroundLane, BudgetDeferred, RequestBudget

RAW = {
    "id": 31,
    "headline": "AAA beats",
    "summary": "EPS 1.10 vs 1.00",
    "content": "<p>body</p>",
    "author": "Benzinga Newsdesk",
    "created_at": "2026-11-02T15:00:00Z",
    "updated_at": "2026-11-02T15:01:00Z",
    "url": "https://example.invalid/a",
    "symbols": ["BBB", "AAA"],
    "source": "Benzinga",
}


def test_envelope_identity_ignores_transport_but_tracks_content() -> None:
    rest, rest_raw = envelope_from_raw(RAW | {"images": []}, NOW, "rest", "run-x")
    stream, _ = envelope_from_raw(RAW | {"T": "n"}, NOW, "stream", "run-x")
    assert rest.event_id == stream.event_id == "alpaca-news:benzinga:31:2026-11-02T15:01:00+00:00"
    assert rest.content_hash == stream.content_hash and rest.raw_hash != stream.raw_hash
    assert rest.symbols == ("AAA", "BBB") and rest.published_at == datetime(
        2026, 11, 2, 15, tzinfo=UTC
    )
    assert json.loads(rest_raw)["images"] == []
    edited, _ = envelope_from_raw(RAW | {"headline": "AAA misses"}, NOW, "rest", "run-x")
    assert edited.event_id == rest.event_id and edited.content_hash != rest.content_hash
    with pytest.raises(ValueError, match="time zone"):
        envelope_from_raw(RAW | {"updated_at": "2026-11-02T15:01:00"}, NOW, "rest", "run-x")


def _api_error(status: int) -> APIError:
    response = Mock(status_code=status)
    return APIError('{"message": "bad token"}', Mock(response=response))  # type: ignore[no-untyped-call]


def test_news_page_returns_its_token_and_maps_token_refusal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    news = AlpacaNews("fake", "fake", RequestBudget(), "run-x", page_size=2, clock=lambda: NOW)
    sent: list[dict[str, Any]] = []

    def fake_get(path: str, fields: dict[str, Any]) -> dict[str, Any]:
        sent.append(fields)
        if fields.get("page_token") == "dead":
            raise _api_error(400)
        return {"news": [RAW], "next_page_token": "next"}

    monkeypatch.setattr(news.client, "get", fake_get)
    try:
        page = news.page(NOW, NOW, None)
        assert page.next_token == "next" and page.articles[0][0].transport == "rest"
        assert page.articles[0][0].received_at == NOW
        assert sent[0]["sort"] == "asc" and sent[0]["limit"] == 2 and "page_token" not in sent[0]
        with pytest.raises(TokenExpired):
            news.page(NOW, NOW, "dead")
    finally:
        news.close()


def test_background_news_is_refused_before_sending_when_the_lane_is_spent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import requests

    sent: list[str] = []
    monkeypatch.setattr(requests.Session, "request", lambda *a, **k: sent.append("sent"))
    lane = BackgroundLane(RequestBudget(150), per_minute=1)
    lane.acquire()  # the minute's only background start is gone
    news = AlpacaNews("fake", "fake", lane, "run-x")
    try:
        with pytest.raises(BudgetDeferred):
            news.page(NOW, NOW, None)
        assert sent == [] and lane.stats.deferred == 1
    finally:
        news.close()


class FakeBase:
    def __init__(self) -> None:
        self.dispatched: list[dict[str, Any]] = []
        self._ws: object | None = None

    async def _start_ws(self) -> None:
        self._ws = object()

    async def _dispatch(self, msg: dict[str, Any]) -> None:
        self.dispatched.append(msg)

    async def close(self) -> None:
        self._ws = None


class Hooked(SignalHooks, FakeBase):
    pass


def test_hooks_signal_connections_once_per_reconnect_and_disconnects() -> None:
    runner = StreamThread[str]("test", 10, clock=lambda: NOW)
    sdk = Hooked()
    sdk.runner = runner

    async def lifecycle() -> None:
        for _ in range(2):
            await sdk._start_ws()
            await sdk._dispatch({"T": "subscription", "news": ["*"]})
            await sdk._dispatch({"T": "subscription", "news": ["*"]})  # a later change
            await sdk._dispatch({"T": "n", "id": 1})
            await sdk.close()
        await sdk.close()  # already closed: no second disconnect

    asyncio.run(lifecycle())
    kinds = [(s.kind, s.connection) for s in runner.drain()]
    assert kinds == [("connected", 1), ("disconnected", 1), ("connected", 2), ("disconnected", 2)]
    assert len(sdk.dispatched) == 6  # every message still reaches the SDK


def test_stream_overflow_is_signalled_after_the_surviving_items() -> None:
    runner = StreamThread[int]("test", 2, clock=lambda: NOW)
    for n in range(3):
        runner.offer("item", n)
    drained = runner.drain()
    assert [s.item for s in drained[:2]] == [0, 1] and drained[-1].kind == "overflow"
    assert runner.dropped == 1 and runner.drain() == []


def test_news_stream_receives_raw_messages_and_counts_malformed_ones() -> None:
    stream = NewsStream("fake", "fake", "run-x", queue_size=4)

    async def deliver() -> None:  # one event loop: the test harness allows a single IPC pair
        await stream.receive(RAW | {"T": "n"})
        await stream.receive({"T": "n", "id": 2})

    asyncio.run(deliver())
    drained = stream.drain()
    assert len(drained) == 1 and drained[0].item is not None
    assert drained[0].item[0].transport == "stream" and stream.malformed == 1
