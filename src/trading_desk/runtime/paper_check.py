"""Owner diagnostics that wait on the broker: paper-check protection and close flatness."""

import time
from collections.abc import Callable
from datetime import UTC, datetime

from trading_desk.broker.errors import is_rate_limited
from trading_desk.contracts.execution import TERMINAL
from trading_desk.execution.protection import protected
from trading_desk.execution.service import Executor
from trading_desk.runtime.supervisor import backoff_seconds

PROTECTION_TIMEOUT_SECONDS = 300
FLATTEN_TIMEOUT_SECONDS = 30


class ProtectionWatch:
    """`until` predicate for the supervisor: done once the diagnostic entry is settled.

    Outcomes: filled and protected (bracket legs, `held` stop included, or the partial-fill
    OCO), unfilled and terminal (flat), or already exited (flat). A kill is a failure.
    """

    def __init__(
        self, executor: Executor, intent_id: str, say: Callable[[str], None] = print
    ) -> None:
        self.executor, self.intent_id, self.say = executor, intent_id, say
        self.message = ""
        self._seen = ""

    def __call__(self) -> bool:
        store = self.executor.store
        if reason := store.get("kill"):
            raise RuntimeError(f"desk killed during the check: {reason}")
        entry = next(i for i in store.intents() if i.intent_id == self.intent_id)
        progress = f"entry {entry.state}, filled {entry.filled_qty}/{entry.qty}"
        if progress != self._seen:
            self._seen = progress
            self.say(progress)
        if entry.state in TERMINAL and entry.filled_qty == 0:
            self.message = (
                f"{entry.symbol} entry {entry.state} unfilled; account flat, no orders left"
            )
            return True
        positions, orders = self.executor.view
        position = next((p for p in positions if p.symbol == entry.symbol), None)
        if entry.filled_qty > 0 and entry.state in TERMINAL:
            if position is None:
                self.message = f"{entry.symbol} entry filled and already exited; account flat"
                return True
            if position.qty == entry.filled_qty and protected(position, orders, entry):
                order = self.executor.broker.lookup(entry.client_id)
                avg = order.filled_notional / order.filled_qty if order and order.filled_qty else 0
                self.message = (
                    f"{entry.symbol} protected: filled {entry.filled_qty} at avg {avg:.4f}, "
                    f"stop {entry.stop}, take-profit {entry.target}; "
                    "broker-side protection left in place"
                )
                return True
        return False


def await_flat(
    executor: Executor,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
    timeout: float = FLATTEN_TIMEOUT_SECONDS,
) -> bool:
    """Poll until no broker position remains; a market exit fills seconds after it is sent."""
    deadline = clock() + timeout
    streak = 0
    while True:
        try:
            executor.refresh(datetime.now(UTC))
            if not executor.view[0]:
                return True
            streak = 0
            pause = executor.poll_interval()
        except Exception as exc:
            if not is_rate_limited(exc):
                raise
            streak += 1
            pause = backoff_seconds(streak)
        if clock() + pause > deadline:
            return False
        sleep(pause)
