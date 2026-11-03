"""Confirm broker protection; cancellation must settle before any competing exit."""

from datetime import datetime

from trading_desk.contracts.execution import TERMINAL, Intent, Order, Position


def protected(position: Position, orders: list[Order], intent: Intent) -> bool:
    legs = [
        o
        for o in orders
        if o.symbol == position.symbol
        and o.side == "sell"
        and o.status in {"new", "accepted", "partially_filled"}
        and o.qty - o.filled_qty == position.qty
    ]
    return any(
        o.order_type in {"stop", "stop_limit"} and o.stop_price == intent.stop for o in legs
    ) and any(o.order_type == "limit" and o.limit_price == intent.target for o in legs)


def requires_recovery(
    intent: Intent, position: Position, orders: list[Order], now: datetime
) -> bool:
    if position.qty < 0:
        return True
    if protected(position, orders, intent):
        return False
    return intent.state in TERMINAL or (
        intent.protection_at is not None and now >= intent.protection_at
    )
