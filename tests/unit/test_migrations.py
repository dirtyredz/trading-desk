import shutil
import sqlite3
from pathlib import Path

import pytest

from trading_desk.storage.database import Database
from trading_desk.storage.execution.execution_store import ExecutionStore
from trading_desk.storage.migrate import MIGRATIONS, MigrationError, load, migrate, statements


def _history(path: Path) -> list[int]:
    connection = sqlite3.connect(path)
    try:
        return [r[0] for r in connection.execute("SELECT version FROM schema_migrations")]
    finally:
        connection.close()


def _phase0(path: Path) -> None:
    """A database exactly as the Phase 0 code left it: 001 via executescript, no history."""
    connection = sqlite3.connect(path, isolation_level=None)
    connection.executescript((MIGRATIONS / "001_core.sql").read_text())
    connection.executescript(
        """
        INSERT INTO metadata VALUES ('kill', 'owner kill');
        INSERT INTO metadata VALUES ('account_id', 'paper-id');
        INSERT INTO events(event_id,payload,acknowledged) VALUES ('e1','{"x":1}',1);
        INSERT INTO intents VALUES ('i1','td-1','{"intent":1}');
        INSERT INTO orders VALUES ('o1','{"order":1}');
        INSERT INTO fills VALUES ('o1','2','2','200','0.1','2026-11-04T15:00:00+00:00');
        INSERT INTO activity(kind,at,detail) VALUES ('entry_attempt','2026-11-04','AAA');
        """
    )
    connection.close()


def test_empty_database_applies_every_migration(tmp_path: Path) -> None:
    db = Database(tmp_path / "desk.sqlite3")
    db.close()
    assert _history(tmp_path / "desk.sqlite3") == [m.version for m in load()]


def test_phase0_database_upgrades_without_touching_rows(tmp_path: Path) -> None:
    path = tmp_path / "desk.sqlite3"
    _phase0(path)
    db = Database(path)
    try:
        store = ExecutionStore(db)
        assert store.get("kill") == "owner kill"
        assert store.get("account_id") == "paper-id"
        connection = db.connection
        assert connection.execute("SELECT acknowledged FROM events").fetchall() == [(1,)]
        assert connection.execute("SELECT * FROM intents").fetchall() == [
            ("i1", "td-1", '{"intent":1}')
        ]
        assert connection.execute("SELECT haircut FROM fills").fetchall() == [("0.1",)]
        assert connection.execute("SELECT count(*) FROM activity").fetchone() == (1,)
        assert connection.execute("SELECT count(*) FROM observations").fetchone() == (0,)
    finally:
        db.close()
    assert _history(path) == [m.version for m in load()]


def test_repeated_open_applies_nothing(tmp_path: Path) -> None:
    path = tmp_path / "desk.sqlite3"
    Database(path).close()
    connection = sqlite3.connect(path, isolation_level=None)
    try:
        assert migrate(connection) == []
    finally:
        connection.close()
    Database(path).close()
    assert _history(path) == [m.version for m in load()]


def test_failed_migration_rolls_back_entirely(tmp_path: Path) -> None:
    directory = tmp_path / "migrations"
    directory.mkdir()
    shutil.copy(MIGRATIONS / "001_core.sql", directory)
    (directory / "002_broken.sql").write_text(
        "CREATE TABLE half (x INTEGER);\nINSERT INTO missing_table VALUES (1);\n"
    )
    connection = sqlite3.connect(tmp_path / "desk.sqlite3", isolation_level=None)
    try:
        with pytest.raises(sqlite3.OperationalError, match="missing_table"):
            migrate(connection, directory)
        tables = {r[0] for r in connection.execute("SELECT name FROM sqlite_master")}
        assert "half" not in tables
        assert [r[0] for r in connection.execute("SELECT version FROM schema_migrations")] == [1]
        assert not connection.in_transaction
    finally:
        connection.close()


def test_unsupported_newer_schema_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "desk.sqlite3"
    Database(path).close()
    connection = sqlite3.connect(path, isolation_level=None)
    connection.execute("INSERT INTO schema_migrations VALUES (99,'099_future.sql','x','now')")
    connection.close()
    with pytest.raises(MigrationError, match="newer"):
        Database(path)


def test_altered_applied_migration_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "desk.sqlite3"
    Database(path).close()
    connection = sqlite3.connect(path, isolation_level=None)
    connection.execute("UPDATE schema_migrations SET checksum='changed' WHERE version=2")
    connection.close()
    with pytest.raises(MigrationError, match="altered"):
        Database(path)


def test_unknown_schema_without_history_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "desk.sqlite3"
    connection = sqlite3.connect(path)
    connection.execute("CREATE TABLE something_else (x)")
    connection.close()
    with pytest.raises(MigrationError, match="unrecognized"):
        Database(path)


def test_checksum_ignores_checkout_line_endings(tmp_path: Path) -> None:
    (tmp_path / "001_core.sql").write_bytes(
        (MIGRATIONS / "001_core.sql").read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    )
    assert load(tmp_path)[0].checksum == load()[0].checksum


def test_statement_split_keeps_semicolons_inside_literals() -> None:
    sql = "-- note\nINSERT INTO t VALUES ('a;b');\n\nCREATE TABLE u (x);\n"
    assert statements(sql) == ["INSERT INTO t VALUES ('a;b');", "CREATE TABLE u (x);"]
