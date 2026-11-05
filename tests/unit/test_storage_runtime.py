from datetime import timedelta
from pathlib import Path
from threading import Thread

import pytest

from tests.unit.fakes import NOW, D, Rig
from trading_desk.accounting.fills import record_fill, total_cost
from trading_desk.config.secrets import credentials
from trading_desk.contracts.execution import Order
from trading_desk.execution.session_exit import exit_deadline
from trading_desk.runtime.health import status
from trading_desk.runtime.writer_lock import writer_lock


def test_wal_event_queue_and_transaction_rollback(rig: Rig) -> None:
    assert rig.db.connection.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    event = rig.events.get("e")
    assert event
    rig.events.put(event)
    assert len(rig.events.pending()) == 1
    with pytest.raises(ValueError, match="collision"):
        rig.events.put(event.model_copy(update={"raw": "different"}))
    with pytest.raises(RuntimeError):
        with rig.db.transaction():
            rig.events.acknowledge("e")
            rig.store.set("rollback", "yes")
            raise RuntimeError("injected crash")
    rig.restart()
    assert rig.events.pending() == [event]
    assert rig.store.get("rollback") == ""
    rig.events.acknowledge("e")
    assert not rig.events.pending()


def test_admit_reuses_stored_event_on_refetch_but_rejects_content_change(rig: Rig) -> None:
    stored = rig.events.get("e")
    assert stored
    refetched = stored.model_copy(update={"received_at": stored.received_at + timedelta(minutes=4)})
    assert rig.events.admit(refetched) == stored  # original receipt time preserved
    assert rig.events.get("e") == stored
    for change in ({"raw": "edited"}, {"symbols": ("ZZZ",)}, {"category": "other"}):
        with pytest.raises(ValueError, match="collision"):
            rig.events.admit(refetched.model_copy(update=change))
    fresh = stored.model_copy(update={"event_id": "new"})
    assert rig.events.admit(fresh) == fresh


def test_partial_fill_costs_and_out_of_order_updates(rig: Rig) -> None:
    order = Order(
        correlation_id="o",
        order_id="o",
        client_id="o",
        symbol="AAA",
        side="buy",
        qty=D(10),
        filled_qty=D(2),
        filled_notional=D(200),
        status="partially_filled",
        updated_at=NOW,
    )
    with rig.db.transaction():
        record_fill(rig.store, order, D(5))
        record_fill(rig.store, order, D(5))
        record_fill(
            rig.store,
            order.model_copy(
                update={
                    "filled_qty": D(10),
                    "filled_notional": D(1005),
                    "status": "filled",
                    "updated_at": NOW + timedelta(seconds=1),
                }
            ),
            D(5),
        )
        record_fill(rig.store, order, D(5))
    assert total_cost(rig.store) == D(".5025")
    assert rig.store.orders()[0].filled_qty == 10
    with pytest.raises(ValueError, match="correction"):
        record_fill(
            rig.store, rig.store.orders()[0].model_copy(update={"filled_notional": D(999)}), D(5)
        )


def test_half_day_deadline_and_three_session_limit(rig: Rig) -> None:
    half = rig.broker.calendar[0].model_copy(update={"closes": NOW.replace(hour=18)})
    assert exit_deadline([half], False) == NOW.replace(hour=17, minute=45)
    assert exit_deadline(rig.broker.calendar, True) == rig.broker.calendar[2].closes - timedelta(
        minutes=15
    )
    with pytest.raises(ValueError, match="insufficient"):
        exit_deadline([half], True)


def test_readonly_health(tmp_path: Path, rig: Rig) -> None:
    assert status(tmp_path / "absent") == {"state": "not initialized"}
    rig.store.set("heartbeat", "2000-01-01T00:00:00+00:00")
    assert status(rig.root / "test.sqlite3")["healthy"] == "false"


def test_mutex_release(tmp_path: Path) -> None:
    # Acquisition and release exercised against the real Windows named mutex.
    with writer_lock("unit-test-paper-account", tmp_path):
        pass
    with writer_lock("unit-test-paper-account", tmp_path):
        pass


def test_mutex_excludes_another_writer(tmp_path: Path) -> None:
    errors: list[str] = []

    def second_writer() -> None:
        try:
            with writer_lock("unit-test-exclusive-account", tmp_path / "second"):
                errors.append("acquired incorrectly")
        except RuntimeError as exc:
            errors.append(str(exc))

    with writer_lock("unit-test-exclusive-account", tmp_path / "first"):
        thread = Thread(target=second_writer)
        thread.start()
        thread.join(5)
        assert not thread.is_alive()
    assert errors == ["another trading writer owns this paper account"]


def test_increased_fill_with_older_timestamp_is_still_idempotent(rig: Rig) -> None:
    order = Order(
        correlation_id="o",
        order_id="o",
        client_id="o",
        symbol="AAA",
        side="buy",
        qty=D(10),
        filled_qty=D(2),
        filled_notional=D(200),
        status="partially_filled",
        updated_at=NOW,
    )
    later_fill = order.model_copy(
        update={
            "filled_qty": D(3),
            "filled_notional": D(300),
            "updated_at": NOW - timedelta(seconds=1),
        }
    )
    with rig.db.transaction():
        record_fill(rig.store, order, D(5))
        record_fill(rig.store, later_fill, D(5))
        record_fill(rig.store, later_fill, D(5))
    assert total_cost(rig.store) == D(".15")


@pytest.mark.parametrize("key,secret", [("", ""), ("abc", ""), ("op://v/i/k", "op://v/i/s")])
def test_missing_or_unresolved_credentials(
    monkeypatch: pytest.MonkeyPatch, key: str, secret: str
) -> None:
    monkeypatch.setenv("ALPACA_API_KEY", key)
    monkeypatch.setenv("ALPACA_SECRET_KEY", secret)
    with pytest.raises(ValueError, match="prerequisite missing"):
        credentials()
