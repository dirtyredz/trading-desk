"""Cumulative broker fills become idempotent, append-only ledger deltas."""

from decimal import Decimal

from trading_desk.contracts.execution import Order
from trading_desk.storage.execution_store import ExecutionStore


def record_fill(store: ExecutionStore, order: Order, bps: Decimal) -> None:
    previous = next((o for o in store.orders() if o.order_id == order.order_id), None)
    if previous and order.filled_qty < previous.filled_qty:
        return  # late snapshot; never reverse a fill
    old_qty = previous.filled_qty if previous else Decimal(0)
    old_notional = previous.filled_notional if previous else Decimal(0)
    if order.filled_qty == old_qty and order.filled_notional != old_notional:
        raise ValueError("broker fill correction requires reconciliation")
    if order.filled_qty > old_qty:
        delta = order.filled_notional - old_notional
        if delta <= 0:
            raise ValueError("invalid cumulative fill notional")
        store.db.connection.execute(
            "INSERT INTO fills VALUES (?,?,?,?,?,?)",
            (
                order.order_id,
                str(order.filled_qty),
                str(order.filled_qty - old_qty),
                str(delta),
                str(delta * bps / 10000),
                order.updated_at.isoformat(),
            ),
        )
    if previous and order.filled_qty > old_qty and order.updated_at < previous.updated_at:
        # Cumulative fill evidence is monotone even when transport timestamps regress.
        order = order.model_copy(
            update={"updated_at": previous.updated_at, "status": previous.status}
        )
    if not previous or order.updated_at >= previous.updated_at:
        store.order(order)


def total_cost(store: ExecutionStore, since: str = "") -> Decimal:
    return sum(
        (
            Decimal(r[0])
            for r in store.db.connection.execute("SELECT haircut FROM fills WHERE at>=?", (since,))
        ),
        Decimal(0),
    )
