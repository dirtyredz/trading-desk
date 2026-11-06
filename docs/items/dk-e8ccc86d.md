---
id: dk-e8ccc86d
type: task
created: 2026-11-06
status: todo
since: 2026-11-06
area: delivery
priority: P3
rank: zn
parent: dk-b8ed82b5
fixes: []
blocked_by: []
relates: []
---
# Fetch SIP quote windows during recording finalization


From the Phase 1 slice 7 build (2026-11-06). The plan asks for historical SIP bars and relevant quote windows for consolidated comparison. Finalize currently fetches one-minute SIP bars only (MarketHistory has no historical quote reader). Add a paged SIP quotes reader for short windows around opportunities and triggers, same background budget and strict 15-minute delay, labelled enrichment.
