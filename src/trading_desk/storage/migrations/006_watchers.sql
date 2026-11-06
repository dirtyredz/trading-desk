-- Phase 1 watchers. Per-watcher journal checkpoints reuse consumer_offsets (002).
CREATE TABLE watcher_state (
 watcher TEXT NOT NULL,
 key TEXT NOT NULL,
 version INTEGER NOT NULL,
 state TEXT NOT NULL,
 updated_at TEXT NOT NULL,
 PRIMARY KEY (watcher, key)
);
CREATE TABLE trigger_outbox (
 seq INTEGER PRIMARY KEY AUTOINCREMENT,
 trigger_id TEXT NOT NULL UNIQUE,
 watcher TEXT NOT NULL,
 kind TEXT NOT NULL,
 symbol TEXT,
 at TEXT NOT NULL,
 payload_hash TEXT NOT NULL,
 payload TEXT NOT NULL,
 acknowledged_at TEXT
);
CREATE INDEX trigger_outbox_pending ON trigger_outbox(acknowledged_at, seq);
CREATE TABLE schedule_slots (
 slot_id TEXT PRIMARY KEY,
 kind TEXT NOT NULL,
 session TEXT NOT NULL,
 due_at TEXT NOT NULL,
 status TEXT NOT NULL CHECK (status IN ('fired', 'missed')),
 recorded_at TEXT NOT NULL
);
CREATE TABLE input_snapshots (
 snapshot_id TEXT PRIMARY KEY,
 kind TEXT NOT NULL CHECK (kind IN ('plan', 'calendar')),
 session TEXT,
 source TEXT NOT NULL,
 retrieved_at TEXT NOT NULL,
 payload TEXT NOT NULL,
 verification TEXT NOT NULL,
 recorded_at TEXT NOT NULL
);
