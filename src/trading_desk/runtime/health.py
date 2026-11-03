"""Read-only health, including stale supervision and persistent recovery state."""

import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path


def status(path: Path) -> dict[str, str]:
    if not path.exists():
        return {"state": "not initialized"}
    with sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True) as connection:
        values = dict(connection.execute("SELECT key,value FROM metadata"))
    heartbeat = values.get("heartbeat", "")
    values["healthy"] = str(
        bool(heartbeat)
        and datetime.now(UTC) - datetime.fromisoformat(heartbeat) < timedelta(seconds=10)
    ).lower()
    return values
