"""Held-position and order-status changes as informational triggers. Pure.

Consumes what the executor already reconciled (no extra broker reads). These triggers make
held-position work for the gates; they carry no trading authority of their own, and the
executor's protection and reconciliation never wait on them.
"""

from datetime import datetime, timedelta
from typing import Any

from trading_desk.contracts.execution import Order, Position
from trading_desk.contracts.watchers import Trigger

WATCHER = "positions"
TRIGGER_MINUTES = 30


def step(
    state: dict[str, Any],
    positions: list[Position],
    orders: list[Order],
    at: datetime,
    run_id: str,
) -> tuple[dict[str, Any], list[Trigger]]:
    held: dict[str, str] = dict(state.get("held", {}))
    seen: dict[str, str] = dict(state.get("orders", {}))
    statuses: dict[str, str] = {}  # only orders the latest reconciliation still reports
    now_held = {p.symbol: str(p.qty) for p in positions if p.qty != 0}
    triggers: list[Trigger] = []

    def trigger(kind: str, symbol: str, identity: str, detail: str) -> None:
        triggers.append(
            Trigger(
                correlation_id=f"{WATCHER}:{symbol}",
                run_id=run_id,
                trigger_id=f"{WATCHER}:{kind}:{identity}",
                watcher=WATCHER,
                kind="position" if kind == "position" else "order",
                symbol=symbol,
                at=at,
                deadline=at + timedelta(minutes=TRIGGER_MINUTES),
                detail=detail,
            )
        )

    for symbol in sorted(held.keys() | now_held.keys()):
        before, after = held.get(symbol, "0"), now_held.get(symbol, "0")
        if before != after:
            trigger(
                "position",
                symbol,
                f"{symbol}:{before}->{after}:{at.isoformat()}",
                f"{symbol} position {before} -> {after}",
            )
    for order in sorted(orders, key=lambda o: o.order_id):
        status = f"{order.status}:{order.filled_qty}"
        statuses[order.order_id] = status
        if seen.get(order.order_id) != status:
            trigger(
                "order",
                order.symbol,
                f"{order.order_id}:{status}",
                f"{order.symbol} {order.side} order {order.status}, filled {order.filled_qty}",
            )
    return {"held": now_held, "orders": statuses}, triggers
