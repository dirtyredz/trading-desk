"""Only this interface may perform broker I/O."""

from datetime import date
from typing import Literal, Protocol

from trading_desk.contracts.decisions import Quote
from trading_desk.contracts.events import Event
from trading_desk.contracts.execution import Account, Intent, Order, Position, Session


class SubmissionExpired(RuntimeError):
    """Adapter proves that no POST was made because the validation lease expired."""


class Broker(Protocol):
    def account(self) -> Account: ...
    def positions(self) -> list[Position]: ...
    def orders(self) -> list[Order]: ...
    def lookup(self, client_id: str) -> Order | None: ...
    def submit(self, intent: Intent) -> Order: ...
    def cancel(self, order_id: str) -> None: ...
    def sessions(self, start: date, end: date) -> list[Session]: ...
    def quote(self, symbol: str) -> Quote: ...


class OrderUpdates(Protocol):
    """Read-only order-update stream; drain() yields domain orders, never SDK models."""

    def start(self) -> None: ...
    def drain(self) -> list[Order]: ...


class Diagnostics(Protocol):
    """Owner-diagnostic reads beyond the trading interface (paper-check, supervision feed)."""

    @property
    def updates(self) -> OrderUpdates: ...

    def probe_clock(self) -> None: ...
    def probe_news(self, symbol: str) -> None: ...
    def news_event(
        self, symbol: str, news_id: str, category: Literal["earnings", "guidance", "analyst"]
    ) -> Event: ...


class DeskBroker(Broker, Diagnostics, Protocol):
    """What the owner commands need: trading interface plus diagnostics and updates."""
