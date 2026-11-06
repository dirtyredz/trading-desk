---
id: dk-8ccb2c2f
type: task
created: 2026-11-06
status: todo
since: 2026-11-06
area: structure
priority: P2
rank: zzzzzzzz
parent:
fixes: []
blocked_by: []
relates: [dk-b8ed82b5]
---
# One storage time codec (to_db/from_db) instead of duplicated helpers and raw isoformat


From the Phase 1 push-time structure review (P2). `storage/signals/gate_store.utc` and `storage/ingestion/feed_store._time` duplicate datetime decoding, and about 55 sites call `.isoformat()` / `datetime.fromisoformat` directly. Add one storage time codec (`to_db`/`from_db`, None-aware) and use it in every store. Stored text must stay byte-identical (golden replay must not change).
