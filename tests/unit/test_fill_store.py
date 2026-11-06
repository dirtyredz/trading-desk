from datetime import timedelta

import pytest

from tests.unit.fakes import NOW, D, Rig
from trading_desk.accounting.fills import record_fill, total_cost
from trading_desk.contracts.execution import Order
from trading_desk.storage.execution.fill_store import FillStore


def _order(filled: int, notional: int) -> Order:
    return Order(
        correlation_id="o",
        order_id="o",
        client_id="o",
        symbol="AAA",
        side="buy",
        qty=D(10),
        filled_qty=D(filled),
        filled_notional=D(notional),
        status="partially_filled",
        updated_at=NOW,
    )


def test_fill_and_order_state_roll_back_together(rig: Rig) -> None:
    with rig.db.transaction():
        record_fill(rig.store, _order(2, 200), D(5))
    with pytest.raises(RuntimeError):
        with rig.db.transaction():
            record_fill(
                rig.store,
                _order(5, 500).model_copy(update={"updated_at": NOW + timedelta(seconds=1)}),
                D(5),
            )
            raise RuntimeError("crash after the fill, before commit")
    rig.restart()
    assert [o.filled_qty for o in rig.store.orders()] == [D(2)]
    assert total_cost(rig.store) == D(".1")
    rows = rig.db.connection.execute("SELECT cumulative_qty FROM fills").fetchall()
    assert rows == [("2",)]


def test_fill_store_never_commits_on_its_own(rig: Rig) -> None:
    fills = FillStore(rig.db)
    rig.db.connection.execute("BEGIN IMMEDIATE")
    fills.append("x", D(1), D(1), D(100), D(".05"), NOW)
    assert rig.db.connection.in_transaction
    rig.db.connection.execute("ROLLBACK")
    assert fills.haircut_since() == 0


def test_haircut_since_filters_by_fill_time(rig: Rig) -> None:
    fills = FillStore(rig.db)
    with rig.db.transaction():
        fills.append("a", D(1), D(1), D(100), D(".05"), NOW - timedelta(days=1))
        fills.append("b", D(1), D(1), D(100), D(".07"), NOW)
    assert fills.haircut_since() == D(".12")
    assert fills.haircut_since(NOW.isoformat()) == D(".07")
    assert total_cost(rig.store, NOW.isoformat()) == D(".07")
