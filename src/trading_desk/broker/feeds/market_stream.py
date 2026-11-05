"""Read-only IEX quote and minute-bar stream for the selected (at most 30) symbols.

Bars carry volume; quotes never stand in for volume. Changes remove before adding so a
full subscription set never exceeds the plan limit, even briefly.
"""

from collections.abc import Iterable
from typing import Any, Literal

from alpaca.data.enums import DataFeed
from alpaca.data.live.stock import StockDataStream

from trading_desk.broker.feeds.ingestion import StreamSignal
from trading_desk.broker.feeds.market_data import observation_from_raw
from trading_desk.broker.feeds.news_stream import WEBSOCKET
from trading_desk.broker.feeds.stream_thread import SignalHooks, StreamThread
from trading_desk.contracts.market_data import MarketObservation

FEED = "iex-stream"  # feed name for gap records; IEX is the only live market feed


class _SDKMarket(SignalHooks, StockDataStream):
    pass


class IexStream:
    def __init__(self, key: str, secret: str, run_id: str, queue_size: int = 1024):
        self.run_id = run_id
        self.runner = StreamThread[MarketObservation]("iex-stream", queue_size)
        self.malformed = 0
        self.symbols: set[str] = set()
        self.stream = _SDKMarket(
            key, secret, feed=DataFeed.IEX, raw_data=True, websocket_params=WEBSOCKET
        )
        self.stream.runner = self.runner

    async def _receive(self, raw: Any) -> None:
        """Raw mode: `raw` is the decoded provider message dict."""
        received = self.runner.clock()
        kind: Literal["quote", "bar"] = "quote" if raw.get("T") == "q" else "bar"
        try:
            observation = observation_from_raw(
                raw, str(raw["S"]), kind, "iex", received, self.run_id
            )
        except (KeyError, ValueError):
            self.malformed += 1
            return
        self.runner.offer("item", observation)

    def change(self, remove: Iterable[str], add: Iterable[str]) -> None:
        gone = sorted(set(remove) & self.symbols)
        new = sorted(set(add) - self.symbols)
        if gone:
            self.stream.unsubscribe_quotes(*gone)
            self.stream.unsubscribe_bars(*gone)
            self.symbols -= set(gone)
        if new:
            self.stream.subscribe_quotes(self._receive, *new)
            self.stream.subscribe_bars(self._receive, *new)
            self.symbols |= set(new)

    def start(self) -> None:
        self.runner.start(self.stream)

    def drain(self) -> list[StreamSignal[MarketObservation]]:
        return self.runner.drain()

    def close(self) -> None:
        self.runner.close()
