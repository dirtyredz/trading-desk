"""Client-side request budget and 429 backoff; keeps all REST use inside Alpaca's 200/min limit."""

import time
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from threading import Lock
from typing import Protocol

from trading_desk.broker.errors import is_rate_limited

# 75% of Alpaca's 200 requests/minute, leaving room for the order stream's REST catch-up and
# for the owner's own tools on the same key. One aggregate budget is shared by every REST
# client of one process (trading, news and market data).
REQUESTS_PER_MINUTE = 150
# Background news/history starts per minute; they also count against the aggregate budget,
# so execution always keeps at least 135 of the 150.
BACKGROUND_PER_MINUTE = 15
WINDOW_SECONDS = 60.0
MAX_BACKOFF_SECONDS = 20.0
GET_RETRIES = 3


class BudgetDeferred(RuntimeError):
    """Background work was refused before sending; its durable continuation stays valid."""


class Permit(Protocol):
    """Called once per HTTP attempt (retries included) before the request is sent."""

    def acquire(self) -> None: ...


@dataclass
class BudgetStats:
    requests: int = 0
    waits: int = 0
    waited_seconds: float = 0.0
    deferred: int = 0


class _Window:
    def __init__(self, per_minute: int, clock: Callable[[], float]):
        if per_minute < 1:
            raise ValueError("request budget must allow at least one request per minute")
        self.per_minute, self.clock = per_minute, clock
        self.sent: deque[float] = deque()

    def wait(self) -> float:
        """Seconds until one more request fits; 0 when it fits now."""
        now = self.clock()
        while self.sent and now - self.sent[0] >= WINDOW_SECONDS:
            self.sent.popleft()
        if len(self.sent) < self.per_minute:
            return 0.0
        return max(0.01, WINDOW_SECONDS - (now - self.sent[0]))

    def take(self) -> None:
        self.sent.append(self.clock())


class RequestBudget:
    """Thread-safe sliding-window limiter shared by all REST clients of one process.

    `acquire` blocks the calling thread until another request fits; it never sleeps while
    holding the lock, so a waiting background thread cannot stall the writer's acquisition.
    """

    def __init__(
        self,
        per_minute: int = REQUESTS_PER_MINUTE,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.window = _Window(per_minute, clock)
        self.per_minute, self.clock, self.sleep = per_minute, clock, sleep
        self.lock = Lock()
        self.stats = BudgetStats()

    def acquire(self) -> None:
        waited = False
        while True:
            with self.lock:
                delay = self.window.wait()
                if delay == 0:
                    self.window.take()
                    self.stats.requests += 1
                    return
                if not waited:
                    self.stats.waits += 1
                    waited = True
                self.stats.waited_seconds += delay
            self.sleep(delay)

    def try_acquire(self) -> bool:
        with self.lock:
            if self.window.wait() > 0:
                return False
            self.window.take()
            self.stats.requests += 1
            return True

    def saturation(self) -> float:
        """Share of the window in use now, 0..1."""
        with self.lock:
            self.window.wait()
            return len(self.window.sent) / self.per_minute


class BackgroundLane:
    """Nonblocking admission for background reads: at most `per_minute` starts, each also
    taken from the aggregate budget. A refusal raises BudgetDeferred instead of waiting."""

    def __init__(
        self,
        aggregate: RequestBudget,
        per_minute: int = BACKGROUND_PER_MINUTE,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.aggregate = aggregate
        self.window = _Window(per_minute, clock)
        self.lock = Lock()
        self.stats = BudgetStats()

    def acquire(self) -> None:
        with self.lock:
            if self.window.wait() > 0 or not self.aggregate.try_acquire():
                self.stats.deferred += 1
                raise BudgetDeferred("background request budget exhausted; retry later")
            self.window.take()
            self.stats.requests += 1


def retry_delay(headers: Mapping[str, str], attempt: int, now_epoch: float | None = None) -> float:
    """Seconds to wait after a 429: Retry-After, else X-RateLimit-Reset, else exponential."""
    hint: float | None = None
    try:
        if "Retry-After" in headers:
            hint = float(headers["Retry-After"])
        elif "X-RateLimit-Reset" in headers:
            hint = float(headers["X-RateLimit-Reset"]) - (now_epoch or time.time())
    except ValueError:
        hint = None
    if hint is None:
        hint = float(2**attempt)
    return min(MAX_BACKOFF_SECONDS, max(0.5, hint))


def backoff_seconds(streak: int) -> float:
    """Pause after consecutive broker rate limits: 2, 4, 8 ... capped at the client maximum."""
    return min(MAX_BACKOFF_SECONDS, float(2 ** min(streak, 5)))


class RateLimitStreak:
    """Consecutive-429 counter for loops that poll the broker and must survive a refusal."""

    def __init__(self, max_hits: int | None = None):
        self.max_hits, self.hits = max_hits, 0

    def pause_after(self, exc: BaseException) -> float | None:
        """Seconds to pause and retry, or None when the caller must re-raise `exc`."""
        if not is_rate_limited(exc) or (self.max_hits is not None and self.hits >= self.max_hits):
            return None
        self.hits += 1
        return backoff_seconds(self.hits)

    def reset(self) -> None:
        self.hits = 0
