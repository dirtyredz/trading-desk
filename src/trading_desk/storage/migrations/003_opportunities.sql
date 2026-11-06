-- Phase 1 numeric facts, opportunities and their dispositions. Rows are immutable;
-- dispositions are append-only.
CREATE TABLE news_facts (
 event_id TEXT NOT NULL,
 parser_version TEXT NOT NULL,
 observation_seq INTEGER NOT NULL REFERENCES observations(seq),
 category TEXT,
 payload_hash TEXT NOT NULL,
 payload TEXT NOT NULL,
 PRIMARY KEY (event_id, parser_version)
);
CREATE TABLE opportunities (
 opportunity_id TEXT PRIMARY KEY,
 event_id TEXT NOT NULL,
 symbol TEXT NOT NULL,
 policy_version TEXT NOT NULL,
 story_key TEXT NOT NULL,
 cohort_id TEXT NOT NULL,
 observation_seq INTEGER NOT NULL REFERENCES observations(seq),
 eligible INTEGER NOT NULL CHECK (eligible IN (0, 1)),
 eligible_at TEXT,
 expires_at TEXT,
 observation_cutoff TEXT NOT NULL,
 config_hash TEXT NOT NULL,
 payload_hash TEXT NOT NULL,
 payload TEXT NOT NULL,
 UNIQUE (event_id, symbol, policy_version)
);
CREATE INDEX opportunities_window ON opportunities(eligible, expires_at);
CREATE TABLE opportunity_dispositions (
 seq INTEGER PRIMARY KEY AUTOINCREMENT,
 opportunity_id TEXT NOT NULL REFERENCES opportunities(opportunity_id),
 at TEXT NOT NULL,
 disposition TEXT NOT NULL,
 reason TEXT NOT NULL
);
CREATE INDEX opportunity_dispositions_by_id ON opportunity_dispositions(opportunity_id, seq);
