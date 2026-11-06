"""Scheduled work slots from the actual exchange session and the calendar snapshot. Pure.

Morning plan 30 min before the open, hourly checks on the hour inside the session, an
end-of-day review 15 min after the actual close (half days included), earnings checks for
covered names and FOMC days at 14:00 ET. Times come from New York wall clock, so DST is
handled by the zone. A slot found after its deadline (e.g. after a restart) is recorded
missed; expired work is never renewed.
"""

from datetime import date, datetime, time, timedelta

from trading_desk.contracts.events import NEW_YORK
from trading_desk.contracts.execution import Session
from trading_desk.contracts.watchers import CalendarSnapshot, ScheduleSlot, SlotKind

GRACE = timedelta(minutes=15)


def _slot(kind: SlotKind, session: date, due: datetime, symbol: str | None = None) -> ScheduleSlot:
    suffix = f":{symbol}" if symbol else ""
    local = due.astimezone(NEW_YORK).strftime("%H:%M")
    return ScheduleSlot(
        slot_id=f"{kind}:{session.isoformat()}:{local}{suffix}",
        kind=kind,
        session=session,
        symbol=symbol,
        due_at=due,
        deadline=due + GRACE,
    )


def slots(session: Session, calendar: CalendarSnapshot | None = None) -> list[ScheduleSlot]:
    day = session.day
    result = [_slot("morning_plan", day, session.opens - timedelta(minutes=30))]
    hour = datetime.combine(day, time(session.opens.astimezone(NEW_YORK).hour + 1), NEW_YORK)
    while hour < session.closes:
        result.append(_slot("hourly", day, hour))
        hour += timedelta(hours=1)
    result.append(_slot("end_of_day", day, session.closes + timedelta(minutes=15)))
    if calendar is not None and calendar.coverage_start <= day <= calendar.coverage_end:
        for entry in sorted(calendar.earnings, key=lambda e: e.symbol):
            if entry.day != day:
                continue
            due = {
                "bmo": session.opens - timedelta(minutes=15),
                "amc": session.closes + timedelta(minutes=30),
                "unknown": session.opens,
            }[entry.timing]
            result.append(_slot("earnings", day, due, entry.symbol))
        if day in calendar.fomc:
            result.append(_slot("fomc", day, datetime.combine(day, time(14), NEW_YORK)))
    return sorted(result, key=lambda s: (s.due_at, s.slot_id))


def due(
    planned: list[ScheduleSlot], recorded: set[str], now: datetime
) -> list[tuple[ScheduleSlot, str]]:
    """Unrecorded slots whose time has come: `fired` inside the grace, otherwise `missed`."""
    return [
        (slot, "fired" if now < slot.deadline else "missed")
        for slot in planned
        if slot.slot_id not in recorded and slot.due_at <= now
    ]
