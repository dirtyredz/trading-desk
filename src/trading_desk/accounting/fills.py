"""Cumulative broker fills become idempotent, append-only ledger deltas."""

from decimal import Decimal

from trading_desk.contracts.execution import Order
from trading_desk.storage.execution.execution_store import ExecutionStore
from trading_desk.storage.execution.fill_store import FillStore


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
        FillStore(store.db).append(
            order.order_id,
            order.filled_qty,
            order.filled_qty - old_qty,
            delta,
            delta * bps / 10000,
            order.updated_at,
        )
    if previous and order.filled_qty > old_qty and order.updated_at < previous.updated_at:
        # Cumulative fill evidence is monotone even when transport timestamps regress.
        order = order.model_copy(
            update={"updated_at": previous.updated_at, "status": previous.status}
        )
    if not previous or order.updated_at >= previous.updated_at:
        store.order(order)


def total_cost(store: ExecutionStore, since: str = "") -> Decimal:
    return FillStore(store.db).haircut_since(since)
