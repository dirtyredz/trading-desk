---
id: dk-1b3bcb32
type: task
created: 2026-11-06
status: todo
since: 2026-11-06
area: structure
priority: P2
rank: zzzzzzzy
parent:
fixes: []
blocked_by: []
relates: [dk-b8ed82b5]
---
# Move SignalPipeline health publication to runtime/health.py and build_pipeline beside assembly


From the Phase 1 push-time structure review (P2). `runtime/pipeline.py` mixes the signal step, the health key/value publication (`SignalPipeline._health`) and stack assembly (`build_pipeline`). Move health shaping into `runtime/health.py` and `build_pipeline` next to `runtime/assembly.py`.
