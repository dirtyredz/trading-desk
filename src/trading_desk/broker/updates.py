"""Read-only SDK stream thread. Only the writer drains and persists updates."""

import asyncio
from queue import Empty, Full, Queue
from threading import Event, Thread

from alpaca.trading.models import TradeUpdate
from alpaca.trading.stream import TradingStream

from trading_desk.broker.translate import translate
from trading_desk.contracts.execution import Order


class Updates:
    def __init__(self, key: str, secret: str):
        self.stream = TradingStream(
            key,
            secret,
            paper=True,
            websocket_params={
                "open_timeout": 5,
                "close_timeout": 2,
                "ping_interval": 10,
                "ping_timeout": 10,
                "max_queue": 1024,
            },
        )
        self.queue: Queue[TradeUpdate] = Queue(maxsize=1024)
        self.overflow = False
        self.started = Event()
        self.loop: asyncio.AbstractEventLoop | None = None
        self.task: asyncio.Task[None] | None = None
        self.thread: Thread | None = None

    async def receive(self, update: TradeUpdate) -> None:
        try:
            self.queue.put_nowait(update)
        except Full:
            self.overflow = True

    async def _run(self) -> None:
        self.loop = asyncio.get_running_loop()
        self.task = asyncio.current_task()
        self.started.set()
        try:
            await self.stream._run_forever()  # type: ignore[no-untyped-call]
        except asyncio.CancelledError:
            pass
        finally:
            await asyncio.wait_for(self.stream.close(), timeout=3)

    def start(self) -> None:
        if self.thread is not None:
            return
        self.stream.subscribe_trade_updates(self.receive)
        self.thread = Thread(target=lambda: asyncio.run(self._run()), name="paper-order-updates")
        self.thread.start()
        if not self.started.wait(5):
            raise RuntimeError("broker update thread failed to start")

    def drain(self) -> list[Order]:
        if self.overflow:
            raise RuntimeError("broker update queue overflow; restart reconciliation required")
        result: list[Order] = []
        while True:
            try:
                result.append(translate(self.queue.get_nowait().order))
            except Empty:
                return result

    def close(self) -> None:
        if self.loop and self.task and self.thread and self.thread.is_alive():
            self.loop.call_soon_threadsafe(self.task.cancel)
            self.thread.join(5)
            if self.thread.is_alive():
                raise RuntimeError("broker update thread did not stop")
