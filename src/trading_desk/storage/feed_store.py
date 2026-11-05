"""Durable feed recovery state and gap records. No commit of its own: callers own the unit."""

from datetime import datetime

from trading_desk.contracts.ingestion import FeedGap, FeedState
from trading_desk.storage.database import Database


def _time(value: object) -> datetime | None:
    return None if value is None else datetime.fromisoformat(str(value))


class FeedStore:
    def __init__(self, db: Database):
        self.db = db

    def state(self, feed: str, now: datetime) -> FeedState:
        row = self.db.connection.execute(
            "SELECT cursor,generation,recovery_upper,continuation,status,updated_at "
            "FROM feed_state WHERE feed=?",
            (feed,),
        ).fetchone()
        if not row:
            return FeedState(correlation_id=feed, feed=feed, updated_at=now)
        return FeedState(
            correlation_id=feed,
            feed=feed,
            cursor=_time(row[0]),
            generation=int(row[1]),
            recovery_upper=_time(row[2]),
            continuation=row[3],
            status=row[4],
            updated_at=datetime.fromisoformat(row[5]),
        )

    def save(self, state: FeedState) -> None:
        previous = self.db.connection.execute(
            "SELECT cursor, generation FROM feed_state WHERE feed=?", (state.feed,)
        ).fetchone()
        if previous and state.generation < int(previous[1]):
            raise ValueError("feed generation cannot move backwards")
        old_cursor = _time(previous[0]) if previous else None
        if old_cursor and (state.cursor is None or state.cursor < old_cursor):
            raise ValueError("completed feed coverage cannot move backwards")
        self.db.connection.execute(
            "INSERT INTO feed_state VALUES (?,?,?,?,?,?,?) ON CONFLICT(feed) DO UPDATE SET "
            "cursor=excluded.cursor, generation=excluded.generation, "
            "recovery_upper=excluded.recovery_upper, continuation=excluded.continuation, "
            "status=excluded.status, updated_at=excluded.updated_at",
            (
                state.feed,
                state.cursor.isoformat() if state.cursor else None,
                state.generation,
                state.recovery_upper.isoformat() if state.recovery_upper else None,
                state.continuation,
                state.status,
                state.updated_at.isoformat(),
            ),
        )

    def open_gap(self, feed: str, generation: int, cause: str, started_at: datetime) -> int:
        cursor = self.db.connection.execute(
            "INSERT INTO feed_gaps(feed,generation,cause,started_at) VALUES (?,?,?,?)",
            (feed, generation, cause, started_at.isoformat()),
        )
        assert cursor.lastrowid is not None
        return cursor.lastrowid

    def close_gaps(
        self, feed: str, ended_at: datetime, recovery: str, unresolved: str | None = None
    ) -> int:
        """Close every open gap on a feed with recovery evidence; `unresolved` names loss."""
        return self.db.connection.execute(
            "UPDATE feed_gaps SET ended_at=?, recovery=?, unresolved=? "
            "WHERE feed=? AND ended_at IS NULL",
            (ended_at.isoformat(), recovery, unresolved, feed),
        ).rowcount

    def record_loss(
        self, feed: str, generation: int, cause: str, at: datetime, unresolved: str
    ) -> int:
        """A closed gap for input known to be lost (never recoverable); stays reportable."""
        cursor = self.db.connection.execute(
            "INSERT INTO feed_gaps(feed,generation,cause,started_at,ended_at,recovery,unresolved)"
            " VALUES (?,?,?,?,?,?,?)",
            (feed, generation, cause, at.isoformat(), at.isoformat(), "none", unresolved),
        )
        assert cursor.lastrowid is not None
        return cursor.lastrowid

    def gaps(self, feed: str | None = None, open_only: bool = False) -> list[FeedGap]:
        query = (
            "SELECT gap_id,feed,generation,cause,started_at,ended_at,recovery,unresolved "
            "FROM feed_gaps WHERE (? IS NULL OR feed=?)"
        )
        if open_only:
            query += " AND ended_at IS NULL"
        return [
            FeedGap(
                correlation_id=f"gap-{r[0]}",
                gap_id=r[0],
                feed=r[1],
                generation=r[2],
                cause=r[3],
                started_at=datetime.fromisoformat(r[4]),
                ended_at=_time(r[5]),
                recovery=r[6],
                unresolved=r[7],
            )
            for r in self.db.connection.execute(query + " ORDER BY gap_id", (feed, feed))
        ]
