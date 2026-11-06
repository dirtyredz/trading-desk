"""Dependency assembly and lifecycle only."""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from trading_desk.broker.alpaca import Alpaca
from trading_desk.broker.base import DeskBroker
from trading_desk.broker.throttle import RequestBudget
from trading_desk.config.secrets import credentials
from trading_desk.config.settings import load_settings
from trading_desk.execution.service import Executor
from trading_desk.runtime.writer_lock import writer_lock
from trading_desk.storage.database import Database
from trading_desk.storage.execution.event_store import EventStore
from trading_desk.storage.execution.execution_store import ExecutionStore


@contextmanager
def assemble(root: Path) -> Iterator[tuple[Executor, DeskBroker]]:
    secrets = credentials()
    settings = load_settings(root)
    with writer_lock(settings.expected_account_id, root / "state"):
        # One REST budget per process: trading, news and market-data clients share it.
        broker = Alpaca(settings, secrets, RequestBudget())
        db = Database(root / "state/desk.sqlite3")
        try:
            store = ExecutionStore(db)
            if (root / "state/kill.request").exists():
                store.set("kill", "owner kill")
                (root / "state/kill.request").unlink()
            bound = store.get("account_id")
            if bound and bound != settings.expected_account_id:
                raise ValueError("state directory belongs to another paper account")
            broker.account()
            store.set("account_id", settings.expected_account_id)
            yield Executor(settings, store, EventStore(db), broker), broker
        finally:
            db.close()
            broker.close()
