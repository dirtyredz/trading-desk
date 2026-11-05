"""Alpaca market data: IEX decision-time snapshots and free historical SIP bars (enrichment).

Live/executable data is IEX only. SIP is requested only for windows ending strictly more
than 15 minutes ago, labelled `enrichment`, and stamped with its actual retrieval time.
"""

from collections.abc import Callable, Iterable, Mapping
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Literal

from alpaca.data.enums import DataFeed
from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.requests import StockBarsRequest, StockLatestQuoteRequest
from alpaca.data.timeframe import TimeFrame

from trading_desk.broker.feeds.news import provider_time
from trading_desk.broker.feeds.stream_thread import utc_now
from trading_desk.broker.throttle import Permit
from trading_desk.broker.transport import bounded
from trading_desk.contracts.market_data import SIP_DELAY, MarketObservation

BAR_SECONDS = 60


def _number(value: Any) -> Decimal | None:
    return None if value is None else Decimal(str(value))


def observation_from_raw(
    raw: Mapping[str, Any],
    symbol: str,
    kind: Literal["quote", "bar"],
    feed: Literal["iex", "sip"],
    acquired_at: datetime,
    run_id: str,
) -> MarketObservation:
    """Translate one Alpaca quote/bar (REST JSON or raw stream message)."""
    at = provider_time(raw["t"])
    fields: dict[str, Any] = {}
    if kind == "quote":
        fields = {"bid": _number(raw.get("bp")), "ask": _number(raw.get("ap"))}
    else:
        fields = {
            "bar_seconds": BAR_SECONDS,
            "open": _number(raw.get("o")),
            "high": _number(raw.get("h")),
            "low": _number(raw.get("l")),
            "close": _number(raw.get("c")),
            "volume": _number(raw.get("v")),
        }
    return MarketObservation(
        correlation_id=f"{feed}:{symbol}",
        run_id=run_id,
        observation_id=f"{kind}:{symbol}:{at.isoformat()}",
        symbol=symbol,
        feed=feed,
        kind=kind,
        purpose="live" if feed == "iex" else "enrichment",
        event_at=at,
        acquired_at=acquired_at,
        available_at=acquired_at,
        **fields,
    )


class AlpacaMarketData:
    """Background market reads; `permit` is normally a BackgroundLane over the shared budget."""

    def __init__(
        self,
        key: str,
        secret: str,
        permit: Permit,
        run_id: str,
        clock: Callable[[], datetime] = utc_now,
    ):
        self.client = StockHistoricalDataClient(key, secret)
        bounded(self.client, permit)
        self.run_id, self.clock = run_id, clock

    def latest_quotes(self, symbols: Iterable[str]) -> list[MarketObservation]:
        """One request for many symbols' latest IEX quotes (decision-time snapshots)."""
        request = StockLatestQuoteRequest(symbol_or_symbols=sorted(symbols), feed=DataFeed.IEX)
        response = self.client.get("/stocks/quotes/latest", request.to_request_fields())
        acquired = self.clock()
        assert isinstance(response, dict)
        return [
            observation_from_raw(raw, symbol, "quote", "iex", acquired, self.run_id)
            for symbol, raw in sorted((response.get("quotes") or {}).items())
        ]

    def sip_bars(
        self, symbols: Iterable[str], start: datetime, end: datetime, token: str | None = None
    ) -> tuple[list[MarketObservation], str | None]:
        """One page of one-minute historical SIP bars; refused unless strictly delayed."""
        if self.clock() - (end + timedelta(seconds=BAR_SECONDS)) <= SIP_DELAY:
            raise ValueError("historical SIP window must end more than 15 minutes ago")
        request = StockBarsRequest(
            symbol_or_symbols=sorted(symbols),
            timeframe=TimeFrame.Minute,
            start=start,
            end=end,
            feed=DataFeed.SIP,
            limit=10_000,
        )
        fields = request.to_request_fields() | ({"page_token": token} if token else {})
        response = self.client.get("/stocks/bars", fields)
        acquired = self.clock()
        assert isinstance(response, dict)
        bars = [
            observation_from_raw(raw, symbol, "bar", "sip", acquired, self.run_id)
            for symbol, rows in sorted((response.get("bars") or {}).items())
            for raw in rows
        ]
        return bars, response.get("next_page_token") or None

    def close(self) -> None:
        self.client._session.close()
