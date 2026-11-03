"""Persisted execution state; monetary values remain decimal strings."""

from datetime import datetime

from trading_desk.contracts.execution import Intent, Order
from trading_desk.storage.database import Database


class ExecutionStore:
    def __init__(self, db: Database):
        self.db = db

    def get(self, key: str, default: str = "") -> str:
        row = self.db.connection.execute(
            "SELECT value FROM metadata WHERE key=?", (key,)
        ).fetchone()
        return str(row[0]) if row else default

    def set(self, key: str, value: str) -> None:
        self.db.connection.execute("INSERT OR REPLACE INTO metadata VALUES (?,?)", (key, value))

    def save(self, intent: Intent) -> None:
        self.db.connection.execute(
            "INSERT INTO intents VALUES (?,?,?) "
            "ON CONFLICT(intent_id) DO UPDATE SET payload=excluded.payload",
            (intent.intent_id, intent.client_id, intent.model_dump_json()),
        )

    def intents(self) -> list[Intent]:
        return [
            Intent.model_validate_json(r[0])
            for r in self.db.connection.execute("SELECT payload FROM intents ORDER BY rowid")
        ]

    def order(self, order: Order) -> None:
        self.db.connection.execute(
            "INSERT OR REPLACE INTO orders VALUES (?,?)", (order.order_id, order.model_dump_json())
        )

    def orders(self) -> list[Order]:
        return [
            Order.model_validate_json(r[0])
            for r in self.db.connection.execute("SELECT payload FROM orders")
        ]

    def activity(self, kind: str, at: datetime, detail: str) -> None:
        self.db.connection.execute(
            "INSERT INTO activity(kind,at,detail) VALUES (?,?,?)", (kind, at.isoformat(), detail)
        )

    def count(self, kind: str, since: datetime) -> int:
        return sum(
            datetime.fromisoformat(r[0]) >= since
            for r in self.db.connection.execute("SELECT at FROM activity WHERE kind=?", (kind,))
        )
