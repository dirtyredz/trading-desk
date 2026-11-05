"""Cross-worktree account writer mutex: one trading writer per paper account."""

import ctypes
import hashlib
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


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
