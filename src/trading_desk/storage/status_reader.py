"""Read-only status snapshot of a desk database, for the owner `status` command.

Opens the file read-only (never migrates or writes), so it works beside a running writer.
Phase 1 tables are read only when present: an older database still reports its metadata.
"""

import sqlite3
from contextlib import closing
from pathlib import Path


def read_status(path: Path) -> dict[str, str]:
    uri = path.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as connection:
        values = {str(k): str(v) for k, v in connection.execute("SELECT key,value FROM metadata")}
        tables = {
            str(r[0])
            for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        if "feed_state" in tables:
            for feed, status, cursor in connection.execute(
                "SELECT feed, status, cursor FROM feed_state ORDER BY feed"
            ):
                values[f"feed:{feed}"] = f"{status}; covered through {cursor or 'nothing yet'}"
        if "feed_gaps" in tables:
            open_gaps = connection.execute(
                "SELECT feed, COUNT(*) FROM feed_gaps WHERE ended_at IS NULL GROUP BY feed"
            ).fetchall()
            values["open_gaps"] = ", ".join(f"{f} ({n})" for f, n in open_gaps) or "none"
        if "gate_jobs" in tables:
            count, oldest = connection.execute(
                "SELECT COUNT(*), MIN(due_at) FROM gate_jobs WHERE status IN ('pending','leased')"
            ).fetchone()
            values["jobs_pending"] = str(count)
            values["oldest_pending_job"] = str(oldest or "none")
    return values
