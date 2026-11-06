"""Broker wrapper that records every call the executor makes, in order, for offline replay.

Arguments and typed results are canonical JSON. A failure is recorded as its type, HTTP
status and secret-redacted text (`describe_error`), then re-raised unchanged. Nothing here
sees credentials: the inner adapter owns them and its requests are never captured.
"""

import json
from collections.abc import Callable
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel

from trading_desk.broker.base import Broker
from trading_desk.broker.errors import describe_error
from trading_desk.contracts.decisions import Quote
from trading_desk.contracts.execution import Account, Intent, Order, Position, Session

Sink = Callable[[str, str, datetime, datetime, str, str], None]


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def encode(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, list):
        return [encode(v) for v in value]
    if isinstance(value, date | datetime):
        return value.isoformat()
    return value


def failure(exc: Exception) -> str:
    status = getattr(exc, "status_code", None)
    return canonical(
        {
            "type": type(exc).__name__,
            "status": status if isinstance(status, int) else None,
            "detail": describe_error(exc),
        }
    )


class RecordingBroker:
    """Satisfies `Broker`; `sink(operation, arguments, invoked, completed, outcome, result)`."""

    def __init__(self, inner: Broker, sink: Sink, clock: Callable[[], datetime]):
        self.inner, self.sink, self.clock = inner, sink, clock

    def _call(self, operation: str, arguments: dict[str, Any], run: Callable[[], Any]) -> Any:
        invoked = self.clock()
        try:
            result = run()
        except Exception as exc:
            self.sink(operation, canonical(arguments), invoked, self.clock(), "error", failure(exc))
            raise
        self.sink(
            operation,
            canonical(arguments),
            invoked,
            self.clock(),
            "result",
            canonical(encode(result)),
        )
        return result

    def account(self) -> Account:
        result: Account = self._call("account", {}, self.inner.account)
        return result

    def positions(self) -> list[Position]:
        result: list[Position] = self._call("positions", {}, self.inner.positions)
        return result

    def orders(self) -> list[Order]:
        result: list[Order] = self._call("orders", {}, self.inner.orders)
        return result

    def lookup(self, client_id: str) -> Order | None:
        result: Order | None = self._call(
            "lookup", {"client_id": client_id}, lambda: self.inner.lookup(client_id)
        )
        return result

    def submit(self, intent: Intent) -> Order:
        result: Order = self._call(
            "submit", {"intent": encode(intent)}, lambda: self.inner.submit(intent)
        )
        return result

    def cancel(self, order_id: str) -> None:
        self._call("cancel", {"order_id": order_id}, lambda: self.inner.cancel(order_id))

    def sessions(self, start: date, end: date) -> list[Session]:
        result: list[Session] = self._call(
            "sessions",
            {"start": start.isoformat(), "end": end.isoformat()},
            lambda: self.inner.sessions(start, end),
        )
        return result

    def quote(self, symbol: str) -> Quote:
        result: Quote = self._call("quote", {"symbol": symbol}, lambda: self.inner.quote(symbol))
        return result

    def drain_updates(self, drain: Callable[[], list[Order]]) -> Callable[[], list[Order]]:
        """Wrap the order-update drain; updates are inputs the executor acts on."""

        def drained() -> list[Order]:
            result: list[Order] = self._call("updates", {}, drain)
            return result

        return drained
