"""Recording persistence: capture sessions, broker calls, artifacts and logical state.

`logical_state` dumps every durable table the desk's behaviour depends on (market
observations excluded: they replay from the journal export) in one read, ordered by rowid;
`restore_state` inserts such a dump into a fresh database in foreign-key order. Capture rows
are never part of the logical state.
"""

import json
import sqlite3
from datetime import datetime
from typing import Any

from trading_desk.contracts.recording import BrokerCall, CaptureSession
from trading_desk.storage.database import Database

# Dependency order: rows only reference tables earlier in this list.
LOGICAL_TABLES = (
    "metadata",
    "events",
    "intents",
    "orders",
    "fills",
    "activity",
    "observations",
    "news_revisions",
    "feed_state",
    "feed_gaps",
    "consumer_offsets",
    "news_facts",
    "opportunities",
    "opportunity_dispositions",
    "gate_dedupe",
    "gate_jobs",
    "gate_cooldowns",
    "gate_transitions",
    "budget_reservations",
    "budget_attempts",
    "budget_overspend",
    "watcher_state",
    "trigger_outbox",
    "schedule_slots",
    "input_snapshots",
)
_ONLY = {"observations": "WHERE kind='news'"}  # market data replays from events.jsonl
_CAPTURE = (
    "capture_id,session,designation,started_at,start_seq,end_seq,directory,config_hashes,"
    "initial_state_hash,status,coverage,updated_at"
)

LogicalState = dict[str, dict[str, list[Any]]]


def _columns(connection: sqlite3.Connection, table: str) -> list[str]:
    return [str(r[1]) for r in connection.execute(f"PRAGMA table_info('{table}')")]


def logical_state(
    connection: sqlite3.Connection, tables: tuple[str, ...] = LOGICAL_TABLES
) -> LogicalState:
    state: LogicalState = {}
    for table in tables:
        columns = _columns(connection, table)
        rows = connection.execute(
            f"SELECT {','.join(columns)} FROM {table} {_ONLY.get(table, '')} ORDER BY rowid"
        )
        state[table] = {"columns": columns, "rows": [list(r) for r in rows]}
    return state


class RecordingStore:
    def __init__(self, db: Database):
        self.db = db

    def logical_state(self) -> LogicalState:
        return logical_state(self.db.connection)

    def restore_state(self, state: LogicalState) -> None:
        """Load a dump into an empty (freshly migrated) database, in one transaction."""
        with self.db.transaction():
            for table in LOGICAL_TABLES:
                part = state.get(table)
                if not part or not part["rows"]:
                    continue
                columns = part["columns"]
                marks = ",".join("?" for _ in columns)
                self.db.connection.executemany(
                    f"INSERT INTO {table}({','.join(columns)}) VALUES ({marks})", part["rows"]
                )

    def create(self, capture: CaptureSession) -> None:
        c = capture
        self.db.connection.execute(
            f"INSERT INTO capture_sessions({_CAPTURE}) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                c.capture_id,
                c.session.isoformat(),
                c.designation,
                c.started_at.isoformat(),
                c.start_seq,
                c.end_seq,
                c.directory,
                json.dumps(c.config_hashes, sort_keys=True),
                c.initial_state_hash,
                c.status,
                json.dumps(c.coverage, sort_keys=True),
                c.updated_at.isoformat(),
            ),
        )

    def capture(self, capture_id: str) -> CaptureSession | None:
        row = self.db.connection.execute(
            f"SELECT {_CAPTURE} FROM capture_sessions WHERE capture_id=?", (capture_id,)
        ).fetchone()
        return self._session(tuple(row)) if row else None

    def unfinished(self, session: str) -> CaptureSession | None:
        """The capture for this session still marked `capturing` (an interrupted run)."""
        row = self.db.connection.execute(
            f"SELECT {_CAPTURE} FROM capture_sessions WHERE session=? AND status='capturing' "
            "ORDER BY started_at DESC LIMIT 1",
            (session,),
        ).fetchone()
        return self._session(tuple(row)) if row else None

    def _session(self, row: tuple[Any, ...]) -> CaptureSession:
        names = _CAPTURE.split(",")
        values = dict(zip(names, row, strict=True))
        values["config_hashes"] = json.loads(values["config_hashes"])
        values["coverage"] = json.loads(values["coverage"])
        return CaptureSession.model_validate({"correlation_id": values["capture_id"], **values})

    def finish(
        self, capture_id: str, status: str, end_seq: int, coverage: dict[str, str], at: datetime
    ) -> None:
        self.db.connection.execute(
            "UPDATE capture_sessions SET status=?, end_seq=?, coverage=?, updated_at=? "
            "WHERE capture_id=?",
            (status, end_seq, json.dumps(coverage, sort_keys=True), at.isoformat(), capture_id),
        )

    def call(
        self,
        capture_id: str,
        operation: str,
        arguments: str,
        invoked_at: datetime,
        completed_at: datetime,
        outcome: str,
        result: str,
    ) -> None:
        self.db.connection.execute(
            "INSERT INTO broker_calls(capture_id,operation,arguments,invoked_at,completed_at,"
            "outcome,result) VALUES (?,?,?,?,?,?,?)",
            (
                capture_id,
                operation,
                arguments,
                invoked_at.isoformat(),
                completed_at.isoformat(),
                outcome,
                result,
            ),
        )

    def calls(self, capture_id: str) -> list[BrokerCall]:
        rows = self.db.connection.execute(
            "SELECT seq,operation,arguments,invoked_at,completed_at,outcome,result "
            "FROM broker_calls WHERE capture_id=? ORDER BY seq",
            (capture_id,),
        )
        names = ("seq", "operation", "arguments", "invoked_at", "completed_at", "outcome", "result")
        return [BrokerCall.model_validate(dict(zip(names, r, strict=True))) for r in rows]

    def artifact(
        self, capture_id: str, name: str, digest: str, size: int, complete: bool, at: datetime
    ) -> None:
        self.db.connection.execute(
            "INSERT INTO capture_artifacts(capture_id,name,sha256,bytes,complete,recorded_at) "
            "VALUES (?,?,?,?,?,?)",
            (capture_id, name, digest, size, int(complete), at.isoformat()),
        )

    def observations(self, after: int, until: int | None) -> list[dict[str, Any]]:
        """Journal rows in (after, until] as dicts, in durable order."""
        c = self.db.connection
        columns = _columns(c, "observations")
        rows = c.execute(
            f"SELECT {','.join(columns)} FROM observations WHERE seq>? AND (? IS NULL OR seq<=?) "
            "ORDER BY seq",
            (after, until, until),
        )
        return [dict(zip(columns, r, strict=True)) for r in rows]

    def gaps(self) -> list[dict[str, Any]]:
        c = self.db.connection
        columns = _columns(c, "feed_gaps")
        rows = c.execute(f"SELECT {','.join(columns)} FROM feed_gaps ORDER BY gap_id")
        return [dict(zip(columns, r, strict=True)) for r in rows]

    def insert_observation(self, row: dict[str, Any]) -> int:
        """Replay: journal a recorded observation with its original times; returns its seq.

        Sequences are reassigned in injection order; without overlays they equal the
        recorded ones because the boundary reserved the sequence (`reserve_sequence`).
        """
        columns = [c for c in row if c != "seq"]
        marks = ",".join("?" for _ in columns)
        cursor = self.db.connection.execute(
            f"INSERT INTO observations({','.join(columns)}) VALUES ({marks})",
            [row[c] for c in columns],
        )
        assert cursor.lastrowid is not None
        seq = cursor.lastrowid
        if row["kind"] == "news":  # the first receipt of a revision is its journal row
            envelope = json.loads(row["payload"])
            self.db.connection.execute(
                "INSERT OR IGNORE INTO news_revisions VALUES (?,?,?,?,?,?,?,?)",
                (
                    envelope["provider"],
                    envelope["article_id"],
                    envelope["revision"],
                    datetime.fromisoformat(envelope["published_at"]).isoformat(),
                    datetime.fromisoformat(envelope["updated_at"]).isoformat(),
                    row["received_at"],
                    envelope["content_hash"],
                    seq,
                ),
            )
        return seq

    def reserve_sequence(self, table: str, value: int) -> None:
        """Replay: continue a restored AUTOINCREMENT table after the capture boundary."""
        self.db.connection.execute("DELETE FROM sqlite_sequence WHERE name=?", (table,))
        self.db.connection.execute(
            "INSERT INTO sqlite_sequence(name, seq) VALUES (?, ?)", (table, value)
        )

    def apply_gap(self, gap: dict[str, Any]) -> None:
        """Replay: open or update a recorded feed gap row."""
        columns = list(gap)
        self.db.connection.execute(
            f"INSERT INTO feed_gaps({','.join(columns)}) VALUES ({','.join('?' for _ in columns)}) "
            "ON CONFLICT(gap_id) DO UPDATE SET ended_at=excluded.ended_at, "
            "recovery=excluded.recovery, unresolved=excluded.unresolved",
            [gap[c] for c in columns],
        )

    def schema_versions(self) -> tuple[int, ...]:
        rows = self.db.connection.execute("SELECT version FROM schema_migrations ORDER BY version")
        return tuple(int(r[0]) for r in rows)
