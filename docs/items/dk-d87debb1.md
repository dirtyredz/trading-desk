---
id: dk-d87debb1
type: task
created: 2026-11-06
status: todo
since: 2026-11-06
area: structure
priority: P2
rank: zzzzzzzzzzn
parent:
fixes: []
blocked_by: []
relates: []
---
# One constant for the 10-minute exit window


execution/protection.py:19 names EXIT_GRACE, but service.py:310 repeats timedelta(minutes=10) for the flat-confirmation breach; the DECISIONS entry couples the two windows. Direction: one named execution-policy constant used by both.

Source: close-exit fix review (Sol abstraction lens), 2026-11-06, main e0dcea7.
