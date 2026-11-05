"""Append-only fill ledger persistence. Shares the caller's connection and transaction."""

from datetime import datetime
from decimal import Decimal

from trading_desk.storage.database import Database


class FillStore:
    """Never commits on its own: a fill and its order state commit in the caller's transaction."""

    def __init__(self, db: Database):
        self.db = db

    def append(
        self,
        order_id: str,
        cumulative_qty: Decimal,
        delta_qty: Decimal,
        notional: Decimal,
        haircut: Decimal,
        at: datetime,
    ) -> None:
        self.db.connection.execute(
            "INSERT INTO fills VALUES (?,?,?,?,?,?)",
            (
                order_id,
                str(cumulative_qty),
                str(delta_qty),
                str(notional),
                str(haircut),
                at.isoformat(),
            ),
        )

    def haircut_since(self, since: str = "") -> Decimal:
        rows = self.db.connection.execute("SELECT haircut FROM fills WHERE at>=?", (since,))
        return sum((Decimal(r[0]) for r in rows), Decimal(0))
