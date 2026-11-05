---
id: dk-0ce2d1af
type: task
created: 2026-11-05
status: todo
since: 2026-11-05
area: structure
priority: P2
rank: zzzzzt
parent:
fixes: []
blocked_by: []
relates: []
---
# Replace Executor.view side channel with an immutable snapshot()


From the first structure review (2026-11-05, abstraction lens). Executor.view is a public mutable tuple of latest-refresh state, read by ProtectionWatch and await_flat in runtime/paper_check.py. It depends on call order and is stale unless a refresh just ran. enter() also calls broker.account() right after refresh() already fetched it.

**Direction:** expose executor.snapshot() returning an immutable value with the account, positions and orders. Have enter use it.
