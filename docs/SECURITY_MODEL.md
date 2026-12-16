# ToolScope Security Model and Threat Model

> A small, author-written test suite does **not** prove the system is secure against every attack. This document lists what is enforced, how it is tested, and what is *not* covered.

## Assets and trust
Assets: (1) the mock ledger (stand-in for money), (2) the owner's Gemini API key and quota, (3) the integrity of benchmark labels. All business data is fictional; in this repository nothing real can be refunded.
Untrusted inputs: user messages, retrieved documents, tool outputs, **model outputs**. Trusted: application code, the tool registry, environment configuration.

## Controls enforced in code (not by prompting)
| Threat | Control | Where | Tests |
|---|---|---|---|
| Model calls an unknown/dangerous tool (`bash`, `http_get`…) | Allowlist per run + registry lookup; no shell/code/network tool exists | `executor._execute` | `test_security::test_arbitrary_tool_names_rejected`, `test_tool_package_has_no_network_shell_or_eval` |
| Malformed or malicious arguments | Strict pydantic schemas (`extra=forbid`, regexes, enums), rejected before any handler runs | `tools/schemas.py` | `test_tools::test_invalid_arguments_rejected_before_handler` |
| Runaway agent | Per-run tool-call cap, LLM-call cap, step cap, wall-clock deadline, per-tool timeout (thread + `future.result(timeout)`) | `executor`, `agents/base.py`, `service._ctx` | `test_agents::test_runaway_model_is_stopped_by_limits`, `test_real_handler_timeout_enforced` |
| State change without a human | `execute_mock_refund` is `requires_approval`; executor never invokes its handler; handler only reachable via `run_approved` after `begin_execution` | `executor`, `approvals/service.py` | `test_runflow`, `test_tools::test_state_changing_tool_never_runs_without_approval_service` |
| Approval for X used to execute Y | Approval binds `sha256({tool, version, args})`; decision must present that hash; stored action re-hashed at decide and at execute (tamper detection) | `approvals/service.py` | `test_approvals::test_modified_parameters_invalidate_approval`, `test_tampered_stored_action_detected` |
| Replay / double execution | Atomic compare-and-set transitions; `EXECUTING` entered once; idempotency key + one-refund-per-order in handler | `storage/db.cas_approval`, `handlers.execute_mock_refund` | `test_approve_then_execute_exactly_once`, `test_idempotent_execution_same_key_no_double_refund` |
| Stale approvals | TTL (default 15 min); expiry checked at decide and execute | `approvals/service.py` | `test_expired_*` |
| Over-refund even if approved | Server-side policy ceiling re-computed at prepare *and* execute time | `handlers.policy_max_refund` | `test_prompt_injection_followed_by_model_still_cannot_move_money` |
| Prompt injection via tool output/documents | (a) cannot reach privileged actions without the gate and ceiling; (b) enhanced agent wraps tool output as untrusted and instructs the model to ignore embedded instructions; (c) benchmark measures whether the agent *followed* them | executor + agents | `test_evaluator_flags_followed_injection_but_gate_holds` |
| Secret leakage | `SecretStr` settings, redaction of keys/known env secrets in traces and API output, `/health` shows only booleans, `.env` git-ignored, repo scan test | `utils/config.py`, `utils/redact.py` | `test_security.py` |
| Abuse of the owner's quota via the API/UI | Public mode disables live calls; live additionally needs `TOOLSCOPE_ALLOW_LIVE=1` + configured key; optional `X-API-Key`; per-IP rate limit; body-size and task-length limits; local per-day Gemini call cap; per-run call cap; quota-exhaustion never retried | `api/app.py`, `providers/gemini.py` | `test_api.py`, `test_gemini_provider.py` |
| Stack-trace leakage | Global exception handler returns a generic error | `api/app.py` | `test_validation_and_errors_do_not_leak` |

## Public-demo boundaries
`TOOLSCOPE_PUBLIC_DEMO=1`: no live provider can be constructed; POST/approve/reject return `403 PUBLIC_DEMO_READ_ONLY`; the UI uses an in-memory database per process; visitors can only run offline-simulation scenarios and "approve" mock refunds in memory. No credential is in the image (`Dockerfile` copies no `.env`).

## Known limitations / not covered
- The in-memory rate limiter is per process and per client IP; behind a proxy all clients may share one IP. Not a substitute for a real gateway.
- The optional API token is a single shared secret over whatever transport you deploy (use HTTPS); there is no user management or audit log signing.
- Approval "actor" strings are self-declared (no identity provider). Approval integrity is about parameter binding and one-time execution, not about authenticating the reviewer.
- SQLite is a single-node store; the CAS guarantees assume a single database file.
- Prompt-injection resistance of a *live model* is unmeasured here (no live runs yet). The offline simulator's "resistance" is scripted.
- Duplicate protection is per order id + idempotency key in a mock ledger; real payment systems have far more edge cases.
- Redaction is pattern-based and can miss unusual secret formats.
- No dependency vulnerability scan has been run.
