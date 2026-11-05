---
id: dk-4d7a4ed2
type: task
created: 2026-11-05
status: todo
since: 2026-11-05
area: structure
priority: P2
rank: zzzzzw
parent:
fixes: []
blocked_by: []
relates: []
---
# Group src/trading_desk homes before Phase 1 lands


From the first structure review (2026-11-05, topology lens). src/trading_desk/ already has 10 children (__init__, app, cli and 7 folders), and STRUCTURE.md plans 9 more flat homes (data, strategy, watchers, gates, replay, research, triage, experiments, reporting), which would break the one-screen breadth rule.

**Direction:** before the first Phase 1 home is created, decide grouping parents, for example ingestion or signals for data/watchers/gates/triage and research for research/experiments/replay/reporting. Record it in the STRUCTURE.md Layout bullets, and move not-yet-existing homes into a 'Planned (not yet on disk)' sub-list so the enforced list matches the disk.
