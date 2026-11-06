"""Pure opportunity eligibility: source authority and exchange-session timing.

Timing uses actual sessions (holidays skipped, half-day closes), the story's publication and
first receipt (revisions never reset either), and only what was observable at the cutoff.
Everything here is immutable once decided; current entry readiness is the executor's job.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from trading_desk.config.strategy import StrategyPolicy
from trading_desk.contracts.events import NEW_YORK
from trading_desk.contracts.execution import Session
from trading_desk.contracts.opportunities import FactKind


@dataclass(frozen=True)
class Timing:
    eligible_at: datetime | None
    expires_at: datetime | None
    research_only: bool
    reasons: tuple[str, ...]


def _at(day: date, clock: time) -> datetime:
    return datetime.combine(day, clock, NEW_YORK)


def timing(
    policy: StrategyPolicy,
    published_at: datetime,
    first_received_at: datetime,
    cutoff: datetime,
    sessions: Sequence[Session],
    fomc_days: Iterable[date] = (),
) -> Timing:
    """Eligible window [eligible_at, expires_at) for one story, or the reasons it has none."""
    skew = timedelta(seconds=policy.clock_skew_seconds)
    if published_at > first_received_at + skew:
        return Timing(None, None, False, ("publication after first receipt",))
    if first_received_at > cutoff + skew or published_at > cutoff + skew:
        return Timing(None, None, False, ("timestamp after the observation cutoff",))
    ordered = sorted(sessions, key=lambda s: s.opens)
    regular = next((s for s in ordered if s.opens <= published_at < s.closes), None)
    reasons: list[str] = []
    research_only = False
    if regular is not None:
        session = regular
        delay = first_received_at - published_at
        if delay > timedelta(minutes=policy.late_receipt_minutes):
            research_only = True
            reasons.append(f"first receipt {delay.total_seconds():.0f}s after publication")
        eligible_at = published_at + timedelta(minutes=policy.regular_delay_minutes)
    else:
        upcoming = next((s for s in ordered if s.opens > published_at), None)
        if upcoming is None:
            return Timing(None, None, False, ("no upcoming exchange session in the calendar",))
        session = upcoming
        if session.opens - published_at > timedelta(hours=policy.overnight_hours):
            reasons.append(f"published more than {policy.overnight_hours} h before the open")
        if first_received_at > _at(session.day, policy.premarket_receipt_cutoff):
            research_only = True
            reasons.append("pre-market story received after the receipt cutoff")
        eligible_at = max(
            _at(session.day, policy.premarket_eligible),
            published_at + timedelta(minutes=policy.regular_delay_minutes),
        )
    expires_at = eligible_at + timedelta(minutes=policy.window_minutes)
    if eligible_at >= session.closes - timedelta(minutes=policy.entry_cutoff_minutes):
        reasons.append("eligible only after the entry cutoff")
    if session.day in set(fomc_days) and eligible_at >= _at(session.day, policy.fomc_block):
        reasons.append("FOMC no-entry window")
    if reasons:
        return Timing(None, None, research_only, tuple(reasons))
    return Timing(eligible_at, expires_at, False, ())


def authority_reasons(
    policy: StrategyPolicy,
    provider: str,
    feed: str,
    trusted_feed: str,
    symbol: str,
    universe: Iterable[str],
    category: FactKind | None,
    abstentions: Sequence[str],
    open_gaps: Sequence[str],
) -> list[str]:
    """Who may create entry eligibility: approved providers on the authenticated feed only."""
    reasons: list[str] = []
    if feed != trusted_feed:
        reasons.append(f"untrusted feed {feed}")
    if provider not in policy.approved_sources:
        reasons.append(f"unapproved source {provider or 'unknown'}")
    if symbol not in set(universe):
        reasons.append("outside universe")
    if category is None:
        reasons.extend(f"no numeric facts: {a}" for a in abstentions or ("parser abstained",))
    if open_gaps:
        reasons.append("unresolved ingestion gap: " + ", ".join(sorted(open_gaps)))
    return reasons


def multi_day_allowed(
    category: FactKind | None, symbol: str, earnings_known: Iterable[str], calendar_known: bool
) -> bool:
    """Unknown earnings coverage blocks multi-day holds only; intraday is unaffected."""
    return category in {"earnings", "guidance"} and calendar_known and symbol in set(earnings_known)
