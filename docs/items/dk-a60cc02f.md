---
id: dk-a60cc02f
type: task
created: 2026-11-05
status: todo
since: 2026-11-05
area: structure
priority: P3
rank: n
parent:
fixes: []
blocked_by: []
relates: []
---
# Split tests/unit and scripts/owner by responsibility as they grow


From the first structure review (2026-11-05, topology lens). tests/unit/ has 13 Python files and scripts/owner/ has 15 .ps1 files, both at or past the ~12-file fan-out cap. The owner-run and vault-launcher harness files are copied by design.

**Direction:** as they grow, group tests (for example tests/unit/execution/ and tests/unit/broker/). Consider a subfolder for the desk command wrappers, leaving the harness flat and unchanged.
