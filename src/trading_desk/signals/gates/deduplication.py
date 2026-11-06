"""Dedupe and cooldown keys and job requests. Pure; the store applies them atomically.

A story becomes at most one primary-news job per session cohort however many revisions or
symbols it has; a watcher trigger becomes at most one job per trigger ID. Cooldowns are per
kind and symbol. A job's deadline is its source's own expiry and is never renewed.
"""

from datetime import datetime

from trading_desk.config.gates import GatePolicy
from trading_desk.contracts.gates import JobKind, JobRequest
from trading_desk.contracts.opportunities import Opportunity
from trading_desk.signals.gates.priority import rank


def cooldown_key(kind: JobKind, symbol: str | None) -> str | None:
    return f"{kind}:{symbol}" if symbol else None


def request(
    policy: GatePolicy,
    kind: JobKind,
    source_ref: str,
    dedupe_key: str,
    symbol: str | None,
    due_at: datetime,
    deadline: datetime,
) -> JobRequest:
    return JobRequest(
        correlation_id=source_ref,
        job_id=f"job:{dedupe_key}",
        kind=kind,
        source_ref=source_ref,
        priority=rank(kind),
        dedupe_key=dedupe_key,
        cooldown_key=cooldown_key(kind, symbol),
        cooldown_seconds=60 * policy.cooldown_minutes.get(kind, 0),
        due_at=due_at,
        deadline=deadline,
    )


def news_request(policy: GatePolicy, opportunity: Opportunity) -> JobRequest | None:
    """Only an eligible opportunity becomes work; its window is the job's due time/deadline."""
    if not opportunity.eligible or opportunity.eligible_at is None:
        return None
    assert opportunity.expires_at is not None
    return request(
        policy,
        "primary_news",
        opportunity.opportunity_id,
        f"story:{opportunity.cohort_id}",
        opportunity.symbol,
        opportunity.eligible_at,
        opportunity.expires_at,
    )
