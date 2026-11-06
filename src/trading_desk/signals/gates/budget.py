"""Budget admission rules and the reservation workflow over the budget store.

Caps are inclusive (reaching a cap exactly is allowed). Non-protected kinds stop at the daily
cap minus the protected amount, so audits and review always keep their share. A recorded
overspend blocks every further admission; it is never clamped away. The rules are pure; the
store evaluates them while it holds the write lock. Protection, reconciliation and session
exits never consult a budget.
"""

from datetime import datetime
from decimal import Decimal

from trading_desk.config.gates import BudgetPolicy
from trading_desk.contracts.gates import BudgetKind, Reservation
from trading_desk.storage.signals.budget_store import BudgetStore, Usage


def refusal(policy: BudgetPolicy, kind: BudgetKind, cost: Decimal, usage: Usage) -> str | None:
    if cost < 0:
        return "negative reservation"
    if usage.overspent:
        return "recorded overspend blocks admission"
    daily = policy.daily_cost
    if kind not in policy.protected_kinds:
        daily -= policy.protected_daily
    if usage.day_cost + cost > daily:
        return f"daily cost cap {daily}"
    if usage.month_cost + cost > policy.monthly_cost:
        return f"monthly cost cap {policy.monthly_cost}"
    cap = policy.daily_counts.get(kind)
    if cap is not None and usage.day_counts.get(kind, 0) + 1 > cap:
        return f"daily {kind} count cap {cap}"
    return None


def request_refusal(policy: BudgetPolicy, usage: Usage) -> str | None:
    """Every dispatch attempt, retries included, takes one provider request."""
    if usage.overspent:
        return "recorded overspend blocks admission"
    if usage.day_requests + 1 > policy.provider_requests_daily:
        return f"daily provider request cap {policy.provider_requests_daily}"
    return None


class Budgets:
    """Reserve before dispatch, record every attempt, settle actual cost or release unused."""

    def __init__(self, store: BudgetStore, policy: BudgetPolicy):
        self.store, self.policy = store, policy

    def reserve(
        self, operation_id: str, kind: BudgetKind, cost: Decimal, now: datetime
    ) -> Reservation | str:
        return self.store.reserve(
            operation_id, kind, cost, now, lambda usage: refusal(self.policy, kind, cost, usage)
        )

    def dispatch(self, operation_id: str, attempt_id: str, now: datetime) -> str | None:
        return self.store.dispatch(
            operation_id, attempt_id, now, lambda usage: request_refusal(self.policy, usage)
        )

    def settle(self, operation_id: str, actual: Decimal, now: datetime) -> Reservation:
        return self.store.settle(operation_id, actual, now)

    def release(self, operation_id: str, now: datetime) -> None:
        self.store.release(operation_id, now)

    def pressure(self, now: datetime) -> dict[str, str]:
        """Health view: spend against caps and any blocking overspend."""
        usage = self.store.usage(now)
        return {
            "budget_day_cost": f"{usage.day_cost}/{self.policy.daily_cost}",
            "budget_month_cost": f"{usage.month_cost}/{self.policy.monthly_cost}",
            "budget_day_requests": f"{usage.day_requests}/{self.policy.provider_requests_daily}",
            "budget_overspent": str(usage.overspent).lower(),
        }
