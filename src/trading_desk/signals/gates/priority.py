"""Deterministic job priority. Pure.

Protective and reconciliation work never enters the job queue: the executor's supervision
does it directly. Inside the queue, held positions come first, then eligible primary news,
schedules and audits; ties break by due time, then durable creation sequence.
"""

from trading_desk.contracts.gates import Job, JobKind

RANK: dict[JobKind, int] = {"held_position": 0, "primary_news": 1, "schedule": 2, "audit": 3}


def rank(kind: JobKind) -> int:
    return RANK[kind]


def order_key(job: Job) -> tuple[int, str, int]:
    """Sort key matching the store's lease order (UTC ISO strings sort chronologically)."""
    return job.priority, job.due_at.isoformat(), job.seq
