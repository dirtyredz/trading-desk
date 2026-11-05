"""Ordered, atomic, checksummed SQL migrations, plus registration of legacy Phase 0 files.

Each migration and its history row commit in one `BEGIN IMMEDIATE` transaction. Statements
run one at a time: `executescript` would COMMIT any open transaction first, so a failing
migration could leave half its tables behind.
"""

import hashlib
import re
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

MIGRATIONS = Path(__file__).parent / "migrations"
HISTORY = "schema_migrations"
_NAME = re.compile(r"^(\d{3})_[a-z0-9_]+\.sql$")


class MigrationError(RuntimeError):
    """The database schema is not one this code may open or upgrade."""


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    sql: str

    @property
    def checksum(self) -> str:
        return hashlib.sha256(self.sql.encode()).hexdigest()


def load(directory: Path = MIGRATIONS) -> list[Migration]:
    found: list[Migration] = []
    for path in sorted(directory.glob("*.sql")):
        match = _NAME.match(path.name)
        if not match:
            raise MigrationError(f"unexpected migration file name {path.name}")
        # Line endings are normalized so a CRLF checkout keeps the same checksum.
        text = path.read_bytes().decode("utf-8").replace("\r\n", "\n")
        found.append(Migration(int(match.group(1)), path.name, text))
    versions = [m.version for m in found]
    if versions != list(range(1, len(found) + 1)):
        raise MigrationError(f"migrations must be numbered 001 upward without gaps: {versions}")
    return found


def statements(sql: str) -> list[str]:
    """Split a migration into complete statements without executescript's implicit COMMIT."""
    result: list[str] = []
    buffer = ""
    for line in sql.splitlines(keepends=True):
        if not buffer and (not line.strip() or line.lstrip().startswith("--")):
            continue
        buffer += line
        if sqlite3.complete_statement(buffer):
            result.append(buffer.strip())
            buffer = ""
    if buffer.strip():
        raise MigrationError("migration ends with an incomplete statement")
    return result


def _tables(connection: sqlite3.Connection) -> set[str]:
    return {
        r[0]
        for r in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        )
    }


def _shape(connection: sqlite3.Connection, table: str) -> list[tuple[object, ...]]:
    return [tuple(r) for r in connection.execute(f"PRAGMA table_info('{table}')")]


def _is_phase0(connection: sqlite3.Connection, first: Migration) -> bool:
    """A pre-history database is exactly the 001 schema; anything else is unknown."""
    reference = sqlite3.connect(":memory:")
    try:
        for statement in statements(first.sql):
            reference.execute(statement)
        expected = _tables(reference)
        if _tables(connection) != expected:
            return False
        return all(_shape(connection, t) == _shape(reference, t) for t in expected)
    finally:
        reference.close()


def _record(connection: sqlite3.Connection, migration: Migration) -> None:
    connection.execute(
        f"INSERT INTO {HISTORY}(version,name,checksum,applied_at) VALUES (?,?,?,?)",
        (migration.version, migration.name, migration.checksum, datetime.now(UTC).isoformat()),
    )


def _create_history(connection: sqlite3.Connection) -> None:
    connection.execute(
        f"CREATE TABLE IF NOT EXISTS {HISTORY} (version INTEGER PRIMARY KEY, "
        "name TEXT NOT NULL, checksum TEXT NOT NULL, applied_at TEXT NOT NULL)"
    )


def migrate(connection: sqlite3.Connection, directory: Path = MIGRATIONS) -> list[int]:
    """Bring the schema to the newest known version; return versions applied now."""
    if connection.in_transaction:
        raise MigrationError("migrations need an autocommit connection outside a transaction")
    known = load(directory)
    connection.execute("BEGIN IMMEDIATE")
    try:
        if HISTORY not in _tables(connection):
            existing = _tables(connection)
            if existing and not _is_phase0(connection, known[0]):
                raise MigrationError(f"unrecognized schema without history: {sorted(existing)}")
            _create_history(connection)
            if existing:
                _record(connection, known[0])  # legacy Phase 0: register, never rewrite rows
        applied = dict(connection.execute(f"SELECT version, checksum FROM {HISTORY}").fetchall())
        by_version = {m.version: m for m in known}
        newer = sorted(v for v in applied if v not in by_version)
        if newer:
            raise MigrationError(f"database schema {newer} is newer than this code supports")
        for version, checksum in applied.items():
            if by_version[version].checksum != checksum:
                raise MigrationError(f"applied migration {version:03d} was altered")
        connection.execute("COMMIT")
    except BaseException:
        connection.execute("ROLLBACK")
        raise
    done: list[int] = []
    for migration in known:
        if migration.version in applied:
            continue
        connection.execute("BEGIN IMMEDIATE")
        try:
            for statement in statements(migration.sql):
                connection.execute(statement)
            _record(connection, migration)
            connection.execute("COMMIT")
        except BaseException:
            connection.execute("ROLLBACK")
            raise
        done.append(migration.version)
    return done
