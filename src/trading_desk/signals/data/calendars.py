"""Dated calendar inputs: provider-neutral earnings snapshots and FOMC days. Pure reads.

Phase 1 accepts owner-supplied snapshots (source, retrieval time, coverage); no vendor
integration, scraping or invented dates. A name or day outside the snapshot's coverage is
`unknown`, never `none`.
"""

import json
from datetime import date
from pathlib import Path
from typing import Literal

from trading_desk.contracts.watchers import CalendarSnapshot

EarningsStatus = Literal["scheduled", "none", "unknown"]


def parse_calendar(text: str) -> CalendarSnapshot:
    snapshot = CalendarSnapshot.model_validate(json.loads(text))
    if snapshot.coverage_end < snapshot.coverage_start:
        raise ValueError("calendar coverage ends before it starts")
    outside = [
        e
        for e in snapshot.earnings
        if not snapshot.coverage_start <= e.day <= snapshot.coverage_end
    ]
    if outside:
        raise ValueError("calendar lists earnings outside its own coverage")
    return snapshot


def load_calendar(path: Path) -> CalendarSnapshot:
    return parse_calendar(path.read_text(encoding="utf-8"))


def earnings_status(snapshot: CalendarSnapshot | None, symbol: str, day: date) -> EarningsStatus:
    if (
        snapshot is None
        or symbol not in snapshot.symbols
        or not snapshot.coverage_start <= day <= snapshot.coverage_end
    ):
        return "unknown"
    if any(e.symbol == symbol and e.day == day for e in snapshot.earnings):
        return "scheduled"
    return "none"
