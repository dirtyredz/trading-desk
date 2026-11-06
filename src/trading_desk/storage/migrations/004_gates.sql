-- Phase 1 durable gates: dedupe keys, prioritized jobs with leases, cooldowns and an
-- append-only transition log (suppressions included, with their source and reason).
CREATE TABLE gate_dedupe (
 dedupe_key TEXT PRIMARY KEY,
 job_id TEXT NOT NULL,
 accepted_at TEXT NOT NULL
);
CREATE TABLE gate_jobs (
 seq INTEGER PRIMARY KEY AUTOINCREMENT,
 job_id TEXT NOT NULL UNIQUE,
 kind TEXT NOT NULL CHECK (kind IN ('held_position', 'primary_news', 'schedule', 'audit')),
 source_ref TEXT NOT NULL,
 priority INTEGER NOT NULL,
 due_at TEXT NOT NULL,
 deadline TEXT NOT NULL,
 status TEXT NOT NULL CHECK (status IN ('pending', 'leased', 'completed', 'expired', 'failed')),
 lease_generation INTEGER NOT NULL DEFAULT 0,
 lease_expires_at TEXT,
 updated_at TEXT NOT NULL
);
CREATE INDEX gate_jobs_queue ON gate_jobs(status, priority, due_at, seq);
CREATE TABLE gate_cooldowns (
 cooldown_key TEXT PRIMARY KEY,
 until TEXT NOT NULL,
 job_id TEXT NOT NULL
);
CREATE TABLE gate_transitions (
 seq INTEGER PRIMARY KEY AUTOINCREMENT,
 job_id TEXT,
 source_ref TEXT NOT NULL,
 at TEXT NOT NULL,
 transition TEXT NOT NULL,
 reason TEXT NOT NULL
);
