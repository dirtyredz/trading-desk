"""Validated Phase 1 gate and budget policy, separate from execution settings. Nonsecret.

Budgets are provider-independent counts and costs. Phase 1 dispatches nothing to a model;
the caps are enforced through fakes and stay at the approved initial policy.
"""

import tomllib
from decimal import Decimal
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from trading_desk.contracts.gates import BudgetKind, JobKind


def _counts() -> dict[BudgetKind, int]:
    return {"triage": 1000, "research": 40, "schedule": 8, "audit": 50}


def _cooldowns() -> dict[JobKind, int]:
    return {"held_position": 15, "primary_news": 60}


class BudgetPolicy(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)
    daily_cost: Decimal = Field(default=Decimal(6), gt=0)
    monthly_cost: Decimal = Field(default=Decimal(120), gt=0)
    # Held back each day for audits and review; other kinds stop at daily - protected.
    protected_daily: Decimal = Field(default=Decimal(1), ge=0)
    protected_kinds: tuple[BudgetKind, ...] = ("audit", "review")
    # Per-day counts; a kind without an entry has no count cap (cost caps still apply).
    daily_counts: dict[BudgetKind, int] = Field(default_factory=_counts)
    # Provider requests per day across every dispatch attempt, retries included.
    provider_requests_daily: int = Field(default=2000, gt=0)

    @model_validator(mode="after")
    def _protected_fits(self) -> "BudgetPolicy":
        if self.protected_daily >= self.daily_cost:
            raise ValueError("protected daily budget must leave room for other work")
        return self


class GatePolicy(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)
    version: Literal[1] = 1
    lease_seconds: int = Field(default=300, gt=0)
    cooldown_minutes: dict[JobKind, int] = Field(default_factory=_cooldowns)
    budget: BudgetPolicy = Field(default_factory=BudgetPolicy)


def load_gates(root: Path) -> GatePolicy:
    with (root / "config/gates.toml").open("rb") as stream:
        return GatePolicy.model_validate(tomllib.load(stream))
