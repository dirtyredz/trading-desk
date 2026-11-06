"""Budget reservations, dispatch attempts and settlements.

Every mutating call is its own `BEGIN IMMEDIATE` transaction: usage is summed and the
admission check (a policy callable from `signals/gates/budget.py`) runs while the write lock
is held, so concurrent connections cannot both pass a cap. Operation and attempt IDs make
reserve/dispatch/settle/release idempotent. Never call these inside another transaction.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

from trading_desk.contracts.events import session_day
from trading_desk.contracts.gates import BudgetKind, Reservation
from trading_desk.storage.database import Database
from trading_desk.storage.ingestion.ingestion_store import IntegrityError


@dataclass(frozen=True)
class Usage:
    day_cost: Decimal = Decimal(0)
    month_cost: Decimal = Decimal(0)
    day_counts: dict[str, int] = field(default_factory=dict)
    day_requests: int = 0
    overspent: bool = False


Check = Callable[[Usage], str | None]


class HeldReservation(ValueError):
    """A dispatched reservation stays held until its actual cost is reconciled."""


def buckets(now: datetime) -> tuple[str, str]:
    day = session_day(now).isoformat()
    return day, day[:7]


# What a reservation holds against the caps: actual once settled, nothing once released.
_HELD = (
    "CASE WHEN status='settled' THEN actual_cost "
    "WHEN status='released' THEN '0' ELSE reserved_cost END"
)


class BudgetStore:
    def __init__(self, db: Database):
        self.db = db

    def _usage(self, day: str, month: str) -> Usage:
        c = self.db.connection
        day_cost = sum(
            (
                Decimal(r[0])
                for r in c.execute(f"SELECT {_HELD} FROM budget_reservations WHERE day=?", (day,))
            ),
            Decimal(0),
        )
        month_cost = sum(
            (
                Decimal(r[0])
                for r in c.execute(
                    f"SELECT {_HELD} FROM budget_reservations WHERE month=?", (month,)
                )
            ),
            Decimal(0),
        )
        counts = dict(
            c.execute(
                "SELECT kind, COUNT(*) FROM budget_reservations WHERE day=? AND status!='released' "
                "GROUP BY kind",
                (day,),
            ).fetchall()
        )
        requests = c.execute("SELECT COUNT(*) FROM budget_attempts WHERE day=?", (day,)).fetchone()[
            0
        ]
        overspent = (
            c.execute("SELECT COUNT(*) FROM budget_overspend WHERE month=?", (month,)).fetchone()[0]
            > 0
        )
        return Usage(day_cost, month_cost, counts, int(requests), overspent)

    def usage(self, now: datetime) -> Usage:
        return self._usage(*buckets(now))

    def get(self, operation_id: str) -> Reservation | None:
        row = self.db.connection.execute(
            "SELECT operation_id,kind,day,month,reserved_cost,status,actual_cost,"
            "(SELECT COUNT(*) FROM budget_attempts a WHERE a.operation_id=r.operation_id) "
            "FROM budget_reservations r WHERE operation_id=?",
            (operation_id,),
        ).fetchone()
        if not row:
            return None
        return Reservation(
            correlation_id=row[0],
            operation_id=row[0],
            kind=row[1],
            day=row[2],
            month=row[3],
            reserved_cost=Decimal(row[4]),
            status=row[5],
            actual_cost=None if row[6] is None else Decimal(row[6]),
            attempts=int(row[7]),
        )

    def reserve(
        self, operation_id: str, kind: BudgetKind, cost: Decimal, now: datetime, check: Check
    ) -> Reservation | str:
        """The reservation, or the refusal reason; repeating an operation returns its row."""
        day, month = buckets(now)
        with self.db.transaction():
            existing = self.get(operation_id)
            if existing is not None:
                if existing.kind != kind or existing.reserved_cost != cost:
                    raise IntegrityError(f"operation {operation_id} reused with other terms")
                return existing
            if reason := check(self._usage(day, month)):
                return reason
            self.db.connection.execute(
                "INSERT INTO budget_reservations VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    operation_id,
                    kind,
                    day,
                    month,
                    str(cost),
                    "reserved",
                    None,
                    now.isoformat(),
                    now.isoformat(),
                ),
            )
        reservation = self.get(operation_id)
        assert reservation is not None
        return reservation

    def dispatch(
        self, operation_id: str, attempt_id: str, now: datetime, check: Check
    ) -> str | None:
        """Record one provider attempt (each retry is its own); None when allowed."""
        day, _ = buckets(now)
        with self.db.transaction():
            reservation = self.get(operation_id)
            if reservation is None:
                raise KeyError(operation_id)
            if reservation.status in {"settled", "released"}:
                return f"reservation {reservation.status}"
            seen = self.db.connection.execute(
                "SELECT operation_id FROM budget_attempts WHERE attempt_id=?", (attempt_id,)
            ).fetchone()
            if seen:
                if seen[0] != operation_id:
                    raise IntegrityError(f"attempt {attempt_id} belongs to another operation")
                return None
            if reason := check(self._usage(day, reservation.month)):
                return reason
            self.db.connection.execute(
                "INSERT INTO budget_attempts VALUES (?,?,?,?)",
                (attempt_id, operation_id, day, now.isoformat()),
            )
            self._status(operation_id, "dispatched", now)
        return None

    def settle(self, operation_id: str, actual: Decimal, now: datetime) -> Reservation:
        """Record the actual cost once; an overspend is recorded and blocks the month."""
        with self.db.transaction():
            reservation = self.get(operation_id)
            if reservation is None:
                raise KeyError(operation_id)
            if reservation.status == "settled":
                if reservation.actual_cost != actual:
                    raise IntegrityError(f"operation {operation_id} already settled differently")
                return reservation
            if reservation.status == "released":
                raise IntegrityError(f"operation {operation_id} was released unused")
            self.db.connection.execute(
                "UPDATE budget_reservations SET status='settled', actual_cost=?, updated_at=? "
                "WHERE operation_id=?",
                (str(actual), now.isoformat(), operation_id),
            )
            if actual > reservation.reserved_cost:
                self.db.connection.execute(
                    "INSERT INTO budget_overspend VALUES (?,?,?,?,?,?)",
                    (
                        operation_id,
                        reservation.day,
                        reservation.month,
                        str(reservation.reserved_cost),
                        str(actual),
                        now.isoformat(),
                    ),
                )
        settled = self.get(operation_id)
        assert settled is not None
        return settled

    def release(self, operation_id: str, now: datetime) -> None:
        """Return an unused reservation; a dispatched one is held until settled."""
        with self.db.transaction():
            reservation = self.get(operation_id)
            if reservation is None:
                raise KeyError(operation_id)
            if reservation.status == "released":
                return
            if reservation.status != "reserved":
                raise HeldReservation(f"operation {operation_id} is {reservation.status}")
            self._status(operation_id, "released", now)

    def _status(self, operation_id: str, status: str, now: datetime) -> None:
        self.db.connection.execute(
            "UPDATE budget_reservations SET status=?, updated_at=? WHERE operation_id=?",
            (status, now.isoformat(), operation_id),
        )

    def overspends(self) -> list[tuple[str, Decimal, Decimal]]:
        return [
            (r[0], Decimal(r[1]), Decimal(r[2]))
            for r in self.db.connection.execute(
                "SELECT operation_id, reserved_cost, actual_cost FROM budget_overspend ORDER BY at"
            )
        ]
