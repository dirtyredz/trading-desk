---
id: dk-7ddac28c
type: task
created: 2026-11-06
status: todo
since: 2026-11-06
area: delivery
priority: P3
rank: zt
parent: dk-b8ed82b5
fixes: []
blocked_by: []
relates: []
---
# Prune news history carried in the capture boundary snapshot


From the Phase 1 slice 7 build (2026-11-06). initial-state.json includes every journaled news observation (news_revisions, facts and opportunities reference them by foreign key), so it grows with the journal. Restrict it to the window eligibility can still use (about 26 h) plus rows still referenced by active opportunities/jobs, keeping restore consistent.
