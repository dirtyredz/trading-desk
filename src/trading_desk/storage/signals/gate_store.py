"""Durable gate state: dedupe keys, jobs, leases, cooldowns and the transition log.

`offer` commits dedupe acceptance, job creation and cooldown together (or records the
suppression with its source and reason). Leases carry a generation: only the current lease
can complete its job. Methods nest inside a caller's transaction (SAVEPOINT), so the watcher
outbox acknowledgment can share the unit. Times are stored as fixed-width UTC strings so
ordering by text is chronological.
"""

from datetime import UTC, datetime, timedelta

from trading_desk.contracts.gates import Job, JobRequest, Transition
from trading_desk.storage.database import Database


class StaleLease(ValueError):
    """A lease that expired, was superseded, or never existed tried to finish its job."""


def utc(at: datetime) -> str:
    return at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%f+00:00")


def _time(value: object) -> datetime | None:
    return None if value is None else datetime.fromisoformat(str(value))


_JOB = (
    "job_id,kind,source_ref,priority,seq,due_at,deadline,status,lease_generation,"
    "lease_expires_at,updated_at"
)


def _job(row: tuple[object, ...]) -> Job:
    job_id, kind, source, priority, seq, due, deadline, status, generation, lease, updated = row
    return Job.model_validate(
        {
            "correlation_id": job_id,
            "job_id": job_id,
            "kind": kind,
            "source_ref": source,
            "priority": priority,
            "seq": seq,
            "due_at": _time(due),
            "deadline": _time(deadline),
            "status": status,
            "lease_generation": generation,
            "lease_expires_at": _time(lease),
            "updated_at": _time(updated),
        }
    )


class GateStore:
    def __init__(self, db: Database):
        self.db = db

    def _log(
        self, job_id: str | None, source_ref: str, at: datetime, transition: str, reason: str
    ) -> None:
        self.db.connection.execute(
            "INSERT INTO gate_transitions(job_id,source_ref,at,transition,reason) "
            "VALUES (?,?,?,?,?)",
            (job_id, source_ref, utc(at), transition, reason),
        )

    def offer(self, request: JobRequest, now: datetime) -> Job | str:
        """The new job, or why it was suppressed (the suppression is recorded too)."""
        c = self.db.connection
        with self.db.atomic():
            duplicate = c.execute(
                "SELECT job_id FROM gate_dedupe WHERE dedupe_key=?", (request.dedupe_key,)
            ).fetchone()
            reason = ""
            if duplicate:
                reason = f"duplicate of {duplicate[0]}"
            elif request.deadline <= now:
                reason = "deadline already passed"
            elif request.cooldown_key:
                cooling = c.execute(
                    "SELECT until, job_id FROM gate_cooldowns WHERE cooldown_key=? AND until>?",
                    (request.cooldown_key, utc(now)),
                ).fetchone()
                if cooling:
                    reason = f"cooldown until {cooling[0]} after {cooling[1]}"
            if reason:
                self._log(None, request.source_ref, now, "suppressed", reason)
                return reason
            c.execute(
                "INSERT INTO gate_dedupe VALUES (?,?,?)",
                (request.dedupe_key, request.job_id, utc(now)),
            )
            c.execute(
                "INSERT INTO gate_jobs(job_id,kind,source_ref,priority,due_at,deadline,status,"
                "updated_at) VALUES (?,?,?,?,?,?,'pending',?)",
                (
                    request.job_id,
                    request.kind,
                    request.source_ref,
                    request.priority,
                    utc(request.due_at),
                    utc(request.deadline),
                    utc(now),
                ),
            )
            if request.cooldown_key and request.cooldown_seconds:
                c.execute(
                    "INSERT INTO gate_cooldowns VALUES (?,?,?) ON CONFLICT(cooldown_key) "
                    "DO UPDATE SET until=excluded.until, job_id=excluded.job_id",
                    (
                        request.cooldown_key,
                        utc(now + timedelta(seconds=request.cooldown_seconds)),
                        request.job_id,
                    ),
                )
            self._log(request.job_id, request.source_ref, now, "created", request.kind)
        job = self.job(request.job_id)
        assert job is not None
        return job

    def job(self, job_id: str) -> Job | None:
        row = self.db.connection.execute(
            f"SELECT {_JOB} FROM gate_jobs WHERE job_id=?", (job_id,)
        ).fetchone()
        return _job(tuple(row)) if row else None

    def jobs(self, status: str | None = None) -> list[Job]:
        rows = self.db.connection.execute(
            f"SELECT {_JOB} FROM gate_jobs WHERE (? IS NULL OR status=?) ORDER BY seq",
            (status, status),
        )
        return [_job(tuple(r)) for r in rows]

    def expire(self, now: datetime) -> int:
        """Deadlines passed: a recorded disposition, never renewed work."""
        with self.db.atomic():
            rows = self.db.connection.execute(
                "SELECT job_id, source_ref FROM gate_jobs "
                "WHERE status IN ('pending','leased') AND deadline<=?",
                (utc(now),),
            ).fetchall()
            for job_id, source in rows:
                self._set(job_id, "expired", now)
                self._log(job_id, source, now, "expired", "deadline passed")
            return len(rows)

    def lease(self, now: datetime, seconds: int) -> Job | None:
        """The highest-priority due job; a lapsed lease is recoverable idempotent work."""
        c = self.db.connection
        with self.db.atomic():
            self.expire(now)
            row = c.execute(
                f"SELECT {_JOB} FROM gate_jobs WHERE (status='pending' AND due_at<=?) "
                "OR (status='leased' AND lease_expires_at<=?) "
                "ORDER BY priority, due_at, seq LIMIT 1",
                (utc(now), utc(now)),
            ).fetchone()
            if not row:
                return None
            job = _job(tuple(row))
            if job.status == "leased":
                self._log(job.job_id, job.source_ref, now, "lease_recovered", "lease lapsed")
            c.execute(
                "UPDATE gate_jobs SET status='leased', lease_generation=lease_generation+1, "
                "lease_expires_at=?, updated_at=? WHERE job_id=?",
                (utc(now + timedelta(seconds=seconds)), utc(now), job.job_id),
            )
            self._log(
                job.job_id, job.source_ref, now, "leased", f"generation {job.lease_generation + 1}"
            )
        leased = self.job(job.job_id)
        assert leased is not None
        return leased

    def finish(
        self,
        job_id: str,
        generation: int,
        now: datetime,
        status: str = "completed",
        reason: str = "",
    ) -> None:
        """Complete (or fail) with the current, unexpired lease only."""
        if status not in {"completed", "failed"}:
            raise ValueError(f"cannot finish a job as {status}")
        with self.db.atomic():
            job = self.job(job_id)
            if (
                job is None
                or job.status != "leased"
                or job.lease_generation != generation
                or job.lease_expires_at is None
                or job.lease_expires_at <= now
            ):
                raise StaleLease(f"lease {generation} of {job_id} is not current")
            self._set(job_id, status, now)
            self._log(job_id, job.source_ref, now, status, reason)

    def _set(self, job_id: str, status: str, now: datetime) -> None:
        self.db.connection.execute(
            "UPDATE gate_jobs SET status=?, updated_at=? WHERE job_id=?",
            (status, utc(now), job_id),
        )

    def transitions(self, source_ref: str | None = None) -> list[Transition]:
        rows = self.db.connection.execute(
            "SELECT job_id,source_ref,at,transition,reason FROM gate_transitions "
            "WHERE (? IS NULL OR source_ref=?) ORDER BY seq",
            (source_ref, source_ref),
        )
        return [
            Transition(
                correlation_id=r[1],
                job_id=r[0],
                source_ref=r[1],
                at=datetime.fromisoformat(r[2]),
                transition=r[3],
                reason=r[4],
            )
            for r in rows
        ]

    def oldest_pending(self) -> datetime | None:
        row = self.db.connection.execute(
            "SELECT MIN(due_at) FROM gate_jobs WHERE status IN ('pending','leased')"
        ).fetchone()
        return _time(row[0]) if row else None
