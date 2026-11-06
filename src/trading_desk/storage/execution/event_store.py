"""Durable queue; acknowledgment is explicit and never deletes evidence."""

from trading_desk.contracts.events import Event
from trading_desk.storage.database import Database


class EventStore:
    def __init__(self, db: Database):
        self.db = db

    def put(self, event: Event) -> None:
        previous = self.get(event.event_id)
        if previous and previous != event:
            raise ValueError("event ID collision; revisions require distinct IDs")
        self.db.connection.execute(
            "INSERT OR IGNORE INTO events(event_id,payload) VALUES (?,?)",
            (event.event_id, event.model_dump_json()),
        )

    def admit(self, event: Event) -> Event:
        """Store a freshly fetched event, or return the stored original for a retry.

        A refetch of the same provider revision differs only in fetch-time `received_at`;
        the first receipt stays authoritative for the 15-minute/24-hour eligibility checks.
        Any other difference is still an ID collision (put raises).
        """
        previous = self.get(event.event_id)
        if previous and previous == event.model_copy(update={"received_at": previous.received_at}):
            return previous
        self.put(event)
        return event

    def get(self, event_id: str) -> Event | None:
        row = self.db.connection.execute(
            "SELECT payload FROM events WHERE event_id=?", (event_id,)
        ).fetchone()
        return Event.model_validate_json(row[0]) if row else None

    def pending(self) -> list[Event]:
        return [
            Event.model_validate_json(r[0])
            for r in self.db.connection.execute(
                "SELECT payload FROM events WHERE acknowledged=0 ORDER BY rowid"
            )
        ]

    def acknowledge(self, event_id: str) -> None:
        self.db.connection.execute("UPDATE events SET acknowledged=1 WHERE event_id=?", (event_id,))
