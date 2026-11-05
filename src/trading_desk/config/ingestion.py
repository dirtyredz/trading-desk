"""Validated Phase 1 ingestion policy, separate from execution settings. Versioned, nonsecret."""

import tomllib
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class IngestionPolicy(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)
    version: Literal[1] = 1
    news_feed: Literal["alpaca-news"] = "alpaca-news"
    # Each recovery pass re-reads this much before the durable cursor.
    overlap_minutes: int = Field(default=5, ge=1, le=60)
    # First startup: covers 18 h before the current session open for a start up to the
    # 16:00 close (09:30 - 18 h = 15:30 the day before, 24.5 h before 16:00) plus margin.
    initial_lookback_hours: int = Field(default=26, ge=18, le=72)
    page_size: int = Field(default=50, ge=1, le=50)
    # Background starts per minute; each also counts against the shared 150/min REST budget.
    background_per_minute: int = Field(default=15, ge=1, le=30)
    stream_capacity: int = Field(default=30, ge=1, le=30)  # Basic plan symbol limit
    index_symbol: str = "SPY"
    queue_size: int = Field(default=1024, ge=16)
    # While caught up, completed news coverage advances at most this often.
    cursor_flush_seconds: int = Field(default=60, ge=1)


def load_ingestion(root: Path) -> IngestionPolicy:
    with (root / "config/ingestion.toml").open("rb") as stream:
        return IngestionPolicy.model_validate(tomllib.load(stream))
