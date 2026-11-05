"""Pins the small shared helpers extracted from the executor, supervisor and paper-check."""

from datetime import UTC, datetime

from trading_desk.broker.throttle import RateLimitStreak, backoff_seconds
from trading_desk.contracts.events import session_day
from trading_desk.contracts.execution import client_id_for


class Limited(Exception):
    status_code = 429


def test_client_id_is_stable_and_bounded() -> None:
    assert client_id_for("p") == client_id_for("p") != client_id_for("q")
    assert client_id_for("p").startswith("td-") and len(client_id_for("p")) == 43


def test_session_day_is_the_new_york_date() -> None:
    assert session_day(datetime(2026, 11, 3, 3, 30, tzinfo=UTC)).isoformat() == "2026-11-02"
    assert session_day(datetime(2026, 11, 3, 16, tzinfo=UTC)).isoformat() == "2026-11-03"


def test_streak_backs_off_on_429_and_resets() -> None:
    streak = RateLimitStreak()
    assert [streak.pause_after(Limited()) for _ in range(3)] == [
        backoff_seconds(n) for n in (1, 2, 3)
    ]
    streak.reset()
    assert streak.pause_after(Limited()) == backoff_seconds(1)


def test_streak_refuses_other_errors_and_gives_up_at_the_cap() -> None:
    assert RateLimitStreak().pause_after(ValueError("x")) is None
    capped = RateLimitStreak(max_hits=2)
    assert capped.pause_after(Limited()) is not None
    assert capped.pause_after(Limited()) is not None
    assert capped.pause_after(Limited()) is None
