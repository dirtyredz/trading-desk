# Roadmap

Source: [approved plan §3](plans/2026-11-02-build-plan.md#3-sequence).
Phase 0 is complete (live paper evidence, 2026-11-05). Phase 1 slices 1-8 are delivered offline per the
[Phase 1 plan](plans/2026-11-05-phase1-plan.md).

| Phase | Status / Docket | Exit criterion |
|---|---|---|
| 0 — Skeleton and deterministic paper execution | Done 2026-11-05 (live paper check and re-check). [dk-10d5bdfe](items/dk-10d5bdfe.md) | Verified paper identity, durable limits/ledger/intents, restart reconciliation, protected fills and safe recovery; no Anthropic dependency |
| 1 — Watchers, gates, recording/replay | Implementation slices 1-8 delivered offline; owner market-day recording/replay acceptance pending. [dk-b8ed82b5](items/dk-b8ed82b5.md) | Backfill/revisions and deadlines survive restart; stale events cannot enter; recorded-day replay and latency reporting |
| 2 — Haiku triage and audited infrastructure | Planned. [dk-ec35f683](items/dk-ec35f683.md) | Bypasses pass; held-out recall ≥95% with uncertainty; every model call audited; no ambient tools/subscription fallback |
| 3 — Gatherer, analyst and veto judge | Planned. [dk-3419dbd0](items/dk-3419dbd0.md) | Traceable shadow chain; schema/provenance and injection boundaries; executor repeats checks |
| 4 — Controls, accounting and frozen paper epoch | Planned. [dk-d5e254ef](items/dk-d5e254ef.md) | Every opportunity reaches independent books; complete costs/equity reconcile; active immutable manifest required for forward paper activation |
| 5 — Nightly review and burn-in | Planned. [dk-af1986b1](items/dk-af1986b1.md) | Five consecutive reconciled/audited paper sessions, restart/restore drills, immutable nightly proposals; then six-month forward observation |

Phases depend on their predecessor.
Owner decisions from plan §7 are separate Docket items, with proposed defaults rather
than invented approvals. Phase 4 must add `docs/EXPERIMENT.md`; phase 0 operations must
add `docs/RUNBOOK.md` as the actual commands become available.

Optional tiny-live phase 6 is outside this roadmap and requires separate owner approval;
the current design rejects live mode. Multi-session burn-in, external compatibility and
paid recall evaluation are not fast-gate checks.

_Living doc — refresh with /project-docs when it drifts._
