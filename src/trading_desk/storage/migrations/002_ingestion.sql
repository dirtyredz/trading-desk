-- Phase 1 durable input journal. 001 and its diagnostic `events` table stay unchanged.
CREATE TABLE observations (
 seq INTEGER PRIMARY KEY AUTOINCREMENT,
 event_id TEXT NOT NULL UNIQUE,
 kind TEXT NOT NULL CHECK (kind IN ('news', 'market')),
 run_id TEXT NOT NULL,
 correlation_id TEXT NOT NULL,
 source TEXT NOT NULL,
 feed TEXT NOT NULL,
 event_at TEXT NOT NULL,
 received_at TEXT NOT NULL,
 written_at TEXT NOT NULL,
 payload_hash TEXT NOT NULL,
 raw_hash TEXT,
 payload TEXT NOT NULL
);
CREATE INDEX observations_kind ON observations(kind, seq);
CREATE TABLE news_revisions (
 provider TEXT NOT NULL,
 article_id TEXT NOT NULL,
 revision TEXT NOT NULL,
 published_at TEXT NOT NULL,
 updated_at TEXT NOT NULL,
 first_received_at TEXT NOT NULL,
 content_hash TEXT NOT NULL,
 observation_seq INTEGER NOT NULL REFERENCES observations(seq),
 PRIMARY KEY (provider, article_id, revision)
);
CREATE TABLE feed_state (
 feed TEXT PRIMARY KEY,
 cursor TEXT,
 generation INTEGER NOT NULL,
 recovery_upper TEXT,
 continuation TEXT,
 status TEXT NOT NULL CHECK (status IN ('unready', 'recovering', 'caught_up')),
 updated_at TEXT NOT NULL
);
CREATE TABLE consumer_offsets (
 consumer TEXT PRIMARY KEY,
 seq INTEGER NOT NULL,
 updated_at TEXT NOT NULL
);
CREATE TABLE feed_gaps (
 gap_id INTEGER PRIMARY KEY AUTOINCREMENT,
 feed TEXT NOT NULL,
 generation INTEGER NOT NULL,
 cause TEXT NOT NULL,
 started_at TEXT NOT NULL,
 ended_at TEXT,
 recovery TEXT,
 unresolved TEXT
);
CREATE INDEX feed_gaps_open ON feed_gaps(feed, ended_at);
