"""2026-11-04 AMD incident: HTTP 429 from an unbounded 1 s polling loop of ~25 requests/tick."""

from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import requests

from tests.unit.fakes import NOW, Rig
from trading_desk.broker.alpaca import oco_request
from trading_desk.broker.throttle import (
    GET_RETRIES,
    MAX_BACKOFF_SECONDS,
    BackgroundLane,
    RequestBudget,
    backoff_seconds,
    retry_delay,
)
from trading_desk.broker.transport import BoundedSession
from trading_desk.contracts.execution import Intent
from trading_desk.contracts.feeds import BudgetDeferred
from trading_desk.execution.service import EXPOSED_POLL_SECONDS, IDLE_POLL_SECONDS
from trading_desk.runtime.supervisor import MAX_RATE_LIMITED_TICKS, run


class Limited(Exception):
    status_code = 429
    message = "rate limit exceeded"


def count_calls(rig: Rig) -> Counter[str]:
    calls: Counter[str] = Counter()
    for name in ("account", "orders", "positions", "lookup", "sessions", "cancel", "quote"):
        original = getattr(rig.broker, name)

        def wrapper(*a: Any, _n: str = name, _o: Any = original, **k: Any) -> Any:
            calls[_n] += 1
            return _o(*a, **k)

        setattr(rig.broker, name, wrapper)
    return calls


def flat_after_trade(rig: Rig) -> None:
    """Two settled entry+exit rounds, as in the incident store (4 terminal intents)."""
    symbols = ("AAA", "BBB")
    entries = [rig.executor.enter(rig.proposal(sym, f"p{n}"), NOW) for n, sym in enumerate(symbols)]
    for intent in entries:
        rig.broker.fill(intent, intent.qty, protection=True)
    later = NOW + timedelta(minutes=1)
    rig.broker.now = later
    for symbol in symbols:
        rig.executor.reduce(symbol, later, "emergency")
        exit_intent = rig.broker.submitted[-1]
        rig.broker.fill(exit_intent, exit_intent.qty)
    rig.executor.refresh(later)
    assert all(i.closed_at is not None for i in rig.store.intents() if i.kind == "entry")


def test_idle_tick_with_settled_history_costs_a_few_requests(rig: Rig) -> None:
    flat_after_trade(rig)
    later = NOW + timedelta(hours=2)
    rig.executor.tick(later)  # warms the per-day calendar cache
    calls = count_calls(rig)
    rig.executor.tick(later + timedelta(seconds=5))
    assert calls["lookup"] == 0  # settled intents are never polled again
    assert sum(calls.values()) <= 3, calls  # account + open orders + positions
    assert rig.executor.poll_interval() == IDLE_POLL_SECONDS


def test_exposed_tick_polls_faster_and_stays_under_budget(rig: Rig) -> None:
    intent = rig.executor.enter(rig.proposal(), NOW)
    rig.broker.fill(intent, intent.qty, protection=True)
    rig.executor.tick(NOW)
    calls = count_calls(rig)
    rig.executor.tick(NOW + timedelta(seconds=2))
    per_tick = sum(calls.values())
    assert per_tick <= 4, calls
    assert rig.executor.poll_interval() == EXPOSED_POLL_SECONDS
    assert per_tick * 60 / EXPOSED_POLL_SECONDS <= 150  # under the 150/min client budget


def test_request_budget_blocks_instead_of_exceeding_the_window() -> None:
    clock = {"t": 0.0}
    slept: list[float] = []

    def sleep(seconds: float) -> None:
        slept.append(seconds)
        clock["t"] += seconds

    budget = RequestBudget(3, clock=lambda: clock["t"], sleep=sleep)
    for _ in range(3):
        budget.acquire()
    assert slept == []
    budget.acquire()  # fourth request in the same minute must wait for the window
    assert slept and sum(slept) >= 59.9


@pytest.mark.parametrize(
    ("headers", "attempt", "expected"),
    [
        ({"Retry-After": "3"}, 0, 3.0),
        ({"Retry-After": "900"}, 0, MAX_BACKOFF_SECONDS),
        ({"X-RateLimit-Reset": "1010"}, 0, 10.0),
        ({}, 2, 4.0),
        ({"Retry-After": "soon"}, 1, 2.0),
    ],
)
def test_retry_delay_honors_headers_and_is_capped(
    headers: dict[str, str], attempt: int, expected: float
) -> None:
    assert retry_delay(headers, attempt, now_epoch=1000.0) == expected


def fake_response(status: int, headers: dict[str, str] | None = None) -> requests.Response:
    response = requests.Response()
    response.status_code = status
    response.headers.update(headers or {})
    return response


def recorder(log: list[str], replies: list[requests.Response] | None) -> Any:
    def fake(self: object, method: str, url: str, **kw: object) -> requests.Response:
        log.append(method)
        return replies.pop(0) if replies else fake_response(429)

    return fake


def test_session_retries_get_after_429_honoring_retry_after(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    replies = [fake_response(429, {"Retry-After": "2"}), fake_response(200)]
    seen: list[str] = []
    monkeypatch.setattr(
        requests.Session,
        "request",
        recorder(seen, replies),
    )
    slept: list[float] = []
    session = BoundedSession(RequestBudget(10, sleep=slept.append), sleep=slept.append)
    assert session.request("GET", "https://x.invalid/orders").status_code == 200
    assert seen == ["GET", "GET"] and slept == [2.0]


def test_session_gives_up_after_bounded_get_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[str] = []
    monkeypatch.setattr(
        requests.Session,
        "request",
        recorder(sent, None),
    )
    session = BoundedSession(RequestBudget(50, sleep=lambda s: None), sleep=lambda s: None)
    assert session.request("GET", "https://x.invalid").status_code == 429
    assert len(sent) == GET_RETRIES + 1


@pytest.mark.parametrize("method", ["POST", "DELETE"])
def test_session_never_repeats_mutations_on_429(
    monkeypatch: pytest.MonkeyPatch, method: str
) -> None:
    sent: list[str] = []
    monkeypatch.setattr(
        requests.Session,
        "request",
        recorder(sent, None),
    )
    session = BoundedSession(RequestBudget(50, sleep=lambda s: None), sleep=lambda s: None)
    assert session.request(method, "https://x.invalid").status_code == 429
    assert sent == [method]


def supervised(rig: Rig, failures: int, tmp_path: Path) -> list[float]:
    pauses: list[float] = []
    left = {"n": failures}
    real_tick = rig.executor.tick

    def flaky(now: datetime) -> None:
        if left["n"] > 0:
            left["n"] -= 1
            raise Limited("429")
        real_tick(now)

    rig.executor.tick = flaky  # type: ignore[method-assign]
    run(rig.executor, tmp_path, once=True, sleep=pauses.append)
    return pauses


def test_supervisor_backs_off_on_429_without_killing(rig: Rig, tmp_path: Path) -> None:
    pauses = supervised(rig, 3, tmp_path)
    assert pauses == [backoff_seconds(1), backoff_seconds(2), backoff_seconds(3)]
    assert not rig.store.get("kill")
    assert rig.store.count("rate_limited", datetime.now(UTC) - timedelta(minutes=1)) == 3


def test_supervisor_gives_up_on_sustained_429(rig: Rig, tmp_path: Path) -> None:
    with pytest.raises(Limited):
        supervised(rig, MAX_RATE_LIMITED_TICKS + 1, tmp_path)


def test_other_errors_still_stop_the_supervisor(rig: Rig, tmp_path: Path) -> None:
    def boom(now: datetime) -> None:
        raise RuntimeError("storage failure")

    rig.executor.tick = boom  # type: ignore[method-assign]
    with pytest.raises(RuntimeError):
        run(rig.executor, tmp_path, once=True, sleep=lambda s: None)


def test_oco_request_protects_exactly_the_filled_quantity(rig: Rig) -> None:
    entry = rig.executor.enter(rig.proposal(), NOW)
    oco = Intent(
        **{**entry.model_dump(), "kind": "protect", "side": "sell", "qty": 1, "client_id": "td-x"}
    )
    request = oco_request(oco)
    assert request.qty == 1 and request.side is not None and request.side.value == "sell"
    assert (
        request.order_class is not None
        and request.order_class.value == "oco"
        and request.time_in_force.value == "gtc"
    )
    assert request.take_profit and request.take_profit.limit_price == float(entry.target)
    assert request.stop_loss and request.stop_loss.stop_price == float(entry.stop)


def test_adapter_lookup_costs_one_request_after_first_resolution() -> None:
    from unittest.mock import Mock

    from tests.unit.test_broker import adapter

    broker = adapter()
    try:
        order = Mock(id="oid-1")
        trading = Mock()
        trading.get_order_by_client_id.return_value = order
        trading.get_order_by_id.side_effect = RuntimeError("stop after request count")
        broker.trading = trading
        for _ in range(3):
            with pytest.raises(RuntimeError):
                broker.lookup("td-1")
        assert trading.get_order_by_client_id.call_count == 1
        assert trading.get_order_by_id.call_count == 3
    finally:
        broker.close()


def test_one_aggregate_budget_spans_every_rest_client() -> None:
    from tests.unit.test_broker import adapter

    broker = adapter()
    try:
        sessions = [c._session for c in (broker.trading, broker.data, broker.news)]
        permits = [s.permit for s in sessions if isinstance(s, BoundedSession)]
        assert len(permits) == 3 and all(p is broker.budget for p in permits)
    finally:
        broker.close()


def test_background_lane_caps_starts_and_draws_on_the_aggregate() -> None:
    clock = {"t": 0.0}
    aggregate = RequestBudget(20, clock=lambda: clock["t"], sleep=lambda s: None)
    lane = BackgroundLane(aggregate, per_minute=15, clock=lambda: clock["t"])
    for _ in range(15):
        lane.acquire()
    with pytest.raises(BudgetDeferred):
        lane.acquire()  # lane spent; it never waits
    assert aggregate.stats.requests == 15 and lane.stats.deferred == 1
    for _ in range(5):
        aggregate.acquire()  # execution still has the rest of the window
    clock["t"] = 61.0
    assert aggregate.saturation() == 0
    for _ in range(20):
        aggregate.acquire()  # foreground fills the window...
    with pytest.raises(BudgetDeferred):
        lane.acquire()  # ...so background is refused although its own lane is empty
    assert aggregate.stats.requests == 40


def test_get_retries_spend_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    replies = [fake_response(429, {"Retry-After": "1"}), fake_response(200)]
    monkeypatch.setattr(requests.Session, "request", recorder([], replies))
    budget = RequestBudget(10, sleep=lambda s: None)
    session = BoundedSession(budget, sleep=lambda s: None)
    assert session.request("GET", "https://x.invalid").status_code == 200
    assert budget.stats.requests == 2


def test_shared_budget_is_thread_safe_and_reports_waits() -> None:
    import threading

    clock = {"t": 0.0}
    lock = threading.Lock()
    waits: list[float] = []

    def sleep(seconds: float) -> None:
        with lock:
            waits.append(seconds)
            clock["t"] += 61.0  # each wait lets the window roll over

    budget = RequestBudget(150, clock=lambda: clock["t"], sleep=sleep)

    def burst() -> None:
        for _ in range(100):
            budget.acquire()

    threads = [threading.Thread(target=burst) for _ in range(3)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    assert budget.stats.requests == 300
    assert len(budget.window.sent) <= 150  # never more than the ceiling in one window
    assert budget.stats.waits >= 1 and budget.stats.waited_seconds > 0
