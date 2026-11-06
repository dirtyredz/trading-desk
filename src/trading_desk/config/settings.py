"""Validated non-secret policy; live mode and endpoint overrides are impossible."""

import tomllib
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Settings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)
    mode: Literal["paper"] = "paper"
    endpoint: Literal["https://paper-api.alpaca.markets"] = "https://paper-api.alpaca.markets"
    expected_account_id: str = ""
    equity: Decimal = Field(default=Decimal("25000"), gt=0)
    max_entries: int = Field(default=4, gt=0, le=4)
    max_positions: int = Field(default=3, gt=0, le=3)
    position_cap: Decimal = Field(default=Decimal(".05"), gt=0, le=Decimal(".05"))
    multi_day_cap: Decimal = Field(default=Decimal(".025"), gt=0, le=Decimal(".025"))
    gross_cap: Decimal = Field(default=Decimal(".15"), gt=0, le=Decimal(".15"))
    risk_cap: Decimal = Field(default=Decimal(".0025"), gt=0, le=Decimal(".0025"))
    turnover_cap: Decimal = Field(default=Decimal(".20"), gt=0, le=Decimal(".20"))
    loss_cap: Decimal = Field(default=Decimal(".01"), gt=0, le=Decimal(".01"))
    stop_pct: Decimal = Field(default=Decimal(".02"), gt=0, lt=1)
    target_pct: Decimal = Field(default=Decimal(".04"), gt=0, lt=1)
    haircut_bps: Decimal = Field(default=Decimal("5"), ge=0)
    cooldown_minutes: int = Field(default=60, ge=60)
    minimum_hold_minutes: int = Field(default=30, ge=30)
    entry_seconds: int = Field(default=30, gt=0, le=60)
    # Phase 1 requirement: an executable IEX quote is at most three seconds old.
    quote_seconds: int = Field(default=3, gt=0, le=30)
    # The account/position reconciliation an entry relies on is at most this old at POST.
    account_seconds: int = Field(default=10, gt=0, le=10)
    # Max bid/ask spread (fraction of ask) as a fraction of the stop distance:
    # 0.125 x 2% stop = 0.25%.
    max_spread_stop_fraction: Decimal = Field(default=Decimal(".125"), gt=0, le=1)
    clock_skew_seconds: int = Field(default=2, ge=0, le=5)
    max_margin_multiplier: Literal[1] = 1
    feed: Literal["iex"] = "iex"
    universe: tuple[str, ...] = ()
    fomc_days: tuple[date, ...] = ()
    calendar_verified_through: date | None = None
    earnings_known: tuple[str, ...] = ()

    def verify_account(self, account_id: str) -> None:
        if not self.expected_account_id:
            raise ValueError(
                "expected_account_id is empty; run paper-check to discover the paper account ID"
            )
        if account_id != self.expected_account_id:
            raise ValueError(
                f"paper-account ID mismatch: observed {account_id}, "
                f"expected {self.expected_account_id}"
            )


def load_settings(root: Path) -> Settings:
    with (root / "config/paper.toml").open("rb") as stream:
        values = tomllib.load(stream)
    with (root / "config/universe.toml").open("rb") as stream:
        values.update(tomllib.load(stream))
    return Settings.model_validate(values)
