"""Provider-independent budgets: atomic caps, idempotent settlement, held uncertainty."""

from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from threading import Barrier, Thread

import pytest

from tests.unit.fakes import NOW
from trading_desk.config.gates import BudgetPolicy
from trading_desk.contracts.content import IntegrityError
from trading_desk.contracts.gates import Reservation
from trading_desk.signals.gates.budget import Budgets
from trading_desk.storage.database import Database
from trading_desk.storage.signals.budget_store import BudgetStore, HeldReservation

D = Decimal


@pytest.fixture
def budgets(tmp_path: Path):  # type: ignore[no-untyped-def]
    db = Database(tmp_path / "b.sqlite3")
    yield Budgets(BudgetStore(db), BudgetPolicy())
    db.close()


def test_daily_cap_boundary_keeps_the_protected_dollar(budgets: Budgets) -> None:
    assert isinstance(budgets.reserve("r1", "research", D(5), NOW), Reservation)  # exactly $5
    assert budgets.reserve("r2", "research", D("0.01"), NOW) == "daily cost cap 5"
    assert isinstance(budgets.reserve("a1", "audit", D(1), NOW), Reservation)  # exactly $6
    assert budgets.reserve("a2", "audit", D("0.01"), NOW) == "daily cost cap 6"


def test_count_cap(budgets: Budgets) -> None:
    for n in range(8):
        assert isinstance(budgets.reserve(f"s{n}", "schedule", D(0), NOW), Reservation)
    assert budgets.reserve("s8", "schedule", D(0), NOW) == "daily schedule count cap 8"


def test_reserve_is_idempotent_per_operation(budgets: Budgets) -> None:
    first = budgets.reserve("r1", "triage", D("0.01"), NOW)
    assert budgets.reserve("r1", "triage", D("0.01"), NOW) == first
    with pytest.raises(IntegrityError):
        budgets.reserve("r1", "triage", D("0.02"), NOW)


def test_settlement_is_idempotent_and_overspend_blocks(budgets: Budgets) -> None:
    budgets.reserve("r1", "research", D(1), NOW)
    budgets.dispatch("r1", "r1#1", NOW)
    assert budgets.settle("r1", D("0.40"), NOW).actual_cost == D("0.40")
    assert budgets.settle("r1", D("0.40"), NOW).status == "settled"
    with pytest.raises(IntegrityError):
        budgets.settle("r1", D("0.50"), NOW)
    budgets.reserve("r2", "research", D(1), NOW)
    budgets.settle("r2", D("1.50"), NOW)  # actual beats reservation: recorded, not clamped
    assert isinstance(budgets.store, BudgetStore)
    assert budgets.store.overspends() == [("r2", D(1), D("1.50"))]
    assert budgets.reserve("r3", "audit", D("0.01"), NOW) == "recorded overspend blocks admission"
    assert budgets.store.usage(NOW).day_cost == D("1.90")


def test_uncertain_dispatch_stays_held(budgets: Budgets) -> None:
    budgets.reserve("r1", "research", D(4), NOW)
    budgets.dispatch("r1", "r1#1", NOW)
    with pytest.raises(HeldReservation):
        budgets.release("r1", NOW)
    assert budgets.reserve("r2", "research", D("1.01"), NOW) == "daily cost cap 5"
    budgets.reserve("r3", "research", D(1), NOW)
    budgets.release("r3", NOW)  # never dispatched: released and returned
    budgets.release("r3", NOW)
    assert isinstance(budgets.reserve("r4", "research", D(1), NOW), Reservation)


def test_every_attempt_takes_a_request(tmp_path: Path) -> None:
    db = Database(tmp_path / "b.sqlite3")
    budgets = Budgets(BudgetStore(db), BudgetPolicy(provider_requests_daily=2))
    budgets.reserve("r1", "triage", D(0), NOW)
    assert budgets.dispatch("r1", "r1#1", NOW) is None
    assert budgets.dispatch("r1", "r1#1", NOW) is None  # the same attempt, recorded once
    assert budgets.dispatch("r1", "r1#2", NOW) is None  # a retry is its own request
    assert budgets.dispatch("r1", "r1#3", NOW) == "daily provider request cap 2"
    assert isinstance(budgets.store, BudgetStore)
    assert budgets.store.get("r1").attempts == 2  # type: ignore[union-attr]
    db.close()


def test_session_and_month_rollover(budgets: Budgets) -> None:
    late = datetime.fromisoformat("2026-12-01T04:59:00+00:00")  # 23:59 New York, Nov 30
    assert isinstance(budgets.reserve("r1", "research", D(5), late), Reservation)
    assert budgets.reserve("r2", "research", D(1), late) == "daily cost cap 5"
    next_day = late + timedelta(minutes=2)  # Dec 1 in New York: new day and month
    usage = budgets.store.usage(next_day)
    assert (usage.day_cost, usage.month_cost) == (D(0), D(0))
    assert isinstance(budgets.reserve("r2", "research", D(5), next_day), Reservation)


def test_monthly_cap(tmp_path: Path) -> None:
    db = Database(tmp_path / "b.sqlite3")
    budgets = Budgets(BudgetStore(db), BudgetPolicy(monthly_cost=D(8)))
    budgets.reserve("d1", "research", D(5), NOW)
    tomorrow = NOW + timedelta(days=1)
    assert budgets.reserve("d2", "research", D("3.01"), tomorrow) == "monthly cost cap 8"
    db.close()


def test_concurrent_reservations_cannot_both_pass(tmp_path: Path) -> None:
    Database(tmp_path / "b.sqlite3").close()  # migrate once
    barrier = Barrier(4)
    results: list[object] = []

    def attempt(n: int) -> None:
        db = Database(tmp_path / "b.sqlite3")  # its own connection
        try:
            barrier.wait()
            results.append(
                Budgets(BudgetStore(db), BudgetPolicy()).reserve(f"r{n}", "research", D(2), NOW)
            )
        finally:
            db.close()

    threads = [Thread(target=attempt, args=(n,)) for n in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    granted = [r for r in results if isinstance(r, Reservation)]
    assert len(granted) == 2 and results.count("daily cost cap 5") == 2
