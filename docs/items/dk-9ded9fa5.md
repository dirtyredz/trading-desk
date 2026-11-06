---
id: dk-9ded9fa5
type: task
created: 2026-11-06
status: todo
since: 2026-11-06
area: structure
priority: P2
rank: zzzzzzzzn
parent:
fixes: []
blocked_by: []
relates: [dk-b8ed82b5]
---
# Move pipeline.trigger_kind into signals/gates


From the Phase 1 push-time structure review (P2). `runtime/pipeline.trigger_kind` decides a trigger's job kind (gate policy). Move it into `signals/gates/` (e.g. `deduplication.py`) with its tests, leaving the pipeline to call it.
