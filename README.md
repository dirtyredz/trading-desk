# trading-desk

Python 3.12 onboarding skeleton for a paper-only news research experiment on devpc.
There is no trading runtime yet. The design rejects live mode; Claude advises and
deterministic code will control eligibility, risk and orders.

Start with [STRUCTURE.md](STRUCTURE.md), [architecture](docs/ARCHITECTURE.md),
[decisions](docs/DECISIONS.md), [gotchas](docs/GOTCHAS.md) and [roadmap](docs/ROADMAP.md).
The [approved plan](docs/plans/2026-11-02-build-plan.md) defines future implementation.

## Development

Use Python 3.12 and uv. Once dependency retrieval is authorized, run `uv lock` and
`uv sync --locked`. This onboarding was restricted to offline setup; the development
packages were unavailable locally, so no valid lock or passing Python gate is claimed.

From the repository root, the fast gate is:

```powershell
uv run ruff check
uv run ruff format --check
uv run mypy
uv run pytest
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/owner/owner-run.test.ps1
dk check
```

Set `UV_OFFLINE=1` and `UV_PYTHON_DOWNLOADS=never` for no-download verification.
Pytest defaults to fast offline unit tests only. Runtime SDKs, packaging/build,
recorded-day replay and opt-in integration checks arrive in their phases.
The global style Stop hook does not run Ruff yet; use these commands explicitly.

Secrets will come from 1Password runtime injection, never committed config, prompts
or logs. No credentials are needed for onboarding. Owner steps use the copied
`scripts/owner/` harness, resolve their own paths and log under ignored `.tmp/`.
Track work through [Docket](docs/BACKLOG.md); preserve the existing pre-push gate.
