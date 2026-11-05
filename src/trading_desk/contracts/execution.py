"""Broker-neutral execution snapshots and persisted intent state."""

import hashlib
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import AwareDatetime, Field

from trading_desk.contracts.events import Record

ZERO = Decimal(0)
TERMINAL = {"filled", "canceled", "expired", "rejected", "replaced"}


class Account(Record):
    account_id: str
    equity: Decimal
    last_equity: Decimal
    cash: Decimal
    buying_power: Decimal
    blocked: bool = False


class Session(Record):
    day: date
    opens: AwareDatetime
    closes: AwareDatetime


class Position(Record):
    symbol: str
    qty: Decimal
    market_value: Decimal


class Order(Record):
    order_id: str
    client_id: str
    symbol: str
    side: Literal["buy", "sell"]
    qty: Decimal
    filled_qty: Decimal = ZERO
    filled_notional: Decimal = ZERO
    status: str
    order_type: str = "limit"
    limit_price: Decimal | None = None
    stop_price: Decimal | None = None
    updated_at: AwareDatetime
    legs: tuple["Order", ...] = ()


class Intent(Record):
    intent_id: str
    client_id: str
    symbol: str
    kind: Literal["entry", "exit", "protect"] = "entry"  # protect = OCO exit for a partial fill
    side: Literal["buy", "sell"] = "buy"
    qty: int = Field(gt=0)
    limit: Decimal = Field(gt=0)
    stop: Decimal = Field(gt=0)
    target: Decimal = Field(gt=0)
    created_at: AwareDatetime
    session: date
    cancel_at: AwareDatetime
    submit_before: AwareDatetime | None = None
    exit_at: AwareDatetime
    holding: Literal["intraday", "multi_day"] = "intraday"
    state: str = "prepared"
    filled_qty: Decimal = ZERO
    protection_at: AwareDatetime | None = None
    opened_at: AwareDatetime | None = None
    closed_at: AwareDatetime | None = None


def client_id_for(intent_id: str) -> str:
    """Deterministic broker client order ID: one intent, one ID, across restarts."""
    return "td-" + hashlib.sha256(intent_id.encode()).hexdigest()[:40]
