---
id: dk-1b425fed
type: task
created: 2026-11-05
status: todo
since: 2026-11-05
area: structure
priority: P2
rank: zzzzzzt
parent:
fixes: []
blocked_by: []
relates: []
---
# Move broker/updates.py onto the shared stream_thread helper


From the Phase 1 slice 3 build (2026-11-05). broker/updates.py (the Phase 0 order-update stream) duplicates the thread, reconnect and status code now in broker/feeds/stream_thread.py. It was left alone to avoid changing Phase 0 behaviour.

**Acceptance:** updates.py uses stream_thread. A live paper check still confirms protection after the change.
