---
id: dk-ebb2b5ef
type: task
created: 2026-11-06
status: todo
since: 2026-11-06
area: structure
priority: P2
rank: zzzzzzzzw
parent:
fixes: []
blocked_by: []
relates: [dk-b8ed82b5]
---
# Guard test: every sqlite table is in LOGICAL_TABLES or explicitly excluded; derive COMPARED


From the Phase 1 push-time structure review (P2). A new migration table can silently miss the capture boundary snapshot. Add a test that every `sqlite_master` table is in `storage/recording_store.LOGICAL_TABLES` or an explicit exclusion list (capture tables, migrations, sqlite_sequence), and derive `evaluation/replay/runner.COMPARED` from the registry instead of a second hand-kept tuple. Golden replay must not change.
