"""Foreground supervision loop; no spawned processes. The writer mutex is in writer_lock."""

import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from trading_desk.broker.errors import describe_error
from trading_desk.broker.throttle import RateLimitStreak
from trading_desk.contracts.execution import Order
from trading_desk.execution.service import Executor

MAX_RATE_LIMITED_TICKS = 10  # ~2 minutes of sustained 429s before the supervisor gives up


def run(
    executor: Executor,
    state: Path,
    once: bool = False,
    updates: Callable[[], list[Order]] = list,
    sleep: Callable[[float], None] = time.sleep,
    until: Callable[[], bool] | None = None,
    deadline: datetime | None = None,
) -> None:
    """Supervise until stopped; `until` ends it after a completed tick, `deadline` is FAILED."""
    stop = state / "stop.request"
    stop.unlink(missing_ok=True)
    streak = RateLimitStreak(MAX_RATE_LIMITED_TICKS)  # consecutive HTTP 429 ticks
    try:
        while not stop.exists():
            now = datetime.now(UTC)
            if deadline is not None and now >= deadline:
                raise RuntimeError("supervision deadline reached before the goal was met")
            try:
                for order in updates():
                    executor.ingest_update(order)
                if (state / "kill.request").exists():
                    executor.kill("owner kill", now)
                    (state / "kill.request").unlink(missing_ok=True)
                executor.tick(now)
            except Exception as exc:
                # A 429 was refused unprocessed and every tick re-reads broker truth, so it
                # needs a pause, not a kill. Authority stays off until a tick completes.
                pause = streak.pause_after(exc)
                if pause is None:
                    raise
                executor.store.set("ready", "0")
                executor.store.activity("rate_limited", now, describe_error(exc))
                sleep(pause)
                continue
            streak.reset()
            executor.store.set("heartbeat", now.isoformat())
            if once or (until is not None and until()):
                return
            sleep(executor.poll_interval())
    finally:
        executor.store.set("ready", "0")
        stop.unlink(missing_ok=True)
