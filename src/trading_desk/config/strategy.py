"""Validated Phase 1 strategy timing and authority policy. Versioned, nonsecret.

These are engineering inputs fixed by the Phase 1 plan, not evaluated strategy settings.
"""

import tomllib
from datetime import time
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from trading_desk.contracts.content import content_hash


class StrategyPolicy(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)
    version: Literal[1] = 1
    parser_version: str = "numeric-1"
    # Only these providers, arriving on the authenticated Alpaca feed, can create eligibility.
    approved_sources: tuple[str, ...] = ("benzinga",)
    regular_delay_minutes: int = Field(default=15, ge=15)
    late_receipt_minutes: int = Field(default=5, ge=1, le=5)
    overnight_hours: int = Field(default=18, ge=1, le=18)
    premarket_receipt_cutoff: time = time(9, 35)
    premarket_eligible: time = time(9, 45)
    window_minutes: int = Field(default=15, ge=1, le=15)
    entry_cutoff_minutes: int = Field(default=45, ge=45)  # before the actual session close
    fomc_block: time = time(13, 45)
    clock_skew_seconds: int = Field(default=2, ge=0, le=5)

    def config_hash(self) -> str:
        return content_hash(self.model_dump_json())

    @property
    def policy_version(self) -> str:
        return f"strategy-{self.version}:{self.parser_version}"


def load_strategy(root: Path) -> StrategyPolicy:
    with (root / "config/strategy.toml").open("rb") as stream:
        return StrategyPolicy.model_validate(tomllib.load(stream))
