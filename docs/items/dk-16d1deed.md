---
id: dk-16d1deed
type: task
created: 2026-11-05
status: todo
since: 2026-11-05
area: structure
priority: P2
rank: zzzzzy
parent:
fixes: []
blocked_by: []
relates: []
---
# Tidy executor intent and cancel helpers


From the first-push sign-off (2026-11-05):
- execution/service.py:178-193 still builds the entry Intent inline in enter, while exit and protect intents come from execution/exits.py. Add entry_intent(...) beside them (for example execution/intents.py, folding in exits.py).
- 'Look up by client ID, cancel if not terminal' is repeated at service.py:71-73, service.py:279-282 and partial.py:48-50. Use one cancel_live(broker, client_id) -> bool, keeping the refused-cancel tolerance from GOTCHAS.
- reconciliation.py:127 active_entry has no callers. Delete it.
- broker/alpaca.py:178-189 builds the bracket request inline in submit, while oco_request is extracted. Extract bracket_request(intent); see dk-5c23df6a.
