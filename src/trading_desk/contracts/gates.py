"""Gate jobs and budget reservations. Protective and reconciliation work never enters here."""

from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Literal

from pydantic import AwareDatetime, Field

from trading_desk.contracts.events import Record

JobKind = Literal["held_position", "primary_news", "schedule", "audit"]
JobStatus = Literal["pending", "leased", "completed", "expired", "failed"]
BudgetKind = Literal["triage", "research", "schedule", "audit", "review"]
ReservationStatus = Literal["reserved", "dispatched", "settled", "released"]


class JobRequest(Record):
    """A candidate job. `dedupe_key` is unique forever; `cooldown_key` suppresses for a while."""

    job_id: str = Field(min_length=1)
    kind: JobKind
    source_ref: str = Field(min_length=1)
    priority: int = Field(ge=0)
    dedupe_key: str = Field(min_length=1)
    cooldown_key: str | None = None
    cooldown_seconds: int = Field(default=0, ge=0)
    due_at: AwareDatetime
    deadline: AwareDatetime


class Job(Record):
    job_id: str
    kind: JobKind
    source_ref: str
    priority: int
    seq: int
    due_at: AwareDatetime
    deadline: AwareDatetime
    status: JobStatus
    lease_generation: int = 0
    lease_expires_at: AwareDatetime | None = None
    updated_at: AwareDatetime


class Transition(Record):
    job_id: str | None
    source_ref: str
    at: AwareDatetime
    transition: str
    reason: str = ""


class Reservation(Record):
    operation_id: str
    kind: BudgetKind
    day: str
    month: str
    reserved_cost: Decimal = Field(ge=0)
    status: ReservationStatus
    actual_cost: Decimal | None = None
    attempts: int = 0


@dataclass(frozen=True)
class Usage:
    """Spend and request counts against the budget caps, summed under the write lock."""

    day_cost: Decimal = Decimal(0)
    month_cost: Decimal = Decimal(0)
    day_counts: dict[str, int] = field(default_factory=dict)
    day_requests: int = 0
    overspent: bool = False


AdmissionCheck = Callable[[Usage], str | None]  # refusal reason, or None when admitted
