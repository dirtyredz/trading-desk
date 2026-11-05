---
id: dk-3d621afa
type: task
created: 2026-11-04
status: todo
since: 2026-11-04
area: runtime
priority: P1
rank: t
parent:
fixes: []
blocked_by: []
relates: [dk-29a8a33c]
---
# Decide market-data feed: IEX quotes too thin/stale for entry checks

2026-11-04 paper execution tests: IEX (free feed) quotes were repeatedly wide and/or stale. ETN 353.00/358.26 (1.5%); AMGN 453.04/480.00 (6%); ANET 172.05/186.50 (8%, 36s old); AMD entry denied at 13:06 CST with quote age 47.57s > quote_seconds 10 (bid 479.83 ask 484.67). Entry limit = IEX ask and stop = 2% below it, so IEX artifacts distort fills and stops. Options: paid SIP/consolidated feed (Alpaca Algo Trader Plus), raise quote_seconds (max 30), or a spread guard (dk-29a8a33c). Owner decision; settle before Phase 4 freezes limits.
