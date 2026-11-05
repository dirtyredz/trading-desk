"""Owner diagnostics that talk to the broker: the paper-check flow and the close (flatten) flow."""

import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal

from trading_desk.broker.base import DeskBroker
from trading_desk.broker.throttle import RateLimitStreak
from trading_desk.contracts.decisions import Proposal
from trading_desk.contracts.execution import TERMINAL
from trading_desk.execution.protection import protected
from trading_desk.execution.service import Executor
from trading_desk.runtime.supervisor import run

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
    streak = RateLimitStreak()
    while True:
        try:
            executor.refresh(datetime.now(UTC))
            if not executor.view[0]:
                return True
            streak.reset()
            pause = executor.poll_interval()
        except Exception as exc:
            pause_after_429 = streak.pause_after(exc)
            if pause_after_429 is None:
                raise
            pause = pause_after_429
        if clock() + pause > deadline:
            return False
        sleep(pause)


def close_all(executor: Executor, broker: DeskBroker) -> None:
    """Kill, reduce every position, then wait for the broker to confirm flat."""
    now = datetime.now(UTC)
    executor.kill("owner flatten", now)
    for position in broker.positions():
        executor.reduce(position.symbol, now)
    if not await_flat(executor):
        raise ValueError("flatten pending; run start to supervise until confirmed flat")


def paper_check(
    executor: Executor,
    broker: DeskBroker,
    state: Path,
    symbol: str,
    submit: bool = False,
    news_id: str | None = None,
    category: Literal["earnings", "guidance", "analyst"] | None = None,
    confirm_numeric: bool = False,
    say: Callable[[str], None] = lambda m: print(m, flush=True),
) -> None:
    """Read-only connectivity probes; with `submit`, one attested diagnostic entry watched
    until its broker-side protection is confirmed (or it ends unfilled and flat)."""
    now = datetime.now(UTC)
    _, _, problems = executor.refresh(now)
    if problems:
        raise ValueError("paper check requires recovery: " + "; ".join(problems))
    broker.probe_clock()
    if not broker.sessions(now.date(), now.date() + timedelta(days=7)):
        raise ValueError("exchange calendar unavailable")
    broker.quote(symbol)
    broker.probe_news(symbol)
    if submit:
        if not news_id or not category or not confirm_numeric:
            raise ValueError("submission requires news ID, category and numeric attestation")
        event = executor.events.admit(broker.news_event(symbol, news_id, category))
        now = datetime.now(UTC)
        entry = executor.enter(
            Proposal(
                correlation_id=event.event_id,
                proposal_id="diagnostic-" + event.event_id + "-" + symbol,
                event_id=event.event_id,
                symbol=symbol,
                expires_at=now + timedelta(minutes=1),
            ),
            now,
        )
        broker.updates.start()
        say(f"Submitted {symbol} entry; waiting for protection")
        watch = ProtectionWatch(executor, entry.intent_id, say)
        run(
            executor,
            state,
            updates=broker.updates.drain,
            until=watch,
            deadline=datetime.now(UTC) + timedelta(seconds=PROTECTION_TIMEOUT_SECONDS),
        )
        say(watch.message)
    say("Paper identity, clock/calendar, IEX quote and news REST reads OK")
