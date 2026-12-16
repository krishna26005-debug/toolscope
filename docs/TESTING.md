# Testing

Run everything (no API key, no network, zero Gemini quota):
```powershell
pip install -r requirements-dev.txt
python -m pytest
```
**Result of the last full run (2026-12-16, Windows 11, Python 3.11.9): 141 backend tests passed, 0 failed. Dashboard: 10 unit tests (`npm test` in `frontend/`) and 49 browser checks (`python scripts/qa_frontend.py`, offline mode only, no Gemini calls).**

| File | Tests | Covers |
|---|---|---|
| `test_tools.py` | 26 | valid/invalid args, unknown tools, call limit, decimal-safe refunds (incl. half-up edge cases), simulated timeouts/errors, incomplete output, real handler timeout, exception sanitising, read-only dry run, masking |
| `test_approvals.py` | 10 | blocked before approval, execute-once, reject, modified params, tampering, expiry (before decision and before execution), duplicate decisions |
| `test_runflow.py` | 9 | pause → approve → resume → one ledger entry; reject; wrong hash; expiry closes run; idempotent replay; duplicate on already-refunded order; headline scenario |
| `test_agents.py` | 18 | executor mediation, unknown tool from model, retries (enhanced vs baseline), provider failure safe stop, runaway limits, empty response, grounding revision/fail, control tools, untrusted envelope, parallel calls vs approval |
| `test_gemini_provider.py` | 21 | **mocked client**: function-call parsing, usage, history conversion, thought-signature round trip, error classification, quota not retried, rate-limit backoff, daily cap, unconfigured, public-demo block |
| `test_benchmark.py` | 23 | unique ids, dev/test separation, categories, manifest hashes, label isolation (spy), state reset, independent refund recomputation, metric maths, skipped/failed accounting, invariants |
| `test_security.py` | 17 | redaction, settings never expose keys, repo contains no key patterns, no network/shell in tools, injection-obeying model still blocked, arbitrary tool names |
| `test_api.py` | 11 | health, listings, run/trace/approval flow, validation, no label leaks, live disabled, public read-only, token, rate-limit, body size |

## What the tests do not prove
- No test exercised a **live Gemini request**; adapter behaviour against the real API is unverified until you run `python scripts/check_gemini.py --smoke`.
- The dashboard is covered by 10 unit tests and a browser script (`scripts/qa_frontend.py`) that checks pages render, values match the API, and the approval flow works; neither judges visual design.
- Security tests are examples, not proof of security.

## Manual / script verification commands
```powershell
python scripts/run_benchmark.py --agent baseline --split test
python scripts/run_benchmark.py --agent enhanced --split test
python scripts/make_reports.py
python scripts/run_ablation.py
python scripts/check_gemini.py            # needs your key; prints no secret
```
Actual outputs of the end-to-end verification are recorded in `reports/VERIFICATION_REPORT.md`.
