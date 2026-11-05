"""Read-only Alpaca news stream (all symbols) feeding a bounded queue of envelopes."""

from typing import Any

from alpaca.data.live.news import NewsDataStream

from trading_desk.broker.feeds.ingestion import Article, StreamSignal
from trading_desk.broker.feeds.news import envelope_from_raw
from trading_desk.broker.feeds.stream_thread import SignalHooks, StreamThread

WEBSOCKET = {"open_timeout": 5, "close_timeout": 2, "ping_interval": 10, "ping_timeout": 10}


class _SDKNews(SignalHooks, NewsDataStream):
    pass


class NewsStream:
    def __init__(self, key: str, secret: str, run_id: str, queue_size: int = 1024):
        self.run_id = run_id
        self.runner = StreamThread[Article]("news-stream", queue_size)
        self.malformed = 0
        self.stream = _SDKNews(key, secret, raw_data=True, websocket_params=WEBSOCKET)
        self.stream.runner = self.runner

    async def receive(self, raw: Any) -> None:
        """Raw mode: `raw` is the decoded provider message dict."""
        received = self.runner.clock()  # stamped on arrival, before any queueing
        try:
            article = envelope_from_raw(raw, received, "stream", self.run_id)
        except (KeyError, ValueError):
            self.malformed += 1  # unparseable provider message; not journaled
            return
        self.runner.offer("item", article)

    def start(self) -> None:
        self.stream.subscribe_news(self.receive, "*")
        self.runner.start(self.stream)

    def drain(self) -> list[StreamSignal[Article]]:
        return self.runner.drain()

    def close(self) -> None:
        self.runner.close()
