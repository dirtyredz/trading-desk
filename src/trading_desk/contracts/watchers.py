"""Watcher triggers and the owner inputs that configure them (morning plan, calendar).

A trigger is informational work for the gates; it never carries entry authority. Plans and
calendar snapshots are owner-supplied, versioned files; unknown fields (risk settings
included) are rejected, and unknown coverage stays unknown.
"""

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from trading_desk.contracts.events import RunRecord

TriggerKind = Literal["level", "move", "index_move", "position", "order", "schedule"]


class Trigger(RunRecord):
    trigger_id: str = Field(min_length=1)
    watcher: str = Field(min_length=1)
    kind: TriggerKind
    symbol: str | None = None
    at: AwareDatetime  # the market/event instant that caused it
    deadline: AwareDatetime  # work for it is worthless afterwards; never renewed
    detail: str = ""
    authority: Literal["informational"] = "informational"


class _Input(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)


class Level(_Input):
    symbol: str = Field(min_length=1)
    price: Decimal = Field(gt=0)
    direction: Literal["above", "below"]
    # Re-arm only after price retreats this fraction back through the level.
    reset_pct: Decimal = Field(default=Decimal(".002"), ge=0, lt=1)


class MoveRule(_Input):
    symbol: str = Field(min_length=1)
    window_minutes: int = Field(ge=1, le=60)
    threshold_pct: Decimal = Field(gt=0, lt=1)
    min_volume: Decimal = Field(default=Decimal(0), ge=0)
    # Fraction of the window's one-minute bars that must be present (no inferred volume).
    min_coverage: Decimal = Field(default=Decimal(".8"), gt=0, le=1)


class DailyPlan(_Input):
    plan_version: Literal[1] = 1
    label: Literal["example", "owner"]
    session: date
    created_at: AwareDatetime
    expires_at: AwareDatetime
    watchlist: tuple[str, ...] = ()
    levels: tuple[Level, ...] = ()
    moves: tuple[MoveRule, ...] = ()
    notes: str = ""


class EarningsEntry(_Input):
    symbol: str = Field(min_length=1)
    day: date
    timing: Literal["bmo", "amc", "unknown"] = "unknown"


class CalendarSnapshot(_Input):
    """Provider-neutral import of a free earnings source, plus FOMC days. Advisory only."""

    format_version: Literal[1] = 1
    label: Literal["example", "owner"]
    source: str = Field(min_length=1)
    retrieved_at: AwareDatetime
    coverage_start: date
    coverage_end: date
    symbols: tuple[str, ...] = ()  # the names the source actually covered
    earnings: tuple[EarningsEntry, ...] = ()
    fomc: tuple[date, ...] = ()


SlotKind = Literal["morning_plan", "hourly", "end_of_day", "earnings", "fomc"]


class ScheduleSlot(_Input):
    slot_id: str
    kind: SlotKind
    session: date
    symbol: str | None = None
    due_at: AwareDatetime
    deadline: AwareDatetime
