---
id: dk-8088fbdc
type: task
created: 2026-11-06
status: todo
since: 2026-11-06
area: delivery
priority: P3
rank: z
parent: dk-b8ed82b5
fixes: []
blocked_by: []
relates: []
---
# Measure durable-write-to-routing latency


From the Phase 1 slice 7 build (2026-11-06). Opportunity dispositions and gate offers are stamped at the observation cutoff (for deterministic replay), so latency.json reports durable-write-to-routing as not estimable. Record the actual pipeline processing time separately (e.g. a routed_at column or a per-cycle marker with step timings) without feeding it back into decisions, and report it.
