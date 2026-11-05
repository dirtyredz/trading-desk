"""One SDK data stream on its own thread. Callbacks only enqueue; the writer drains.

The SDK reconnects silently inside `_run_forever`, so `SignalHooks` overrides its private
`_start_ws`, `_dispatch` and `close` (alpaca-py 0.44) to surface connections, the first
subscription acknowledgment and disconnects as `StreamSignal`s. Test on SDK upgrades.
"""

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime
from queue import Empty, Full, Queue
from threading import Event, Thread
from typing import Any, Protocol

from trading_desk.broker.feeds.ingestion import SignalKind, StreamSignal


def utc_now() -> datetime:
    return datetime.now(UTC)


class SDKStream(Protocol):
    async def _run_forever(self) -> None: ...
    async def stop_ws(self) -> None: ...
    async def close(self) -> None: ...


class StreamThread[T]:
    def __init__(self, name: str, queue_size: int, clock: Callable[[], datetime] = utc_now):
        self.name, self.clock = name, clock
        self.queue: Queue[StreamSignal[T]] = Queue(maxsize=queue_size)
        self.connection = 0
        self.overflowed = False
        self.dropped = 0
        self.started = Event()
        self.loop: asyncio.AbstractEventLoop | None = None
        self.task: asyncio.Task[None] | None = None
        self.thread: Thread | None = None

    def offer(self, kind: SignalKind, item: T | None = None) -> None:
        signal = StreamSignal[T](kind, self.connection, self.clock(), item)
        try:
            self.queue.put_nowait(signal)
        except Full:
            self.overflowed = True
            self.dropped += 1

    def connected(self) -> None:
        self.connection += 1
        self.offer("connected")

    def disconnected(self) -> None:
        self.offer("disconnected")

    def drain(self) -> list[StreamSignal[T]]:
        result: list[StreamSignal[T]] = []
        while True:
            try:
                result.append(self.queue.get_nowait())
            except Empty:
                break
        if self.overflowed:
            # Items were lost somewhere before now; the consumer must recover from now.
            self.overflowed = False
            result.append(StreamSignal[T]("overflow", self.connection, self.clock()))
        return result

    async def _run(self, stream: SDKStream) -> None:
        self.loop = asyncio.get_running_loop()
        self.task = asyncio.current_task()
        self.started.set()
        try:
            await stream._run_forever()
        except asyncio.CancelledError:
            pass
        finally:
            await asyncio.wait_for(stream.close(), timeout=3)

    def start(self, stream: SDKStream) -> None:
        if self.thread is not None:
            return
        self.thread = Thread(target=lambda: asyncio.run(self._run(stream)), name=self.name)
        self.thread.daemon = True
        self.thread.start()
        if not self.started.wait(5):
            raise RuntimeError(f"{self.name} thread failed to start")

    def close(self) -> None:
        if self.loop and self.task and self.thread and self.thread.is_alive():
            self.loop.call_soon_threadsafe(self.task.cancel)
            self.thread.join(5)
            if self.thread.is_alive():
                raise RuntimeError(f"{self.name} thread did not stop")


class SignalHooks:
    """Mixin for an SDK DataStream subclass; place it first in the bases."""

    runner: StreamThread[Any]
    _fresh = False

    async def _start_ws(self) -> None:
        await super()._start_ws()  # type: ignore[misc]
        self._fresh = True

    async def _dispatch(self, msg: dict[str, Any]) -> None:
        if msg.get("T") == "subscription" and self._fresh:
            self._fresh = False  # later acks are subscription changes, not reconnects
            self.runner.connected()
        await super()._dispatch(msg)  # type: ignore[misc]

    async def close(self) -> None:
        if getattr(self, "_ws", None) is not None:
            self.runner.disconnected()
        await super().close()  # type: ignore[misc]
