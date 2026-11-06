"""Durable gates: restart-safe dedupe and cooldowns, stable priority, leases and deadlines."""

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from tests.unit.fakes import NOW
from trading_desk.config.gates import GatePolicy, load_gates
from trading_desk.contracts.gates import Job, JobKind
from trading_desk.signals.gates.deduplication import request
from trading_desk.signals.gates.priority import order_key
from trading_desk.storage.database import Database
from trading_desk.storage.signals.gate_store import GateStore, StaleLease

POLICY = GatePolicy()
ROOT = Path(__file__).resolve().parents[2]


def offer(
    store: GateStore,
    key: str,
    kind: JobKind = "primary_news",
    symbol: str | None = "AAA",
    due: datetime = NOW,
    deadline: datetime = NOW + timedelta(minutes=15),
    now: datetime = NOW,
) -> Job | str:
    return store.offer(request(POLICY, kind, f"src-{key}", key, symbol, due, deadline), now)


def open_store(root: Path) -> tuple[Database, GateStore]:
    db = Database(root / "g.sqlite3")
    return db, GateStore(db)


def test_shipped_policy_matches_the_approved_defaults() -> None:
    policy = load_gates(ROOT)
    assert policy == GatePolicy()
    assert policy.budget.daily_counts == {
        "triage": 1000,
        "research": 40,
        "schedule": 8,
        "audit": 50,
    }


def test_dedupe_and_cooldown_survive_restart(tmp_path: Path) -> None:
    db, store = open_store(tmp_path)
    assert isinstance(offer(store, "story:1"), Job)
    db.close()
    db, store = open_store(tmp_path)
    assert offer(store, "story:1") == "duplicate of job:story:1"
    later = NOW + timedelta(minutes=59)
    cooling = offer(store, "story:2", now=later, deadline=later + timedelta(minutes=5))
    assert isinstance(cooling, str) and cooling.startswith("cooldown until")
    after = NOW + timedelta(minutes=60)
    assert isinstance(
        offer(store, "story:3", now=after, deadline=after + timedelta(minutes=5)), Job
    )
    suppressed = [t for t in store.transitions() if t.transition == "suppressed"]
    assert [(t.source_ref, t.job_id) for t in suppressed] == [
        ("src-story:1", None),
        ("src-story:2", None),
    ]
    db.close()


def test_expired_deadline_is_never_created(tmp_path: Path) -> None:
    db, store = open_store(tmp_path)
    assert offer(store, "late", deadline=NOW) == "deadline already passed"
    db.close()


def test_priority_then_due_time_then_sequence(tmp_path: Path) -> None:
    db, store = open_store(tmp_path)
    offer(store, "audit", "audit", None)
    offer(store, "news-later", symbol="BBB", due=NOW - timedelta(seconds=1))
    offer(store, "news-early", symbol="CCC", due=NOW - timedelta(seconds=2))
    offer(store, "schedule", "schedule", None)
    offer(store, "held", "held_position", "DDD")
    order = []
    while (job := store.lease(NOW, POLICY.lease_seconds)) is not None:
        order.append(job.job_id)
        store.finish(job.job_id, job.lease_generation, NOW)
    assert order == ["job:held", "job:news-early", "job:news-later", "job:schedule", "job:audit"]
    jobs = store.jobs()
    assert [j.job_id for j in sorted(jobs, key=order_key)] == order
    db.close()


def test_stale_lease_cannot_complete(tmp_path: Path) -> None:
    db, store = open_store(tmp_path)
    offer(store, "story:1", deadline=NOW + timedelta(hours=1))
    first = store.lease(NOW, 60)
    assert first is not None and first.lease_generation == 1
    lapsed = NOW + timedelta(seconds=61)
    with pytest.raises(StaleLease):
        store.finish(first.job_id, 1, lapsed)
    second = store.lease(lapsed, 60)
    assert second is not None and second.lease_generation == 2
    with pytest.raises(StaleLease):
        store.finish(first.job_id, 1, lapsed)
    store.finish(second.job_id, 2, lapsed)
    assert store.job(first.job_id).status == "completed"  # type: ignore[union-attr]
    assert "lease_recovered" in [t.transition for t in store.transitions()]
    db.close()


def test_deadline_expiry_is_recorded_not_renewed(tmp_path: Path) -> None:
    db, store = open_store(tmp_path)
    offer(store, "story:1")
    past = NOW + timedelta(minutes=15)
    assert store.lease(past, 60) is None
    assert store.job("job:story:1").status == "expired"  # type: ignore[union-attr]
    db.close()
    db, store = open_store(tmp_path)  # restart cannot renew it
    assert offer(store, "story:1", now=past, deadline=past + timedelta(minutes=15)).startswith(  # type: ignore[union-attr]
        "duplicate"
    )
    assert store.lease(past, 60) is None
    db.close()


def test_suppression_shares_the_caller_transaction(tmp_path: Path) -> None:
    db, store = open_store(tmp_path)
    with pytest.raises(RuntimeError), db.transaction():
        offer(store, "story:1")
        raise RuntimeError("crash before the unit commits")
    assert store.jobs() == [] and store.transitions() == []
    db.close()
