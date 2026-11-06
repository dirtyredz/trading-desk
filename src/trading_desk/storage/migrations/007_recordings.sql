-- Phase 1 durable recording: capture sessions, ordered broker calls and markers, and an
-- append-only artifact inventory. Inputs themselves stay in the observation journal.
CREATE TABLE capture_sessions (
 capture_id TEXT PRIMARY KEY,
 session TEXT NOT NULL,
 designation TEXT NOT NULL CHECK (designation IN ('genuine', 'synthetic')),
 started_at TEXT NOT NULL,
 start_seq INTEGER NOT NULL,
 end_seq INTEGER,
 directory TEXT NOT NULL,
 config_hashes TEXT NOT NULL,
 initial_state_hash TEXT NOT NULL,
 status TEXT NOT NULL CHECK (status IN ('capturing', 'complete', 'incomplete')),
 coverage TEXT NOT NULL DEFAULT '{}',
 updated_at TEXT NOT NULL
);
CREATE TABLE broker_calls (
 seq INTEGER PRIMARY KEY AUTOINCREMENT,
 capture_id TEXT NOT NULL REFERENCES capture_sessions(capture_id),
 operation TEXT NOT NULL,
 arguments TEXT NOT NULL,
 invoked_at TEXT NOT NULL,
 completed_at TEXT NOT NULL,
 outcome TEXT NOT NULL CHECK (outcome IN ('result', 'error', 'marker')),
 result TEXT NOT NULL
);
CREATE INDEX broker_calls_capture ON broker_calls(capture_id, seq);
CREATE TABLE capture_artifacts (
 seq INTEGER PRIMARY KEY AUTOINCREMENT,
 capture_id TEXT NOT NULL REFERENCES capture_sessions(capture_id),
 name TEXT NOT NULL,
 sha256 TEXT NOT NULL,
 bytes INTEGER NOT NULL,
 complete INTEGER NOT NULL CHECK (complete IN (0, 1)),
 recorded_at TEXT NOT NULL
);
