"""Local WAL lifecycle. Caller holds the process writer lock for this lifetime."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from itertools import count
from pathlib import Path

from trading_desk.storage.migrate import migrate

_savepoints = count()


def table_columns(connection: sqlite3.Connection, table: str) -> list[str]:
    """A table's column names in declaration order (export and restore use this order)."""
    return [str(r[1]) for r in connection.execute(f"PRAGMA table_info('{table}')")]


class Database:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(path, isolation_level=None)
        try:
            self.connection.execute("PRAGMA journal_mode=WAL")
            self.connection.execute("PRAGMA synchronous=FULL")
            self.connection.execute("PRAGMA foreign_keys=ON")
            migrate(self.connection)
        except BaseException:
            self.connection.close()
            raise

    def columns(self, table: str) -> list[str]:
        return table_columns(self.connection, table)

    @contextmanager
    def transaction(self) -> Iterator[None]:
        self.connection.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.connection.execute("COMMIT")
        except BaseException:
            self.connection.execute("ROLLBACK")
            raise

    @contextmanager
    def atomic(self) -> Iterator[None]:
        """All-or-nothing unit that nests inside a caller's transaction (a SAVEPOINT)."""
        name = f"sp{next(_savepoints)}"
        self.connection.execute(f"SAVEPOINT {name}")
        try:
            yield
            self.connection.execute(f"RELEASE {name}")
        except BaseException:
            self.connection.execute(f"ROLLBACK TO {name}")
            self.connection.execute(f"RELEASE {name}")
            raise

    def close(self) -> None:
        self.connection.close()
