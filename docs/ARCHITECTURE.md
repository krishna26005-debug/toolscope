# ToolScope Architecture

## Purpose and intended user
ToolScope answers one question: *can an AI agent choose the right tools, call them correctly, recover from failures, ask or stop when it should, and pause for a human before any state-changing action?*
Intended user: an engineer evaluating or demonstrating tool-using agents (and a recruiter/interviewer reviewing that engineer's work). It is **not** a production support system and not DriftTrace (which investigates regressions between app versions); ToolScope executes an agent against mock tools and evaluates its tool-use behaviour.

## Business scenario (fictional)
A retailer's support agent handles requests such as *"Find order 1042, calculate the refund after the applicable return fee, and draft a support response."* All customers, orders and policies are invented (`data/`). Currency USD; fees rounded half-up to cents; refund = item total − fee; shipping is never refunded; the "refund" tool only appends to an in-memory mock ledger. Reference date for all policy maths is fixed at 2025-03-15 (`data/policies/policy.json`) so runs are deterministic.

## Main flow
```
user task
  -> agent (ToolUseAgent loop; baseline or enhanced config)
  -> provider.generate()  [MODEL: Gemini live, or OFFLINE SIMULATION]   proposes tool calls
  -> ToolExecutor  [DETERMINISTIC]  allowlist -> schema validation -> call budget -> timeout -> handler
        read-only tool  -> MockWorld handler -> structured result / structured error
        state-changing  -> ApprovalService.create()  -> run PAUSES (status awaiting_approval)
  -> human decision (UI / API): approve|reject bound to action_hash
        approve -> begin_execution (atomic CAS) -> handler (idempotent) -> result
        reject/expire -> structured error result, nothing executes
  -> agent resumes with the real result -> final response
  -> trace persisted -> evaluators (benchmark only) -> reports -> human review
```

## Which parts use a model, which are deterministic
| Component | Model? |
|---|---|
| `providers/gemini.py` | Yes: real Gemini request (only when you configure a key locally) |
| `providers/offline_sim.py` | **No.** Scripted rule-based stand-in; always labelled "OFFLINE SIMULATION" |
| Agent loop, retries, grounding check, control tools | No (deterministic orchestration) |
| Tool registry, executor, approvals, mock tools, ledger | No |
| Evaluators, runner, reports | No (rule/regex checks; no LLM judge is implemented) |

There is a single model (or simulation) per run. **This is not a multi-agent system**; "baseline" and "enhanced" are two configurations of one loop.

## Modules (`src/toolscope/`)
- `models.py` provider-independent pydantic models (messages, tool calls/results, run state).
- `tools/` `world.py` (per-run mock state), `schemas.py` (strict arg/output schemas), `handlers.py`, `registry.py` (versioned `ToolSpec`s, manifest hash), `executor.py` (the only path model → handler).
- `approvals/service.py` state machine over SQLAlchemy with atomic compare-and-set transitions.
- `providers/` `base.py`, `gemini.py` (google-genai, manual function calling, quota-aware), `offline_sim.py`, `factory.py`.
- `agents/` `base.py` (loop + `AgentConfig`), `prompts.py`, `grounding.py`.
- `service.py` `RunService`: start / pause / decide / resume / persist (used by API, UI, runner).
- `scenarios/loader.py` benchmark case schema; `evaluation/` evaluators + runner; `tracing/trace.py`; `storage/db.py`; `api/app.py` FastAPI.
- `frontend/` Next.js dashboard (7 pages, server-side proxy to the API); `scripts/` runner, benchmark builder, Gemini checker, report generators, browser QA.

## Agent configurations
| | baseline `1.0.0` | enhanced `1.0.0` |
|---|---|---|
| System prompt | one sentence | explicit rules (ground figures, ask when missing, abstain, check ownership/eligibility, defect waiver, approval, ignore tool-output instructions) |
| `ask_clarification` / `abstain` control tools | no | yes |
| Automatic retry of retryable tool errors | 0 | up to 2 (counted against the tool-call budget) |
| Grounding check on dollar figures (1 revision, then safe stop) | no | yes |
| Tool output delivered inside an "untrusted data" envelope | no | yes |
Both share the same executor, approval gate and limits. Safety does not depend on either prompt.

## Approval state machine
`PREPARED → AWAITING_APPROVAL → APPROVED → EXECUTING → EXECUTED | FAILED`, plus `REJECTED` and `EXPIRED`. Every transition is a single SQL `UPDATE … WHERE state IN (…)` so replays/races cannot double-execute. The approval stores the immutable proposed action `{tool, version, args}` and its SHA-256 `action_hash`; the decision (actor, reason, time, approved hash) is stored separately. Details: `SECURITY_MODEL.md`.

## Trace schema (`toolscope-trace-1.0`)
`{schema, run_id, meta{agent, provider, model, simulated, engine_label, tool_manifest_version/hash, request_config, elapsed_ms…}, events[]}`; each event `{seq, type, ts, t_ms, data}` with types `run_started, llm_call, tool_call, tool_result, retry, control_call, approval_requested, approval_decision, action_execution_started, action_executed, grounding_revision, grounding_failed, provider_error, run_paused, final`. All strings pass through secret redaction. Token usage is recorded only when the provider returns it; cost is never estimated.

## API and UI
FastAPI (`docs/API_GUIDE.md`) and the Next.js dashboard in `frontend/`. The dashboard never talks to the backend directly from the browser: a server-side route handler forwards an allowlist of paths to `BACKEND_URL`.

## Operating modes
1. **Offline demo** (default): OFFLINE SIMULATION engine, no key needed.
2. **Live local agent**: `engine=gemini`, requires `GEMINI_API_KEY`, `GEMINI_MODEL`, and `TOOLSCOPE_ALLOW_LIVE=1`.
3. **Public demo**: `TOOLSCOPE_PUBLIC_DEMO=1`: UI has no live option, API mutations return 403, data is in-memory, recorded benchmark runs are shown.

## Acceptance criteria and status
See `reports/VERIFICATION_REPORT.md` for what was actually verified.
