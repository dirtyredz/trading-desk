---
id: dk-a713cee2
type: task
created: 2026-11-06
status: todo
since: 2026-11-06
area: structure
priority: P2
rank: zzzzzzzzz
parent:
fixes: []
blocked_by: []
relates: []
---
# Route BlobStore raw-payload hashing through contracts/content


storage/ingestion/blob_store.py:28,49 hashes raw payloads with hashlib directly instead of contracts/content.content_hash, while STRUCTURE.md calls content.py the one content-identity implementation and news.py creates raw_hash through content_hash. Direction: BlobStore.put/get call content_hash(data).

Source: Phase 1 structure sign-off review, 2026-11-06 (main 782b67b).
