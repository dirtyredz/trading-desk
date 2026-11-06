---
id: dk-4f9f9dc7
type: task
created: 2026-11-06
status: todo
since: 2026-11-06
area: structure
priority: P2
rank: zzzzzzzt
parent:
fixes: []
blocked_by: []
relates: [dk-b8ed82b5]
---
# Move payload parsing and budget-stat shaping out of record_day.finalize and record_day


From the Phase 1 push-time structure review (P2). `runtime/record_day.py` parses market payload JSON to find observed symbols in `finalize`, and shapes `RequestBudget.stats` into the `rest_budget` JSON in the background step; `finalize` also parses that JSON back for the latency report. Move symbol extraction into the store or `evaluation/replay/enrichment.py`/`latency.py`, and the budget-stat shaping next to the latency report or the budget, so the owner flow only orchestrates.
