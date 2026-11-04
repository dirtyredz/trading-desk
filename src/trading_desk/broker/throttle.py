"""Client-side request budget and 429 backoff; keeps polling inside Alpaca's 200/min limit."""

import time
from collections import deque
from collections.abc import Callable, Mapping

# 75% of Alpaca's 200 requests/minute, leaving room for the order stream's REST catch-up and
# for the owner's own tools on the same key. Applied per REST client.
REQUESTS_PER_MINUTE = 150
WINDOW_SECONDS = 60.0
MAX_BACKOFF_SECONDS = 20.0
GET_RETRIES = 3


class RequestBudget:
    """Sliding-window limiter: blocks the caller until another request fits in the window."""

    def __init__(
        self,
        per_minute: int = REQUESTS_PER_MINUTE,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ):
        if per_minute < 1:
            raise ValueError("request budget must allow at least one request per minute")
        self.per_minute, self.clock, self.sleep = per_minute, clock, sleep
        self.sent: deque[float] = deque()

    def acquire(self) -> None:
        while True:
            now = self.clock()
            while self.sent and now - self.sent[0] >= WINDOW_SECONDS:
                self.sent.popleft()
            if len(self.sent) < self.per_minute:
                self.sent.append(now)
                return
            self.sleep(max(0.01, WINDOW_SECONDS - (now - self.sent[0])))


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
