"""Dependency assembly and lifecycle only."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from trading_desk.broker.alpaca import Alpaca
from trading_desk.broker.base import Broker, DeskBroker
from trading_desk.broker.throttle import RequestBudget
from trading_desk.config.secrets import Credentials, credentials
from trading_desk.config.settings import Settings, load_settings
from trading_desk.execution.service import Executor
from trading_desk.runtime.writer_lock import writer_lock
from trading_desk.storage.database import Database
from trading_desk.storage.execution.event_store import EventStore
from trading_desk.storage.execution.execution_store import ExecutionStore
from trading_desk.storage.signals.opportunity_store import OpportunityStore


@dataclass(frozen=True)
class Desk:
    """One opened, account-bound desk: the writer lock is held for its lifetime."""

    root: Path
    settings: Settings
    secrets: Credentials
    broker: Alpaca
    db: Database
    store: ExecutionStore

    def executor(self, broker: Broker | None = None) -> Executor:
        """The sole order authority; `broker` may wrap the adapter (e.g. to record calls)."""
        return Executor(
            self.settings,
            self.store,
            EventStore(self.db),
            broker or self.broker,
            opportunities=OpportunityStore(self.db),
        )


@contextmanager
def open_desk(root: Path) -> Iterator[Desk]:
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
            yield Desk(root, settings, secrets, broker, db, store)
        finally:
            db.close()
            broker.close()


@contextmanager
def assemble(root: Path) -> Iterator[tuple[Executor, DeskBroker]]:
    with open_desk(root) as desk:
        yield desk.executor(), desk.broker
