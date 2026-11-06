"""Confirm broker protection; cancellation must settle before any competing exit."""

from datetime import datetime, timedelta

from trading_desk.contracts.execution import TERMINAL, Intent, Order, Position

# Alpaca bracket stop legs rest as "held" until the take-profit sibling can no longer fill;
# a held leg is live protection, not missing protection.
LIVE_LEG_STATUSES = {"new", "accepted", "partially_filled", "held", "pending_new"}


# How long a partial fill may sit unprotected while the desk cancels the remainder and attaches
# an OCO exit before reconciliation treats it as missing protection.
PROTECTION_GRACE = timedelta(seconds=30)

# How long a working exit order may stand in for missing protection. Matches the ten-minute
# flat-confirmation window `Executor.tick` already uses for `close_breach`; past it, a position
# still held under a working exit is treated as unprotected again.
EXIT_GRACE = timedelta(minutes=10)


def partial_entry(intent: Intent, position: Position) -> bool:
    """Entry filled only part of its quantity; the position is exactly the filled shares."""
    return (
        intent.kind == "entry"
        and 0 < intent.filled_qty < intent.qty
        and (position.qty == intent.filled_qty)
    )


def self_healing(intent: Intent, position: Position, now: datetime) -> bool:
    """A partial fill inside its grace window: tick() attaches protection instead of a kill."""
    return (
        partial_entry(intent, position)
        and intent.protection_at is not None
        and now < intent.protection_at + PROTECTION_GRACE
    )


def protected(position: Position, orders: list[Order], intent: Intent) -> bool:
    legs = [
        o
        for o in orders
        if o.symbol == position.symbol
        and o.side == "sell"
        and o.status in LIVE_LEG_STATUSES
        and o.qty - o.filled_qty == position.qty
    ]
    return any(
        o.order_type in {"stop", "stop_limit"} and o.stop_price == intent.stop for o in legs
    ) and any(o.order_type == "limit" and o.limit_price == intent.target for o in legs)


def exit_in_flight(
    position: Position, orders: list[Order], exits: list[Intent], now: datetime
) -> bool:
    """A working market exit on the closing side covers all of the held shares.

    Checked against the broker order, so a rejected, cancelled or expired exit, a partial
    fill that leaves the open remainder short of the position, or a wrong-side order never
    qualifies. The exemption lapses `EXIT_GRACE` after the exit was created.
    """
    if position.qty <= 0:
        return False
    for exit_intent in exits:
        if exit_intent.kind != "exit" or exit_intent.symbol != position.symbol:
            continue
        if exit_intent.side != "sell" or now >= exit_intent.created_at + EXIT_GRACE:
            continue
        for order in orders:
            if (
                order.client_id == exit_intent.client_id
                and order.symbol == position.symbol
                and order.side == "sell"
                and order.status not in TERMINAL
                and order.qty - order.filled_qty >= position.qty
            ):
                return True
    return False


def requires_recovery(
    intent: Intent,
    position: Position,
    orders: list[Order],
    now: datetime,
    exits: list[Intent] | None = None,
) -> bool:
    if position.qty < 0:
        return True
    if protected(position, orders, intent):
        return False
    if exit_in_flight(position, orders, exits or [], now):
        return False
    return intent.state in TERMINAL or (
        intent.protection_at is not None and now >= intent.protection_at
    )
