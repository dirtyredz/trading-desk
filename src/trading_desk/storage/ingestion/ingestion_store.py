"""Append-only observation journal, news revisions and independent consumer offsets.

Rows are never updated or deleted. A provider revision is stored once, under its first
receipt; the same revision with different content is an integrity error, not an overwrite.
Methods are atomic on their own and nest inside a caller's transaction.
"""

import json
from datetime import datetime
from typing import Any

from trading_desk.contracts.content import IntegrityError, content_hash
from trading_desk.contracts.ingestion import Appended, EventEnvelope, Observation
from trading_desk.contracts.market_data import MarketObservation
from trading_desk.storage.database import Database
from trading_desk.storage.ingestion.blob_store import BlobStore

_COLUMNS = (
    "seq,event_id,kind,run_id,correlation_id,source,feed,event_at,received_at,"
    "written_at,payload_hash,raw_hash,payload"
)


def _observation(row: tuple[object, ...]) -> Observation:
    seq, event_id, kind, run_id, correlation, source, feed, event_at, received, written = row[:10]
    payload_hash, raw_hash, payload = row[10:]
    return Observation(
        int(str(seq)),
        str(event_id),
        str(kind),
        str(run_id),
        str(correlation),
        str(source),
        str(feed),
        datetime.fromisoformat(str(event_at)),
        datetime.fromisoformat(str(received)),
        datetime.fromisoformat(str(written)),
        str(payload_hash),
        None if raw_hash is None else str(raw_hash),
        str(payload),
    )


class IngestionStore:
    def __init__(self, db: Database, blobs: BlobStore):
        self.db = db
        self.blobs = blobs

    def _existing(self, event_id: str) -> tuple[int, str] | None:
        row = self.db.connection.execute(
            "SELECT seq, payload_hash FROM observations WHERE event_id=?", (event_id,)
        ).fetchone()
        return (int(row[0]), str(row[1])) if row else None

    def _insert(
        self,
        event_id: str,
        kind: str,
        record: EventEnvelope | MarketObservation,
        source: str,
        feed: str,
        event_at: datetime,
        received_at: datetime,
        written_at: datetime,
        payload: str,
        raw_hash: str | None,
    ) -> int:
        cursor = self.db.connection.execute(
            f"INSERT INTO observations({_COLUMNS.removeprefix('seq,')}) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                event_id,
                kind,
                record.run_id,
                record.correlation_id,
                source,
                feed,
                event_at.isoformat(),
                received_at.isoformat(),
                written_at.isoformat(),
                content_hash(payload),
                raw_hash,
                payload,
            ),
        )
        assert cursor.lastrowid is not None
        return cursor.lastrowid

    def append_news(self, envelope: EventEnvelope, raw: bytes, written_at: datetime) -> Appended:
        """Retain the raw payload durably, then journal the revision under its first receipt."""
        if self.blobs.put(raw) != envelope.raw_hash:
            raise IntegrityError("raw payload does not match the envelope's raw_hash")
        with self.db.atomic():
            row = self.db.connection.execute(
                "SELECT content_hash, observation_seq FROM news_revisions "
                "WHERE provider=? AND article_id=? AND revision=?",
                (envelope.provider, envelope.article_id, envelope.revision),
            ).fetchone()
            if row:
                if row[0] != envelope.content_hash:
                    raise IntegrityError(
                        f"revision {envelope.event_id} already stored with different content"
                    )
                return Appended(int(row[1]), False)
            seq = self._insert(
                envelope.event_id,
                "news",
                envelope,
                envelope.provider,
                envelope.feed,
                envelope.updated_at,
                envelope.received_at,
                written_at,
                envelope.model_dump_json(),
                envelope.raw_hash,
            )
            self.db.connection.execute(
                "INSERT INTO news_revisions VALUES (?,?,?,?,?,?,?,?)",
                (
                    envelope.provider,
                    envelope.article_id,
                    envelope.revision,
                    envelope.published_at.isoformat(),
                    envelope.updated_at.isoformat(),
                    envelope.received_at.isoformat(),
                    envelope.content_hash,
                    seq,
                ),
            )
            return Appended(seq, True)

    def append_market(self, observation: MarketObservation, written_at: datetime) -> Appended:
        event_id = f"{observation.feed}:{observation.purpose}:{observation.observation_id}"
        payload = observation.model_dump_json()
        with self.db.atomic():
            existing = self._existing(event_id)
            if existing:
                if existing[1] != content_hash(payload):
                    raise IntegrityError(f"market observation {event_id} changed")
                return Appended(existing[0], False)
            seq = self._insert(
                event_id,
                "market",
                observation,
                "alpaca",
                observation.feed,
                observation.event_at,
                observation.acquired_at,
                written_at,
                payload,
                None,
            )
            return Appended(seq, True)

    def read(self, after: int = 0, limit: int = 500, kind: str | None = None) -> list[Observation]:
        query = f"SELECT {_COLUMNS} FROM observations WHERE seq>?"
        arguments: tuple[object, ...] = (after,)
        if kind is not None:
            query += " AND kind=?"
            arguments += (kind,)
        rows = self.db.connection.execute(query + " ORDER BY seq LIMIT ?", (*arguments, limit))
        return [_observation(tuple(r)) for r in rows]

    def latest_seq(self) -> int:
        row = self.db.connection.execute("SELECT MAX(seq) FROM observations").fetchone()
        return int(row[0] or 0)

    def news(self, seq: int) -> EventEnvelope:
        row = self.db.connection.execute(
            "SELECT payload FROM observations WHERE seq=? AND kind='news'", (seq,)
        ).fetchone()
        if not row:
            raise KeyError(seq)
        return EventEnvelope.model_validate_json(row[0])

    def raw(self, seq: int) -> bytes:
        """The retained raw payload; a missing or altered blob raises BlobError."""
        row = self.db.connection.execute(
            "SELECT raw_hash FROM observations WHERE seq=?", (seq,)
        ).fetchone()
        if not row or row[0] is None:
            raise KeyError(seq)
        return self.blobs.get(str(row[0]))

    def revisions(self, provider: str, article_id: str) -> list[tuple[str, datetime, int]]:
        """Each stored revision with its original first receipt and journal sequence."""
        rows = self.db.connection.execute(
            "SELECT revision, first_received_at, observation_seq FROM news_revisions "
            "WHERE provider=? AND article_id=? ORDER BY observation_seq",
            (provider, article_id),
        )
        return [(str(r[0]), datetime.fromisoformat(r[1]), int(r[2])) for r in rows]

    def rows(self, after: int, until: int | None) -> list[dict[str, Any]]:
        """Journal rows in (after, until] as stored, column by column (the export form)."""
        columns = self.db.columns("observations")
        rows = self.db.connection.execute(
            f"SELECT {','.join(columns)} FROM observations WHERE seq>? AND (? IS NULL OR seq<=?) "
            "ORDER BY seq",
            (after, until, until),
        )
        return [dict(zip(columns, r, strict=True)) for r in rows]

    def restore(self, row: dict[str, Any]) -> int:
        """Replay: journal an exported row with its original times; returns its seq.

        Sequences are reassigned in injection order; without overlays they equal the
        recorded ones because the boundary reserved the sequence (`continue_after`).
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

    def continue_after(self, seq: int) -> None:
        """Replay: new journal rows continue after the capture boundary's sequence."""
        self.db.connection.execute("DELETE FROM sqlite_sequence WHERE name='observations'")
        self.db.connection.execute(
            "INSERT INTO sqlite_sequence(name, seq) VALUES ('observations', ?)", (seq,)
        )

    def offset(self, consumer: str) -> int:
        row = self.db.connection.execute(
            "SELECT seq FROM consumer_offsets WHERE consumer=?", (consumer,)
        ).fetchone()
        return int(row[0]) if row else 0

    def advance(self, consumer: str, seq: int, at: datetime) -> None:
        """Checkpoint one consumer; offsets never move backwards or past the durable journal."""
        with self.db.atomic():
            if seq < self.offset(consumer):
                raise ValueError(f"consumer {consumer} offset cannot move backwards")
            if seq > self.latest_seq():
                raise ValueError(f"consumer {consumer} offset beyond the durable journal")
            self.db.connection.execute(
                "INSERT INTO consumer_offsets VALUES (?,?,?) ON CONFLICT(consumer) "
                "DO UPDATE SET seq=excluded.seq, updated_at=excluded.updated_at",
                (consumer, seq, at.isoformat()),
            )
