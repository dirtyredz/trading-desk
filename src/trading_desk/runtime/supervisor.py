"""Foreground supervision and cross-worktree account mutex; no spawned processes."""

import ctypes
import hashlib
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from trading_desk.contracts.execution import Order
from trading_desk.execution.service import Executor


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


def run(
    executor: Executor, state: Path, once: bool = False, updates: Callable[[], list[Order]] = list
) -> None:
    stop = state / "stop.request"
    stop.unlink(missing_ok=True)
    try:
        while not stop.exists():
            now = datetime.now(UTC)
            for order in updates():
                executor.ingest_update(order)
            if (state / "kill.request").exists():
                executor.kill("owner kill", now)
                (state / "kill.request").unlink(missing_ok=True)
            executor.tick(now)
            executor.store.set("heartbeat", now.isoformat())
            if once:
                return
            time.sleep(1)
    finally:
        executor.store.set("ready", "0")
        stop.unlink(missing_ok=True)
