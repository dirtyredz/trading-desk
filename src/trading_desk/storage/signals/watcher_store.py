"""Watcher state, the trigger outbox, schedule slots and input snapshots.

No method commits on its own: a watcher's state, its journal checkpoint and the triggers it
produced commit in the caller's transaction, so a crash replays the step whole or not at all.
"""

import hashlib
import json
from datetime import datetime
from typing import Any

from trading_desk.contracts.watchers import ScheduleSlot, Trigger
from trading_desk.storage.database import Database
from trading_desk.storage.ingestion.ingestion_store import IntegrityError


class StateConflict(ValueError):
    """Another writer advanced this watcher state (version mismatch)."""


class WatcherStore:
    def __init__(self, db: Database):
        self.db = db

    def state(self, watcher: str, key: str) -> tuple[int, dict[str, Any]]:
        row = self.db.connection.execute(
            "SELECT version, state FROM watcher_state WHERE watcher=? AND key=?", (watcher, key)
        ).fetchone()
        return (int(row[0]), json.loads(row[1])) if row else (0, {})

    def put_state(
        self, watcher: str, key: str, version: int, state: dict[str, Any], at: datetime
    ) -> int:
        """Write `state` over `version`; returns the new version."""
        current, _ = self.state(watcher, key)
        if current != version:
            raise StateConflict(f"{watcher}/{key} is at version {current}, not {version}")
        self.db.connection.execute(
            "INSERT INTO watcher_state VALUES (?,?,?,?,?) ON CONFLICT(watcher, key) DO UPDATE "
            "SET version=excluded.version, state=excluded.state, updated_at=excluded.updated_at",
            (watcher, key, version + 1, json.dumps(state, sort_keys=True), at.isoformat()),
        )
        return version + 1

    def emit(self, trigger: Trigger) -> bool:
        """Add to the outbox once; the same ID with other content is an integrity error."""
        payload = trigger.model_dump_json()
        digest = hashlib.sha256(payload.encode()).hexdigest()
        row = self.db.connection.execute(
            "SELECT payload_hash FROM trigger_outbox WHERE trigger_id=?", (trigger.trigger_id,)
        ).fetchone()
        if row:
            if row[0] != digest:
                raise IntegrityError(f"trigger {trigger.trigger_id} changed")
            return False
        self.db.connection.execute(
            "INSERT INTO trigger_outbox(trigger_id,watcher,kind,symbol,at,payload_hash,payload) "
            "VALUES (?,?,?,?,?,?,?)",
            (
                trigger.trigger_id,
                trigger.watcher,
                trigger.kind,
                trigger.symbol,
                trigger.at.isoformat(),
                digest,
                payload,
            ),
        )
        return True

    def pending(self, limit: int = 100) -> list[Trigger]:
        rows = self.db.connection.execute(
            "SELECT payload FROM trigger_outbox WHERE acknowledged_at IS NULL ORDER BY seq LIMIT ?",
            (limit,),
        )
        return [Trigger.model_validate_json(r[0]) for r in rows]

    def triggers(self) -> list[Trigger]:
        rows = self.db.connection.execute("SELECT payload FROM trigger_outbox ORDER BY seq")
        return [Trigger.model_validate_json(r[0]) for r in rows]

    def acknowledge(self, trigger_id: str, at: datetime) -> None:
        self.db.connection.execute(
            "UPDATE trigger_outbox SET acknowledged_at=? WHERE trigger_id=? "
            "AND acknowledged_at IS NULL",
            (at.isoformat(), trigger_id),
        )

    def record_slot(self, slot: ScheduleSlot, status: str, at: datetime) -> bool:
        """A slot is fired or missed exactly once; False when it was already recorded."""
        cursor = self.db.connection.execute(
            "INSERT OR IGNORE INTO schedule_slots VALUES (?,?,?,?,?,?)",
            (
                slot.slot_id,
                slot.kind,
                slot.session.isoformat(),
                slot.due_at.isoformat(),
                status,
                at.isoformat(),
            ),
        )
        return cursor.rowcount == 1

    def slots(self, session: str | None = None) -> dict[str, str]:
        rows = self.db.connection.execute(
            "SELECT slot_id, status FROM schedule_slots WHERE (? IS NULL OR session=?)",
            (session, session),
        )
        return {str(r[0]): str(r[1]) for r in rows}

    def latest_snapshot(self, kind: str, session: str) -> str | None:
        """The most recently recorded input of this kind for a session (its payload)."""
        row = self.db.connection.execute(
            "SELECT payload FROM input_snapshots WHERE kind=? AND session=? "
            "ORDER BY recorded_at DESC, rowid DESC LIMIT 1",
            (kind, session),
        ).fetchone()
        return str(row[0]) if row else None

    def snapshot(
        self,
        kind: str,
        session: str | None,
        source: str,
        retrieved_at: datetime,
        payload: str,
        verification: str,
        at: datetime,
    ) -> str:
        """Immutable copy of an owner input with its provenance; returns its content ID."""
        snapshot_id = f"{kind}-" + hashlib.sha256(payload.encode()).hexdigest()
        self.db.connection.execute(
            "INSERT OR IGNORE INTO input_snapshots VALUES (?,?,?,?,?,?,?,?)",
            (
                snapshot_id,
                kind,
                session,
                source,
                retrieved_at.isoformat(),
                payload,
                verification,
                at.isoformat(),
            ),
        )
        return snapshot_id
