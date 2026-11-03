"""Diagnostic proposals cannot supply quantities or risk overrides."""

from decimal import Decimal
from typing import Literal

from pydantic import AwareDatetime, Field

from trading_desk.contracts.events import Record


class Proposal(Record):
    proposal_id: str
    event_id: str
    symbol: str
    holding: Literal["intraday", "multi_day"] = "intraday"
    expires_at: AwareDatetime


class Quote(Record):
    symbol: str
    at: AwareDatetime
    bid: Decimal = Field(gt=0)
    ask: Decimal = Field(gt=0)
    feed: Literal["iex"] = "iex"


class RiskAssessment(Record):
    approved: bool
    reasons: tuple[str, ...]
