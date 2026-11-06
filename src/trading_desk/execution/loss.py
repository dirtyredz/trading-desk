"""Daily net marked-to-market loss accounting: start-of-session equity bookkeeping and the halt."""

from datetime import UTC, date
from decimal import Decimal

from trading_desk.accounting.fills import total_cost
from trading_desk.config.settings import Settings
from trading_desk.contracts.execution import Account, Session
from trading_desk.storage.execution.execution_store import ExecutionStore


def _key(day: date) -> str:
    return "start_equity:" + day.isoformat()


def check_loss(
    store: ExecutionStore, settings: Settings, session: Session, account: Account
) -> str | None:
    """Record the session's start equity once; return a kill reason when the loss cap is hit."""
    key = _key(session.day)
    if not store.get(key):
        if account.last_equity <= 0:
            return "missing previous-session equity"
        store.set(key, str(account.last_equity))
    loss = (
        Decimal(store.get(key))
        - account.equity
        + total_cost(store, session.opens.astimezone(UTC).isoformat())
    )
    if loss >= settings.equity * settings.loss_cap:
        store.set("loss_halt_day", session.day.isoformat())
        return "daily net marked-to-market loss halt"
    return None


def start_equity(store: ExecutionStore, day: date, default: Decimal) -> Decimal:
    """Session start equity for sizing; the configured equity until the first tick records it."""
    return Decimal(store.get(_key(day), str(default)))
