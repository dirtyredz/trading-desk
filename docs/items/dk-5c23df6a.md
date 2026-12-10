---
id: dk-5c23df6a
type: task
created: 2026-11-05
status: dropped
since: 2026-12-10
area: structure
priority: P2
rank: zzzzzn
parent:
fixes: []
blocked_by: []
relates: []
---
# Move BoundedSession transport into broker/throttle.py


From the first structure review (2026-11-05, componentization lens). broker/alpaca.py:44-95 holds the BoundedSession HTTP transport and the bounded() private-hook patching, while broker/throttle.py already owns the request budget and retry timing, so the transport is split across two files. diagnostic_event (event authority policy) and translate (SDK mapping) also sit in the adapter.

**Direction:** move BoundedSession and bounded() into broker/throttle.py (or broker/transport.py). Split diagnostic_event and the translate mappers into broker/news.py and broker/translate.py when the next data feed lands.
