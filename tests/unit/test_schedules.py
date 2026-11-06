"""Schedule slots from actual sessions: DST, half days, missed slots and calendar coverage."""

from datetime import UTC, date, datetime
from pathlib import Path

from tests.unit.fakes import Rig
from tests.unit.test_eligibility import HALF_DAY, calendar, ny
from tests.unit.test_watchers import Desk
from trading_desk.contracts.watchers import CalendarSnapshot, EarningsEntry
from trading_desk.signals.data.calendars import earnings_status, load_calendar
from trading_desk.signals.watchers.schedule import slots

ROOT = Path(__file__).resolve().parents[2]


def session(day: date):  # type: ignore[no-untyped-def]
    return next(s for s in calendar() if s.day == day)


def times(day: date) -> list[str]:
    return [s.slot_id for s in slots(session(day))]


def test_regular_day_slots() -> None:
    day = date(2026, 11, 2)
    assert times(day) == [
        "morning_plan:2026-11-02:09:00",
        "hourly:2026-11-02:10:00",
        "hourly:2026-11-02:11:00",
        "hourly:2026-11-02:12:00",
        "hourly:2026-11-02:13:00",
        "hourly:2026-11-02:14:00",
        "hourly:2026-11-02:15:00",
        "end_of_day:2026-11-02:16:15",
    ]


def test_dst_keeps_new_york_wall_clock() -> None:
    before, after = date(2026, 10, 30), date(2026, 11, 2)  # EDT Friday, EST Monday
    assert slots(session(before))[0].due_at.astimezone(UTC).hour == 13
    assert slots(session(after))[0].due_at.astimezone(UTC).hour == 14


def test_half_day_uses_the_actual_close() -> None:
    assert times(HALF_DAY)[-4:] == [
        "hourly:2026-11-27:10:00",
        "hourly:2026-11-27:11:00",
        "hourly:2026-11-27:12:00",
        "end_of_day:2026-11-27:13:15",
    ]


def snapshot(**changes: object) -> CalendarSnapshot:
    base = CalendarSnapshot(
        label="owner",
        source="test feed",
        retrieved_at=datetime(2026, 11, 1, tzinfo=UTC),
        coverage_start=date(2026, 11, 2),
        coverage_end=date(2026, 11, 6),
        symbols=("AAA", "BBB"),
        earnings=(EarningsEntry(symbol="AAA", day=date(2026, 11, 2), timing="amc"),),
        fomc=(date(2026, 11, 4),),
    )
    return base.model_copy(update=changes)


def test_calendar_slots_and_unknown_coverage() -> None:
    monday = [s.slot_id for s in slots(session(date(2026, 11, 2)), snapshot())]
    assert "earnings:2026-11-02:16:30:AAA" in monday
    wednesday = [s.slot_id for s in slots(session(date(2026, 11, 4)), snapshot())]
    assert "fomc:2026-11-04:14:00" in wednesday
    later = [s.slot_id for s in slots(session(date(2026, 11, 9)), snapshot())]
    assert not any(s.startswith(("earnings", "fomc")) for s in later)
    snap = snapshot()
    assert earnings_status(snap, "AAA", date(2026, 11, 2)) == "scheduled"
    assert earnings_status(snap, "BBB", date(2026, 11, 2)) == "none"
    assert earnings_status(snap, "CCC", date(2026, 11, 2)) == "unknown"  # not covered
    assert earnings_status(snap, "AAA", date(2026, 11, 9)) == "unknown"  # outside coverage
    assert earnings_status(None, "AAA", date(2026, 11, 2)) == "unknown"


def test_shipped_calendar_is_a_labelled_example() -> None:
    example = load_calendar(ROOT / "config/calendars.json")
    assert example.label == "example" and example.earnings == () and example.fomc == ()


def test_missed_slots_are_recorded_once_without_work(rig: Rig) -> None:
    desk = Desk(rig)
    day = date(2026, 11, 2)
    today = session(day)
    first = desk.watchers.schedules(today, ny(day, 10, 5))
    assert first == [
        ("morning_plan:2026-11-02:09:00", "missed"),
        ("hourly:2026-11-02:10:00", "fired"),
    ]
    rig.restart()
    desk = Desk(rig)
    assert desk.watchers.schedules(today, ny(day, 10, 6)) == []  # unique per slot
    after_outage = desk.watchers.schedules(today, ny(day, 12, 10))
    assert after_outage == [
        ("hourly:2026-11-02:11:00", "missed"),
        ("hourly:2026-11-02:12:00", "fired"),
    ]
    fired = [t.trigger_id for t in desk.outbox.triggers()]
    assert fired == ["schedule:hourly:2026-11-02:10:00", "schedule:hourly:2026-11-02:12:00"]
    desk.pipeline.deliver(set(), ny(day, 12, 10))
    (job,) = desk.gates.jobs()  # the 10:00 trigger reached the gates after its deadline
    assert job.deadline == ny(day, 12, 15)
    suppressed = [t.reason for t in desk.gates.transitions() if t.transition == "suppressed"]
    assert suppressed == ["deadline already passed"]
    desk.gates.expire(ny(day, 12, 15))
    assert desk.gates.job(job.job_id).status == "expired"  # type: ignore[union-attr]
