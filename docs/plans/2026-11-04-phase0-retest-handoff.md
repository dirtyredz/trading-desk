# Hand-off: Phase 0 live paper retest (2026-11-04)

Status: closed 2026-11-05. Phase 0 (dk-10d5bdfe) closed after a clean live Visa paper check; evidence record is in the item.

## Where things stand

- Alpaca paper account **(redacted)** is bound. Its UUID is in `config/paper.toml` (commit 16a2c57). The
  balance was chosen by the owner; sizing still uses the configured $25k (`execution/service.py`).
- The connectivity check passed: identity, clock/calendar, IEX quote and news REST reads.
- Credentials: 1Password item "Alpaca Paper" in vault "Trading", with fields `api-key` and `secret-key`.
  Always pass `-EnvFile config/paper.env.example`, which holds only `op://` references. Don't create
  or touch `.env`, because the injection guard blocks it. The owner must approve each 1Password prompt
  within about 60 s.
- The account is **flat**. The desk **kill switch is SET** and must be reset before testing.
- The repo has **no git remote**, so all of today's commits are local only. The structure review gate
  runs at the first push.

## Fixes merged to local main today

All are proven by unit tests only (147 pass). None is proven against the live paper account yet.

| Commit | Fix |
|---|---|
| 96c6345 | `paper-check` discovers and prints the account UUID when the config is empty, and still fails closed |
| a94fab9 | 2 s clock-skew tolerance on quotes. This PC runs about 0.75 s behind. Quote denials now name age and bid/ask |
| 83a7c28 | `held` bracket stop legs count as protection. `reduce()` survives a refused OCO-sibling cancel. Broker errors are readable |
| dcc93ba | A retry of the same news ID reuses the stored event |
| fb9c2e8 | A partial entry fill is re-protected with an OCO sized to the filled qty. Polling is budgeted, with 429 backoff |

## Incidents (evidence in ignored `.tmp/`)

- **AMGN** (`.tmp/incident-amgn-20261104/`): the bracket filled. The held stop was misread
  as missing, so the desk cancelled the legs and crashed before exiting. The position was later
  flattened with `Invoke-Close.ps1`.
- **AMD** (`.tmp/incident-amd-20261104/`): partial fill. The 5 s protection
  deadline stripped the legs, and the desk sold the filled shares. Separately, polling hit HTTP 429.
- Also seen: stale or wide IEX quotes (AMD 47 s old; AMGN 6% wide; ANET 8% wide).

## Next steps (owner present for 1Password prompts, ideally about 8:45 CST at the open)

1. Run `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/owner/Reset-KillSwitch.ps1 -EnvFile config/paper.env.example`.
2. Find candidates with the ignored helper scripts, run as
   `op run --env-file config/paper.env.example -- uv run --locked --offline python -I .tmp/<script>.py`:
   - `list_news.py`: recent universe headlines.
   - `quote.py`: IEX quotes. Edit the symbol list first.
   - `orders.py` and `legs.py`: broker orders, legs and positions.

   Recreate any that are missing; they are short read-only scripts. Pick a bullish article with hard
   numbers (analyst, earnings or guidance), more than 15 minutes and less than 24 hours old, on a
   stock whose IEX quote is tight and fresh. Explain the choice plainly to the owner, who is not a
   trader.
3. Run `scripts/owner/Test-PaperBroker.ps1 -EnvFile config/paper.env.example -Submit -Symbol X -NewsId N -Category C -ConfirmNumeric`
   in the background and watch its output. It now exits by itself once protection is confirmed
   (or the entry expires unfilled), printing the protected qty, average price, stop and take-profit.
4. After the fill, use `legs.py` to confirm protection stayed live: the bracket legs, or the OCO after
   a partial fill. On any failure, snapshot `state/desk.sqlite3` and the run log first, then diagnose.
5. On success the check has already exited with protection left at the broker. Run
   `Invoke-Close.ps1` (it waits up to 30 s for the sell to fill), confirm the account is
   flat, and close dk-10d5bdfe with an evidence record: SHA, symptom, before and after, and the live
   result.

## Open owner decisions

- **dk-3d621afa (P1):** IEX free data is too thin or stale. Options are a paid consolidated (SIP)
  feed, raising `quote_seconds` (max 30), or a spread guard.
- **dk-29a8a33c:** a max bid/ask spread guard. The entry limit is the IEX ask and the stop is 2%
  below it.
- **GitHub remote:** create a private repo and make the first push, which runs the structure review.
- **Offered but not done:** a DECISIONS.md kill rule for an unproven AI edge (stop if the AI-driven
  trades don't beat the baselines after Phase 4).
- **Recommendation given:** keep Alpaca's MCP server out of the desk. It would hold order-capable keys
  and bypass the executor. It is fine only as a separate research tool on a separate paper account.
