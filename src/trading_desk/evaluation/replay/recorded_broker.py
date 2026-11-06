"""Broker played back from `broker.jsonl`: no network, no live fallback.

A call is matched by operation, canonical arguments and occurrence (the n-th identical call
gets the n-th recorded response). An unmatched call raises `ReplayMismatch`; a recorded
failure is raised again as `RecordedFailure` with its HTTP status, so 429 handling replays.
"""

import json
from collections import defaultdict, deque
from collections.abc import Callable
from datetime import date
from typing import Any

from pydantic import TypeAdapter

from trading_desk.contracts.content import canonical_json
from trading_desk.contracts.decisions import Quote
from trading_desk.contracts.execution import Account, Intent, Order, Position, Session
from trading_desk.contracts.recording import BrokerCall
from trading_desk.evaluation.replay.recording_broker import encode


class ReplayMismatch(RuntimeError):
    """The replayed code asked the broker something the recording never answered."""


class RecordedFailure(RuntimeError):
    def __init__(self, detail: str, status_code: int | None):
        super().__init__(detail)
        self.status_code = status_code


_ORDERS = TypeAdapter(list[Order])


class RecordedBroker:
    def __init__(self, calls: list[BrokerCall]):
        self.queues: dict[tuple[str, str], deque[BrokerCall]] = defaultdict(deque)
        for call in calls:
            if call.outcome != "marker":
                self.queues[(call.operation, call.arguments)].append(call)
        self.served = 0

    def _play(self, operation: str, arguments: dict[str, Any]) -> Any:
        key = (operation, canonical_json(arguments))
        queue = self.queues.get(key)
        if not queue:
            raise ReplayMismatch(f"no recorded response for {operation} {key[1]}")
        call = queue.popleft()
        self.served += 1
        result = json.loads(call.result)
        if call.outcome == "error":
            raise RecordedFailure(str(result["detail"]), result["status"])
        return result

    def remaining(self) -> list[str]:
        """Recorded calls the replay never made (a divergence, reported in the output)."""
        return sorted(f"{op} {args} x{len(q)}" for (op, args), q in self.queues.items() if q)

    def account(self) -> Account:
        return Account.model_validate(self._play("account", {}))

    def positions(self) -> list[Position]:
        return [Position.model_validate(p) for p in self._play("positions", {})]

    def orders(self) -> list[Order]:
        return _ORDERS.validate_python(self._play("orders", {}))

    def lookup(self, client_id: str) -> Order | None:
        result = self._play("lookup", {"client_id": client_id})
        return None if result is None else Order.model_validate(result)

    def submit(self, intent: Intent) -> Order:
        return Order.model_validate(self._play("submit", {"intent": encode(intent)}))

    def cancel(self, order_id: str) -> None:
        self._play("cancel", {"order_id": order_id})

    def sessions(self, start: date, end: date) -> list[Session]:
        rows = self._play("sessions", {"start": start.isoformat(), "end": end.isoformat()})
        return [Session.model_validate(s) for s in rows]

    def quote(self, symbol: str) -> Quote:
        return Quote.model_validate(self._play("quote", {"symbol": symbol}))

    def updates(self) -> Callable[[], list[Order]]:
        return lambda: _ORDERS.validate_python(self._play("updates", {}))
