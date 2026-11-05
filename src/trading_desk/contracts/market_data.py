"""Market observations with explicit feed provenance. Only live IEX quotes are executable."""

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Literal, Self

from pydantic import AwareDatetime, Field, model_validator

from trading_desk.contracts.decisions import Quote
from trading_desk.contracts.events import RunRecord

SIP_DELAY = timedelta(minutes=15)  # free historical SIP: data strictly older than this


class MarketObservation(RunRecord):
    """A quote, trade or bar as observed by this desk.

    `event_at` is market time (bar start for bars). `acquired_at` is when this desk received it.
    `available_at` is the earliest instant the desk could have known it, never before receipt;
    historical SIP is retrieved only after the free-data delay, so it cannot look live.
    `purpose` keeps live operational inputs apart from retrospective enrichment.
    """

    observation_id: str = Field(min_length=1)
    symbol: str = Field(min_length=1)
    feed: Literal["iex", "sip"]
    kind: Literal["quote", "trade", "bar"]
    purpose: Literal["live", "enrichment"]
    event_at: AwareDatetime
    acquired_at: AwareDatetime
    available_at: AwareDatetime
    bar_seconds: int | None = Field(default=None, gt=0)
    bid: Decimal | None = Field(default=None, gt=0)
    ask: Decimal | None = Field(default=None, gt=0)
    price: Decimal | None = Field(default=None, gt=0)
    size: Decimal | None = Field(default=None, ge=0)
    open: Decimal | None = Field(default=None, gt=0)
    high: Decimal | None = Field(default=None, gt=0)
    low: Decimal | None = Field(default=None, gt=0)
    close: Decimal | None = Field(default=None, gt=0)
    volume: Decimal | None = Field(default=None, ge=0)

    @property
    def covered_until(self) -> datetime:
        """The last market instant this observation describes (a bar's end)."""
        return self.event_at + timedelta(seconds=self.bar_seconds or 0)

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        required = {
            "quote": ("bid", "ask"),
            "trade": ("price", "size"),
            "bar": ("open", "high", "low", "close", "volume", "bar_seconds"),
        }[self.kind]
        missing = [name for name in required if getattr(self, name) is None]
        if missing:
            raise ValueError(f"{self.kind} observation lacks {', '.join(missing)}")
        if self.available_at < self.acquired_at:
            raise ValueError("data cannot be available to the desk before it was received")
        if self.feed == "sip":
            if self.purpose != "enrichment":
                raise ValueError("SIP data is enrichment only; IEX is the live feed")
            if self.acquired_at - self.covered_until <= SIP_DELAY:
                raise ValueError("historical SIP must be strictly older than 15 minutes")
        return self


def executable_quote(observation: MarketObservation) -> Quote:
    """The only bridge from observations to the executor; SIP or enrichment never crosses it."""
    if observation.feed != "iex" or observation.purpose != "live" or observation.kind != "quote":
        raise ValueError("only live IEX quotes are executable")
    assert observation.bid is not None and observation.ask is not None
    return Quote(
        correlation_id=observation.correlation_id,
        run_id=observation.run_id,
        symbol=observation.symbol,
        at=observation.event_at,
        bid=observation.bid,
        ask=observation.ask,
    )
