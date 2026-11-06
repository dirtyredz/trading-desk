"""REST is authoritative; uncertainty never releases reservations."""

from datetime import datetime, timedelta
from decimal import Decimal

from trading_desk.accounting.fills import record_fill
from trading_desk.broker.base import Broker
from trading_desk.config.settings import Settings
from trading_desk.contracts.events import session_day
from trading_desk.contracts.execution import TERMINAL, Account, Intent, Order, Position
from trading_desk.execution.protection import requires_recovery, self_healing
from trading_desk.storage.execution.execution_store import ExecutionStore


def settled(intent: Intent) -> bool:
    """Terminal intent whose fills were recorded when it went terminal; nothing left to poll."""
    return intent.state in TERMINAL and (
        intent.kind != "entry" or intent.closed_at is not None or intent.filled_qty == 0
    )


def flatten_orders(orders: list[Order]) -> list[Order]:
    result: dict[str, Order] = {}
    for order in orders:
        result[order.order_id] = order
        result.update({leg.order_id: leg for leg in flatten_orders(list(order.legs))})
    return list(result.values())


def reconcile(
    store: ExecutionStore,
    broker: Broker,
    settings: Settings,
    now: datetime,
    account: Account | None = None,
    reducing: frozenset[str] = frozenset(),
) -> tuple[list[Position], list[Order], list[str]]:
    store.set("ready", "0")
    settings.verify_account((account or broker.account()).account_id)
    orders = broker.orders()
    intents = store.intents()
    by_client = {o.client_id: o for o in orders}
    problems: list[str] = []
    for intent in intents:
        if settled(intent):
            continue  # terminal and fully accounted: no per-poll request
        # Fetch known parents even after they have disappeared from the open-order list.
        order = broker.lookup(intent.client_id)
        if order is not None:
            by_client[intent.client_id] = order
        elif intent.state not in TERMINAL:
            problems.append("unresolved submission: " + intent.client_id)
    positions = broker.positions()
    all_orders = flatten_orders(list(by_client.values()))
    with store.db.transaction():
        for order in all_orders:
            record_fill(store, order, settings.haircut_bps)
        for intent in intents:
            order = by_client.get(intent.client_id)
            if order is None:
                continue
            if (
                order.symbol != intent.symbol
                or order.side != intent.side
                or order.qty != intent.qty
            ):
                problems.append("order identity mismatch: " + intent.client_id)
                continue
            if order.filled_qty < intent.filled_qty:
                problems.append("regressed broker fill: " + intent.client_id)
                continue
            if intent.state in TERMINAL and order.status not in TERMINAL:
                problems.append("regressed terminal order: " + intent.client_id)
                continue
            if order.status == "rejected" and intent.state != "rejected" and intent.kind == "entry":
                store.activity("rejection", now, intent.intent_id)
            updates: dict[str, object] = {"state": order.status, "filled_qty": order.filled_qty}
            if order.filled_qty > 0 and intent.opened_at is None:
                updates["opened_at"] = min(now, order.updated_at)
                # Conservative on restart: protection may already be overdue.
                updates["protection_at"] = min(now, order.updated_at) + timedelta(seconds=5)
            if intent.kind == "entry" and order.status in TERMINAL:
                held = next((p.qty for p in positions if p.symbol == intent.symbol), Decimal(0))
                if held == 0 and intent.closed_at is None and order.filled_qty > 0:
                    updates["closed_at"] = now
            store.save(intent.model_copy(update=updates))
        known = {i.symbol for i in intents if i.kind == "entry" and i.closed_at is None}
        for position in positions:
            if position.qty < 0 or position.symbol not in known:
                problems.append("unexpected position: " + position.symbol)
        known_ids = {i.client_id for i in intents}
        leg_ids = {leg.order_id for o in by_client.values() for leg in flatten_orders(list(o.legs))}
        for order in all_orders:
            if order.client_id not in known_ids and order.order_id not in leg_ids:
                problems.append("unknown broker order: " + order.order_id)
        expected: dict[str, Decimal] = {}
        for order in store.orders():
            expected[order.symbol] = expected.get(order.symbol, Decimal(0)) + (
                order.filled_qty if order.side == "buy" else -order.filled_qty
            )
        actual = {p.symbol: p.qty for p in positions}
        for symbol in expected.keys() | actual.keys():
            if expected.get(symbol, Decimal(0)) != actual.get(symbol, Decimal(0)):
                problems.append("position/fill discrepancy: " + symbol)
        exits = [i for i in store.intents() if i.kind == "exit"]
        for intent in store.intents():
            holding = next((p for p in positions if p.symbol == intent.symbol), None)
            if (
                intent.kind == "entry"
                and intent.closed_at is None
                and holding
                and holding.symbol not in reducing
                and requires_recovery(intent, holding, all_orders, now, exits)
                and not self_healing(intent, holding, now)
            ):
                problems.append("protection recovery: " + intent.symbol)
        day = session_day(now)
        parents = [i for i in store.intents() if i.kind == "entry" and i.session == day]
        if len(parents) > settings.max_entries:
            problems.append("abnormal distinct entry parents")
        if store.count("rejection", now - timedelta(minutes=10)) >= 3:
            problems.append("three entry rejections in ten minutes")
        if problems:
            store.set("kill", "; ".join(problems))
        store.set("ready", "1" if not problems else "0")
        store.set("reconciled_at", now.isoformat())
    return positions, all_orders, problems


def active_entry(intent: Intent) -> bool:
    return intent.kind == "entry" and intent.closed_at is None
