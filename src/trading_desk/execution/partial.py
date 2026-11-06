"""Partial entry fills: cancel the unfilled remainder, then re-protect only the filled shares.

Cancelling a bracket parent cancels its legs, so the filled shares lose protection the moment
the remainder is cancelled. Flattening (the old response) turned every partial fill into a
forced round trip; an OCO exit sized to the filled quantity keeps the position protected.
"""

from datetime import datetime
from typing import Protocol

from trading_desk.broker.base import Broker
from trading_desk.contracts.execution import TERMINAL, Intent, Order, Position
from trading_desk.execution.intents import protect_intent
from trading_desk.execution.protection import PROTECTION_GRACE, partial_entry, protected
from trading_desk.storage.execution.execution_store import ExecutionStore

LIVE_STATES = {"prepared", "submitting", "unknown"}


class ProtectionHost(Protocol):
    """The slice of the Executor that partial-fill protection needs (Executor satisfies it)."""

    store: ExecutionStore
    broker: Broker

    def refresh(self, now: datetime) -> tuple[list[Position], list[Order], list[str]]: ...
    def submit_intent(self, intent: Intent) -> Intent: ...


def attach_protection(
    executor: ProtectionHost, entry: Intent, position: Position, now: datetime
) -> bool:
    """True when the filled shares are protected or protection is in flight inside the grace.

    False means the caller must fall back to kill and flatten.
    """
    if not partial_entry(entry, position) or entry.protection_at is None:
        return False
    grace_left = now < entry.protection_at + PROTECTION_GRACE
    store, broker = executor.store, executor.broker
    protect_id = "protect-" + entry.intent_id
    existing = next((i for i in store.intents() if i.intent_id == protect_id), None)
    if existing is not None:
        # One attempt per entry. A live OCO that still fails the protection check, or a
        # rejected/ambiguous one, is not retried: flatten instead.
        return existing.state not in TERMINAL | LIVE_STATES and grace_left
    if entry.state not in TERMINAL:
        order = broker.lookup(entry.client_id)
        if order is not None and order.status not in TERMINAL:
            broker.cancel(order.order_id)
        executor.refresh(now)
        entry = next(i for i in store.intents() if i.intent_id == entry.intent_id)
        if entry.state not in TERMINAL:
            store.set("ready", "0")
            return grace_left  # cancellation not yet acknowledged; bounded wait
    positions, orders, _ = executor.refresh(now)
    entry = next(i for i in store.intents() if i.intent_id == entry.intent_id)
    held = next((p for p in positions if p.symbol == entry.symbol), None)
    if held is None:
        return False
    if not partial_entry(entry, held):
        return protected(held, orders, entry)  # the cancel raced a full fill: legs decide
    if held.qty != int(held.qty):
        return False  # fractional: owner recovery path
    intent = protect_intent(entry, int(held.qty), now)
    store.save(intent)
    store.activity("protect_partial", now, f"{entry.intent_id}: {intent.qty}/{entry.qty}")
    stored = executor.submit_intent(intent)
    executor.refresh(now)
    return stored.state not in {"rejected", "unknown"}
