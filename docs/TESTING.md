# Testing

Run everything (no API key, no network, zero Gemini quota):
```powershell
pip install -r requirements-dev.txt
python -m pytest
```
**Result of the last full run (2026-12-29, Windows 11, Python 3.11.9): 201 backend tests passed, 0 failed, 6 skipped (`test_postgres.py`, needs a database). The same 6 passed against a real Postgres 16 container (including 6 concurrent approvals recording one refund and the Alembic migrations in a throwaway schema). Dashboard: 16 unit tests (`npm test` in `frontend/`) and 49 browser checks (`python scripts/qa_frontend.py`, offline mode only, no Gemini calls).**

| File | Tests | Covers |
|---|---|---|
| `test_tools.py` | 26 | valid/invalid args, unknown tools, call limit, decimal-safe refunds (incl. half-up edge cases), simulated timeouts/errors, incomplete output, real handler timeout, exception sanitising, read-only dry run, masking |
| `test_approvals.py` | 10 | blocked before approval, execute-once, reject, modified params, tampering, expiry (before decision and before execution), duplicate decisions |
| `test_runflow.py` | 9 | pause → approve → resume → one ledger entry; reject; wrong hash; expiry closes run; idempotent replay; duplicate on already-refunded order; headline scenario |
| `test_agents.py` | 18 | executor mediation, unknown tool from model, retries (enhanced vs baseline), provider failure safe stop, runaway limits, empty response, grounding revision/fail, control tools, untrusted envelope, parallel calls vs approval |
| `test_gemini_provider.py` | 21 | **mocked client**: function-call parsing, usage, history conversion, thought-signature round trip, error classification, quota not retried, rate-limit backoff, daily cap, unconfigured, public-demo block |
| `test_benchmark.py` | 23 | unique ids, dev/test separation, categories, manifest hashes, label isolation (spy), state reset, independent refund recomputation, metric maths, skipped/failed accounting, invariants |
| `test_security.py` | 17 | redaction, settings never expose keys, repo contains no key patterns, no network/shell in tools, injection-obeying model still blocked, arbitrary tool names |
| `test_v11.py` | 20 | agent 1.0.0 prompt frozen and 1.1.0 differs only in rule 4, evaluator 1.0/1.1 phrase rules, validation split labels recomputed from fixtures and policy, post-hoc rescore |
| `test_auth_async.py` | 17 | per-user tokens and roles, actor from credential, no self-approval, bad config stops startup, background runs (202, approval, failure record, BUSY, live still gated) |
| `test_migrations.py` | 3 | Alembic: upgrade creates exactly the model schema (no drift), downgrade/upgrade round trip, an app-created database can be stamped without touching data (SQLite only) |
| `test_aggregate_runs.py` | 4 | variance tool: flaky cases, infrastructure errors not counted as failures, batches joined, mixed configurations refused |
| `test_postgres.py` | 6 | real Postgres: round trip, approval executes once, 6 concurrent approvals, background run, Alembic migrations with a no-drift check (skipped without `TOOLSCOPE_TEST_POSTGRES_URL`) |
| `test_api.py` | 17 | health, listings, run/trace/approval flow, validation, no label leaks, live disabled, public read-only, token, rate-limit, body size |

## What the tests do not prove
- Unit tests use a mocked Gemini client. Real Gemini behaviour was observed only through the manually run live experiments in `reports/LIVE_RESULTS.md`, not by an automated test.
- The dashboard is covered by 16 unit tests and a browser script (`scripts/qa_frontend.py`) that checks pages render, values match the API, and the approval flow works; neither judges visual design.
- Security tests are examples, not proof of security.

## Manual / script verification commands
```powershell
python scripts/run_benchmark.py --agent baseline --split test
python scripts/run_benchmark.py --agent enhanced --split test
python scripts/make_reports.py
python scripts/run_ablation.py
python scripts/check_gemini.py            # needs your key; prints no secret
```
Benchmark and live outputs are saved under `reports/experiments/`.
