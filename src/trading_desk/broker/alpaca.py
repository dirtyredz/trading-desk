"""Official SDK boundary. Explicit paper endpoint and identity on every order."""

import time
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any, Literal, cast
from zoneinfo import ZoneInfo

import requests
from alpaca.common.exceptions import APIError
from alpaca.common.rest import RESTClient
from alpaca.data.enums import DataFeed
from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.historical.news import NewsClient
from alpaca.data.models.news import NewsSet
from alpaca.data.models.quotes import QuoteSet
from alpaca.data.requests import NewsRequest, StockLatestQuoteRequest
from alpaca.trading.client import TradingClient
from alpaca.trading.enums import OrderClass, OrderSide, QueryOrderStatus, TimeInForce
from alpaca.trading.models import Calendar, Clock, TradeAccount
from alpaca.trading.models import Order as SDKOrder
from alpaca.trading.models import Position as SDKPosition
from alpaca.trading.requests import (
    GetCalendarRequest,
    GetOrderByIdRequest,
    GetOrdersRequest,
    LimitOrderRequest,
    MarketOrderRequest,
    StopLossRequest,
    TakeProfitRequest,
)

from trading_desk.broker.base import SubmissionExpired
from trading_desk.broker.throttle import GET_RETRIES, RequestBudget, retry_delay
from trading_desk.broker.updates import Updates
from trading_desk.config.secrets import Credentials
from trading_desk.config.settings import Settings
from trading_desk.contracts.decisions import Quote
from trading_desk.contracts.events import Event
from trading_desk.contracts.execution import Account, Intent, Order, Position, Session


class BoundedSession(requests.Session):
    """Bounded timeouts, a request budget, and 429 backoff. Only GETs are ever retried."""

    def __init__(
        self,
        budget: RequestBudget | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ):
        super().__init__()
        self.budget, self.sleep = budget or RequestBudget(), sleep

    def request(self, method: str, url: str, **kwargs: Any) -> requests.Response:  # type: ignore[override]
        kwargs["timeout"] = (5, 15)
        kwargs["allow_redirects"] = False
        retries = GET_RETRIES if method.upper() == "GET" else 0  # POST/DELETE: no repeats
        for attempt in range(retries + 1):
            self.budget.acquire()
            response = super().request(method, url, **kwargs)
            if response.status_code != 429 or attempt == retries:
                return response
            self.sleep(retry_delay(response.headers, attempt))
        raise AssertionError("unreachable")  # pragma: no cover


def bounded(client: RESTClient) -> None:
    # alpaca-py 0.44 has no public timeout/retry-zero constructor option.
    client._retry = 0
    client._session.close()
    client._session = BoundedSession()
    client._session.trust_env = False


def translate(order: SDKOrder) -> Order:
    if order.side is None or order.type is None:
        raise ValueError("broker order lacks side/type")
    qty = Decimal(order.filled_qty or "0")
    return Order(
        correlation_id=str(order.id),
        order_id=str(order.id),
        client_id=order.client_order_id,
        symbol=order.symbol or "",
        side=order.side.value,
        qty=Decimal(order.qty or "0"),
        filled_qty=qty,
        filled_notional=qty * Decimal(order.filled_avg_price or "0"),
        status=order.status.value,
        order_type=order.type.value,
        limit_price=Decimal(order.limit_price) if order.limit_price else None,
        stop_price=Decimal(order.stop_price) if order.stop_price else None,
        updated_at=order.updated_at or order.created_at,
        legs=tuple(translate(leg) for leg in order.legs or []),
    )


def oco_request(intent: Intent) -> LimitOrderRequest:
    """GTC take-profit/stop exit for shares already held; sized to the filled quantity."""
    return LimitOrderRequest(
        symbol=intent.symbol,
        qty=intent.qty,
        side=OrderSide.SELL,
        time_in_force=TimeInForce.GTC,
        client_order_id=intent.client_id,
        limit_price=float(intent.target),
        order_class=OrderClass.OCO,
        extended_hours=False,
        take_profit=TakeProfitRequest(limit_price=float(intent.target)),
        stop_loss=StopLossRequest(stop_price=float(intent.stop)),
    )


class Alpaca:
    def __init__(self, settings: Settings, credentials: Credentials):
        if not settings.expected_account_id:
            raise ValueError("expected paper-account ID is required in config/paper.toml")
        self.settings = settings
        key, secret = credentials.key.get_secret_value(), credentials.secret.get_secret_value()
        self.trading = TradingClient(key, secret, paper=True, url_override=settings.endpoint)
        self.data = StockHistoricalDataClient(key, secret)
        self.news = NewsClient(key, secret)
        self.updates = Updates(key, secret)
        self._order_ids: dict[str, str] = {}
        for client in (self.trading, self.data, self.news):
            bounded(client)

    def close(self) -> None:
        self.updates.close()
        for client in (self.trading, self.data, self.news):
            client._session.close()

    def account(self) -> Account:
        a = cast(TradeAccount, self.trading.get_account())
        self.settings.verify_account(str(a.id))
        return Account(
            correlation_id=str(a.id),
            account_id=str(a.id),
            equity=Decimal(a.equity or "0"),
            last_equity=Decimal(a.last_equity or "0"),
            cash=Decimal(a.cash or "0"),
            buying_power=Decimal(a.buying_power or "0"),
            blocked=a.trading_blocked or a.account_blocked or a.status.value != "ACTIVE",
        )

    def positions(self) -> list[Position]:
        return [
            Position(
                correlation_id=str(p.asset_id),
                symbol=p.symbol,
                qty=Decimal(p.qty),
                market_value=Decimal(p.market_value or "0"),
            )
            for p in cast(list[SDKPosition], self.trading.get_all_positions())
        ]

    def orders(self) -> list[Order]:
        result = cast(
            list[SDKOrder],
            self.trading.get_orders(
                GetOrdersRequest(status=QueryOrderStatus.OPEN, nested=True, limit=500)
            ),
        )
        if len(result) >= 500:
            raise ValueError("order snapshot may be truncated; recovery required")
        return [translate(o) for o in result]

    def lookup(self, client_id: str) -> Order | None:
        # The nested by-ID read is the only one that includes protective legs. Remember the
        # broker ID after the first resolution so later polls cost one request, not two.
        known = self._order_ids.get(client_id)
        try:
            if known is None:
                known = str(cast(SDKOrder, self.trading.get_order_by_client_id(client_id)).id)
                self._order_ids[client_id] = known
            return translate(
                cast(
                    SDKOrder,
                    self.trading.get_order_by_id(known, GetOrderByIdRequest(nested=True)),
                )
            )
        except APIError as exc:
            if exc.status_code == 404:
                self._order_ids.pop(client_id, None)
                return None
            raise

    def submit(self, intent: Intent) -> Order:
        self.account()  # expected identity is checked again immediately before mutation
        side = OrderSide.BUY if intent.side == "buy" else OrderSide.SELL
        if intent.kind == "entry":
            asset = self.trading.get_asset(intent.symbol)
            if (
                isinstance(asset, dict)
                or not asset.tradable
                or asset.asset_class.value != "us_equity"
            ):
                raise ValueError("asset is not a tradable US equity")
            request = LimitOrderRequest(
                symbol=intent.symbol,
                qty=intent.qty,
                side=side,
                time_in_force=TimeInForce.GTC,
                client_order_id=intent.client_id,
                limit_price=float(intent.limit),
                order_class=OrderClass.BRACKET,
                extended_hours=False,
                take_profit=TakeProfitRequest(limit_price=float(intent.target)),
                stop_loss=StopLossRequest(stop_price=float(intent.stop)),
            )
            if intent.submit_before is None or datetime.now(UTC) >= intent.submit_before:
                raise SubmissionExpired("entry validation expired before POST")
            return translate(cast(SDKOrder, self.trading.submit_order(request)))
        if intent.kind == "protect":
            return translate(cast(SDKOrder, self.trading.submit_order(oco_request(intent))))
        return translate(
            cast(
                SDKOrder,
                self.trading.submit_order(
                    MarketOrderRequest(
                        symbol=intent.symbol,
                        qty=intent.qty,
                        side=side,
                        time_in_force=TimeInForce.DAY,
                        client_order_id=intent.client_id,
                        extended_hours=False,
                    )
                ),
            )
        )

    def cancel(self, order_id: str) -> None:
        self.account()
        self.trading.cancel_order_by_id(order_id)

    def sessions(self, start: date, end: date) -> list[Session]:
        calendars = cast(
            list[Calendar], self.trading.get_calendar(GetCalendarRequest(start=start, end=end))
        )
        ny = ZoneInfo("America/New_York")
        return [
            Session(
                correlation_id=str(c.date),
                day=c.date,
                opens=c.open.replace(tzinfo=ny) if c.open.tzinfo is None else c.open,
                closes=c.close.replace(tzinfo=ny) if c.close.tzinfo is None else c.close,
            )
            for c in calendars
        ]

    def quote(self, symbol: str) -> Quote:
        raw = self.data.get_stock_latest_quote(
            StockLatestQuoteRequest(symbol_or_symbols=symbol, feed=DataFeed.IEX)
        )
        # SDK returns a symbol-keyed dict for latest quotes, not a QuoteSet.
        if isinstance(raw, QuoteSet):
            q = raw[symbol][0]
        else:
            q = raw[symbol]
        return Quote(
            correlation_id=symbol,
            symbol=symbol,
            at=q.timestamp,
            bid=Decimal(str(q.bid_price)),
            ask=Decimal(str(q.ask_price)),
        )

    def clock(self) -> Clock:
        return cast(Clock, self.trading.get_clock())

    def recent_news(self, symbol: str) -> NewsSet:
        return cast(
            NewsSet,
            self.news.get_news(
                NewsRequest(
                    symbols=symbol,
                    start=datetime.now(UTC) - timedelta(hours=24),
                    limit=50,
                    include_content=True,
                )
            ),
        )

    def diagnostic_event(
        self, symbol: str, news_id: str, category: Literal["earnings", "guidance", "analyst"]
    ) -> Event:
        news = next(
            (n for n in self.recent_news(symbol).data["news"] if str(n.id) == news_id), None
        )
        if news is None or news.source.lower() != "benzinga":
            raise ValueError("selected real primary Benzinga news not found")
        # Phase 0 requires explicit owner numeric/category attestation, not an LLM parser.
        return Event(
            correlation_id=news_id,
            event_id=f"{news_id}:{news.updated_at.isoformat()}",
            provider="benzinga",
            revision=news.updated_at.isoformat(),
            published_at=news.created_at,
            received_at=datetime.now(UTC),
            symbols=tuple(news.symbols),
            category=category,
            primary=True,
            quantified=True,
            raw=news.model_dump_json(),
        )
