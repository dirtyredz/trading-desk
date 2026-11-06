---
id: dk-bdda008c
type: task
created: 2026-11-06
status: todo
since: 2026-11-06
area: structure
priority: P2
rank: zzzzzzz
parent:
fixes: []
blocked_by: []
relates: [dk-b8ed82b5]
---
# Group storage recording_store.py and status_reader.py into a subfolder when the next store lands


From the Phase 1 push-time structure review (P2). `storage/` root holds `database.py`, `migrate.py`, `status_reader.py` and `recording_store.py` beside the `execution/`, `ingestion/` and `signals/` subfolders. When the next store lands at the root, move `recording_store.py` (and `status_reader.py`) into a responsibility subfolder (e.g. `storage/recording/`) instead of adding another loose file.

Acceptance: storage root keeps only database lifecycle and migrations; STRUCTURE.md Layout updated.
