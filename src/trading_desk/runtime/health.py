"""Read-only health: the stored status snapshot plus heartbeat staleness.

Broker reconciliation (`ready`) and ingestion readiness (`ingestion_ready`, written by the
signal pipeline) are reported separately; neither implies the other.
"""

from datetime import UTC, datetime, timedelta
from pathlib import Path

from trading_desk.storage.status_reader import read_status


def status(path: Path) -> dict[str, str]:
    if not path.exists():
        return {"state": "not initialized"}
    values = read_status(path)
    heartbeat = values.get("heartbeat", "")
    values["healthy"] = str(
        bool(heartbeat)
        and datetime.now(UTC) - datetime.fromisoformat(heartbeat) < timedelta(seconds=10)
    ).lower()
    return values
