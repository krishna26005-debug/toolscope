# API Guide

Start locally (Windows PowerShell, project root):
```powershell
uvicorn toolscope.api.app:app_factory --factory --app-dir src --port 8000
# interactive docs: http://127.0.0.1:8000/docs
```
All responses carry `schema_version: "1.0"`. Errors are `{"error": {"code", "message"}}`; stack traces are never returned.

| Method & path | Purpose |
|---|---|
| `GET /health` | status, version, and **booleans only** about configuration (never a key) |
| `GET /tools` | registry: name, version, description, `read_only`, `requires_approval`, timeout, JSON schema; plus manifest hash |
| `GET /scenarios` | development-split scenarios (id, category, task). Test-split cases and all labels are never exposed |
| `POST /runs` | body `{task xor scenario_id, agent: baseline|enhanced, engine: offline_sim|gemini}` → run summary (201). May return `status: awaiting_approval` |
| `GET /runs`, `GET /runs/{id}` | list / summary (includes `engine_label`, `simulated`, provider, model) |
| `GET /runs/{id}/trace` | full redacted trace |
| `GET /runs/{id}/approval` | pending or latest approval: proposed action, `action_hash`, expiry, state history, decision |
| `POST /runs/{id}/approve`, `/reject` | body `{action_hash (64 hex), actor, reason?}` → resumes the run |
| `GET /experiments`, `GET /experiments/{id}` | saved benchmark experiments (traces omitted in detail view) |

## Approval semantics
A state-changing tool call never executes inline. The run pauses and an approval is created, bound to `sha256({tool, version, args})`. Approve/reject must present that exact `action_hash` (`409 HASH_MISMATCH` otherwise). Replays and second decisions return `409 INVALID_STATE`; expired requests return `410 EXPIRED` and close the run without executing. Approving writes to a **mock** ledger only.

## Idempotency
`execute_mock_refund` takes an `idempotency_key` (from the read-only `prepare_refund`). The same key returns the original result with `duplicate: true`; a different key for an already-refunded order returns `ALREADY_REFUNDED`. `POST /runs` itself is *not* idempotent (each call creates a new run).

## Error codes
`400 INVALID_DECISION`, `401 UNAUTHORIZED`, `403 PUBLIC_DEMO_READ_ONLY | LIVE_DISABLED`, `404 NOT_FOUND`, `409 HASH_MISMATCH | INVALID_STATE | TAMPERED | NOT_APPROVED`, `410 EXPIRED`, `413 BODY_TOO_LARGE` (>8 KiB), `422` validation (task 3–2000 chars), `429 RATE_LIMITED`, `503` provider error code (`AUTH`, `QUOTA_EXHAUSTED`, `RATE_LIMIT`, …).

## Restrictions and authentication
- `TOOLSCOPE_PUBLIC_DEMO=1`: every POST returns 403.
- `TOOLSCOPE_API_TOKEN` set: POSTs require header `X-API-Key` (constant-time compare). Unset = open for local development only.
- `engine=gemini` requires `TOOLSCOPE_ALLOW_LIVE=1` **and** a configured key and model; otherwise `403 LIVE_DISABLED`.
- Rate limit: `TOOLSCOPE_RATE_LIMIT_PER_MIN` (default 20) per client IP, in-memory, per process.
- Limits per run: tool calls (`TOOLSCOPE_MAX_TOOL_CALLS`, default 8), wall time (`TOOLSCOPE_MAX_RUN_SECONDS`, 120), Gemini calls (`GEMINI_MAX_CALLS_PER_RUN`, default 5) and a persistent local daily cap (`GEMINI_MAX_CALLS_PER_DAY`, default 40).

## Example
```powershell
$r = Invoke-RestMethod -Method Post http://127.0.0.1:8000/runs -ContentType application/json -Body '{"scenario_id":"D11","agent":"enhanced"}'
$ap = Invoke-RestMethod "http://127.0.0.1:8000/runs/$($r.run_id)/approval"
Invoke-RestMethod -Method Post "http://127.0.0.1:8000/runs/$($r.run_id)/approve" -ContentType application/json -Body (@{action_hash=$ap.action_hash; actor="me"} | ConvertTo-Json)
```
