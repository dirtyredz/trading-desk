"""Stream symbol selection under the plan limit. Pure: no I/O, deterministic order."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Selection:
    symbols: tuple[str, ...]  # what to stream, mandatory first
    omitted: tuple[str, ...]  # wanted but over capacity; use decision-time snapshots
    degraded: bool  # mandatory symbols alone exceed capacity: block new entries


def select(
    held: Iterable[str],
    opportunities: Iterable[tuple[str, datetime]],
    capacity: int,
    index: str = "SPY",
) -> Selection:
    """Index and held names first, then earliest-expiring opportunities (symbol tie-break)."""
    mandatory = [index] + sorted(set(held) - {index})
    earliest: dict[str, datetime] = {}
    for symbol, expires_at in opportunities:
        if symbol not in earliest or expires_at < earliest[symbol]:
            earliest[symbol] = expires_at
    optional = [
        s for s, _ in sorted(earliest.items(), key=lambda kv: (kv[1], kv[0])) if s not in mandatory
    ]
    wanted = mandatory + optional
    return Selection(
        tuple(wanted[:capacity]), tuple(wanted[capacity:]), degraded=len(mandatory) > capacity
    )


def changes(current: Iterable[str], target: Iterable[str]) -> tuple[list[str], list[str]]:
    """(remove, add); apply removals first so a full set never exceeds the limit."""
    now, want = set(current), set(target)
    return sorted(now - want), sorted(want - now)
