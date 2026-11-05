"""Foreground supervision and cross-worktree account mutex; no spawned processes."""

import ctypes
import hashlib
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from trading_desk.broker.errors import describe_error, is_rate_limited
from trading_desk.broker.throttle import MAX_BACKOFF_SECONDS
from trading_desk.contracts.execution import Order
from trading_desk.execution.service import Executor

MAX_RATE_LIMITED_TICKS = 10  # ~2 minutes of sustained 429s before the supervisor gives up


@contextmanager
def writer_lock(account_id: str, state: Path) -> Iterator[None]:
    state.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(account_id.encode()).hexdigest()
    if sys.platform == "win32":
        from ctypes import wintypes

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
        kernel.CreateMutexW.restype = wintypes.HANDLE
        kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel.ReleaseMutex.argtypes = [wintypes.HANDLE]
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel.CreateMutexW(None, False, "Global\\TradingDeskPaper-" + digest)
        if not handle:
            raise OSError("cannot create account writer mutex")
        status = kernel.WaitForSingleObject(handle, 0)
        if status not in (0, 0x80):  # acquired or abandoned owner; reconcile either way
            kernel.CloseHandle(handle)
            raise RuntimeError("another trading writer owns this paper account")
        try:
            yield
        finally:
            kernel.ReleaseMutex(handle)
            kernel.CloseHandle(handle)
    else:
        import fcntl

        with (state / "writer.lock").open("a") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            try:
                yield
            finally:
                fcntl.flock(stream, fcntl.LOCK_UN)


def backoff_seconds(streak: int) -> float:
    """Pause after consecutive broker rate limits: 2, 4, 8 ... capped at the client maximum."""
    return min(MAX_BACKOFF_SECONDS, float(2 ** min(streak, 5)))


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
    limited = 0  # consecutive HTTP 429 ticks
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
                if not is_rate_limited(exc) or limited >= MAX_RATE_LIMITED_TICKS:
                    raise
                limited += 1
                executor.store.set("ready", "0")
                executor.store.activity("rate_limited", now, describe_error(exc))
                sleep(backoff_seconds(limited))
                continue
            limited = 0
            executor.store.set("heartbeat", now.isoformat())
            if once or (until is not None and until()):
                return
            sleep(executor.poll_interval())
    finally:
        executor.store.set("ready", "0")
        stop.unlink(missing_ok=True)
