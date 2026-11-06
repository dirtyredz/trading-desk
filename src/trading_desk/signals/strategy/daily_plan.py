"""Morning-plan validation. A plan names what to watch; it can never change risk.

Rejected: risk-setting fields anywhere in the file, a plan for another session or one already
expired, and symbols outside the owner universe (the index symbol is always allowed). The
checked-in plan is a labelled example; recording requires a dated owner plan.
"""

import json
from datetime import date, datetime
from pathlib import Path
from typing import Any

from trading_desk.contracts.watchers import DailyPlan

RISK_FIELDS = frozenset(
    {
        "qty",
        "quantity",
        "shares",
        "size",
        "notional",
        "equity",
        "stop",
        "stop_pct",
        "target",
        "target_pct",
        "risk",
        "risk_cap",
        "position_cap",
        "max_positions",
        "max_entries",
        "limit_price",
        "leverage",
        "side",
        "order",
    }
)


class PlanError(ValueError):
    """The plan cannot be used for this session."""


def _keys(value: Any) -> set[str]:
    if isinstance(value, dict):
        return set(value) | {k for v in value.values() for k in _keys(v)}
    if isinstance(value, list):
        return {k for v in value for k in _keys(v)}
    return set()


def parse_plan(text: str) -> DailyPlan:
    raw = json.loads(text)
    forbidden = sorted(_keys(raw) & RISK_FIELDS)
    if forbidden:
        raise PlanError("risk-setting fields are not allowed in a plan: " + ", ".join(forbidden))
    return DailyPlan.model_validate(raw)


def load_plan(path: Path) -> DailyPlan:
    return parse_plan(path.read_text(encoding="utf-8"))


def problems(
    plan: DailyPlan,
    session: date,
    now: datetime,
    universe: tuple[str, ...],
    index_symbol: str = "SPY",
    require_owner: bool = True,
) -> list[str]:
    """Reasons this plan may not drive watchers for `session` at `now`; empty when valid."""
    found: list[str] = []
    if require_owner and plan.label != "owner":
        found.append("plan is a labelled example, not an owner plan")
    if plan.session != session:
        found.append(f"plan is for {plan.session.isoformat()}, not {session.isoformat()}")
    if now >= plan.expires_at:
        found.append("plan expired")
    if plan.expires_at <= plan.created_at:
        found.append("plan expires before it was created")
    allowed = set(universe) | {index_symbol}
    named = set(plan.watchlist) | {lv.symbol for lv in plan.levels} | {m.symbol for m in plan.moves}
    unauthorized = sorted(named - allowed)
    if unauthorized:
        found.append("unauthorized symbols: " + ", ".join(unauthorized))
    return found
