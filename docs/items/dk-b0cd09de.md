---
id: dk-b0cd09de
type: task
created: 2026-11-05
status: todo
since: 2026-11-05
area: structure
priority: P1
rank: w
parent:
fixes: []
blocked_by: []
relates: []
---
# Move fill-ledger SQL from accounting/fills.py into storage


From the first-push sign-off (2026-11-05). accounting/fills.py:21,45 writes and reads the fills table with raw SQL through store.db.connection, so fill-ledger persistence lives outside storage/, the declared SQLite owner. Phase 1 reporting and experiments will build on this table and copy the reach-through.

**Direction:** add ExecutionStore.append_fill(...) and haircut_since(...), or a small storage/fill_store.py. Have record_fill and total_cost call it. accounting keeps only the delta and monotonicity logic. Do this before Phase 1 adds fill consumers.
