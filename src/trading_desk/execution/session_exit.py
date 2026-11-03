"""Use actual broker calendar closes, including half days; persist at entry."""

from datetime import datetime, timedelta

from trading_desk.contracts.execution import Intent, Session


def exit_deadline(sessions: list[Session], multi_day: bool) -> datetime:
    needed = 3 if multi_day else 1
    if len(sessions) < needed:
        raise ValueError("insufficient exchange calendar for holding deadline")
    return sessions[needed - 1].closes - timedelta(minutes=15)


def overdue(intent: Intent, now: datetime) -> bool:
    return intent.closed_at is None and now >= intent.exit_at
