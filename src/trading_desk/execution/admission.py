"""Entry evidence at the execution boundary, recomputed from trusted stored records.

The proposal names its evidence by ID only. Provenance comes from where the record is stored:
a Phase 1 opportunity (deterministic, from the authenticated feed) or a legacy owner-attested
diagnostic event. Nothing on the proposal (expiry, flags) can approve an entry.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from trading_desk.contracts.decisions import Proposal
from trading_desk.contracts.events import Event
from trading_desk.contracts.opportunities import Opportunity

Provenance = Literal["opportunity", "diagnostic", "missing"]


@dataclass(frozen=True)
class Admission:
    provenance: Provenance
    reasons: tuple[str, ...]
    expires_at: datetime | None = None  # bounds the submission deadline


def _opportunity(proposal: Proposal, opportunity: Opportunity, now: datetime) -> list[str]:
    reasons: list[str] = []
    if not opportunity.eligible:
        reasons.append("ineligible opportunity: " + "; ".join(opportunity.reasons))
        return reasons
    if proposal.symbol != opportunity.symbol:
        reasons.append("proposal symbol does not match the opportunity")
    assert opportunity.eligible_at is not None and opportunity.expires_at is not None
    if now < opportunity.eligible_at:
        reasons.append("before the opportunity's eligible time")
    if now >= opportunity.expires_at:
        reasons.append("opportunity expired")
    if proposal.holding == "multi_day" and not opportunity.multi_day_allowed:
        reasons.append("multi-day hold not allowed for this opportunity")
    return reasons


def _diagnostic(proposal: Proposal, event: Event, now: datetime) -> list[str]:
    """The Phase 0 owner-attested path: unchanged checks on the stored diagnostic event."""
    if not event.primary or not event.quantified or event.provider != "benzinga":
        return ["eligible primary numeric news required"]
    if (
        proposal.symbol not in event.symbols
        or event.category == "other"
        or now < event.published_at + timedelta(minutes=15)
        or event.received_at > now
        or now - event.published_at > timedelta(hours=24)
        or (proposal.holding == "multi_day" and event.category not in {"earnings", "guidance"})
    ):
        return ["ineligible event"]
    return []


def admit(
    proposal: Proposal, opportunity: Opportunity | None, event: Event | None, now: datetime
) -> Admission:
    if opportunity is not None and event is not None:
        return Admission("missing", ("ambiguous evidence provenance",))
    if opportunity is not None:
        return Admission(
            "opportunity",
            tuple(_opportunity(proposal, opportunity, now)),
            opportunity.expires_at,
        )
    if event is not None:
        return Admission("diagnostic", tuple(_diagnostic(proposal, event, now)))
    return Admission("missing", ("eligible primary numeric news required",))
