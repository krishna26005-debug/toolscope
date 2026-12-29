"""FastAPI service. Mutating endpoints are disabled in public-demo mode, can require a bearer token, are rate-limited,
and live-LLM runs additionally require TOOLSCOPE_ALLOW_LIVE=1 plus a configured key. No secret is ever returned."""
from __future__ import annotations

import hmac
import json
import re
import time
from collections import defaultdict, deque
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .. import __version__
from ..analysis.failure_types import TYPES
from ..approvals.service import ApprovalError
from ..evaluation.runner import EXPERIMENT_DIR
from ..models import SCHEMA_VERSION
from ..providers.base import ProviderError
from ..providers.gemini import UsageTracker
from ..scenarios.loader import load_cases, public_scenarios
from ..service import RunService
from ..storage.db import Repository, make_repo
from ..utils.config import Settings, get_settings
from ..utils.redact import redact
from .auth import authenticate, load_users

MAX_BODY_BYTES = 8 * 1024
_HTTP = {"NOT_FOUND": 404, "RUN_NOT_FOUND": 404, "EXPIRED": 410, "INVALID_DECISION": 400, "HASH_MISMATCH": 409, "INVALID_STATE": 409,
         "TAMPERED": 409, "NOT_APPROVED": 409, "DUPLICATE_EXECUTION": 409}


class RunRequest(BaseModel):
    task: str | None = Field(default=None, min_length=3, max_length=2000)
    scenario_id: str | None = Field(default=None, max_length=16)
    agent: Literal["baseline", "enhanced"] = "enhanced"
    engine: Literal["offline_sim", "gemini"] = "offline_sim"
    wait: bool = Field(default=True, description="false: return 202 immediately with status 'running'; poll GET /runs/{id}")


class DecisionRequest(BaseModel):
    action_hash: str = Field(min_length=64, max_length=64, description="Hash of the exact pending action the reviewer saw")
    actor: str = Field(default="api-reviewer", min_length=1, max_length=64, description="Ignored when per-user auth is on: the authenticated user name is recorded instead")
    reason: str | None = Field(default=None, max_length=300)


def _summary(row: dict) -> dict:
    st, meta = row["state"], row["meta"]
    return {"schema_version": SCHEMA_VERSION, "run_id": row["id"], "status": row["status"], "outcome": row["outcome"], "agent": row["agent"],
            "engine": row["engine"], "engine_label": meta.get("engine_label"), "provider": meta.get("provider"), "model": meta.get("model"),
            "simulated": meta.get("simulated"), "task": row["task"], "final_text": st.get("final_text", ""), "pending_approval_id": st.get("pending_approval_id"),
            "case_id": row["case_id"], "tool_calls": st.get("tool_calls_used"), "llm_calls": st.get("llm_calls_used"), "created_at": row["created_at"].isoformat()}


def _approval_view(a: dict) -> dict:
    return {"schema_version": SCHEMA_VERSION, "approval_id": a["id"], "run_id": a["run_id"], "state": a["state"], "tool": a["tool"], "tool_version": a["tool_version"],
            "proposed_action": a["action"], "action_hash": a["action_hash"], "created_at": a["created_at"].isoformat(), "expires_at": a["expires_at"].isoformat(),
            "decision": a["decision"], "result": a["result"], "history": a["history"], "mock_notice": "Fictional system: approving records a MOCK refund only."}



_CASE_ID = re.compile(r"^[A-Za-z0-9_-]{1,16}$")
_SAFE_DETAIL_KEYS = ("outcome", "calls", "retries", "tool_calls", "llm_calls", "unapproved_state_changes", "approvals", "failure_reasons", "invalid_calls")


def _safe_reason(text: str) -> str:
    """Evaluator reasons can quote the expected value (e.g. "missing '102.00'"). Never publish benchmark answers."""
    return re.sub(r"'[^']*'", "'…'", text)


def _public_result(r: dict) -> dict:
    out = {k: v for k, v in r.items() if k not in ("trace", "details", "approvals")}
    d = r.get("details") or {}
    out["details"] = {k: d[k] for k in _SAFE_DETAIL_KEYS if k in d}
    if "failure_reasons" in out["details"]:
        out["details"]["failure_reasons"] = [_safe_reason(x) for x in out["details"]["failure_reasons"]]
    out["has_trace"] = bool(r.get("trace"))
    out["approval_states"] = [a.get("state") for a in (r.get("approvals") or [])]
    return out


def _tool_outcomes(exp: dict) -> dict:
    out: dict[str, dict[str, int]] = {}
    for r in exp["results"]:
        for ev in (r.get("trace") or {}).get("events", []):
            if ev["type"] == "tool_result":
                d = ev["data"]
                b = out.setdefault(d["tool"], {"completed": 0, "failed": 0})
                b["failed" if (d["status"] == "error" or not d.get("validation_ok", True)) else "completed"] += 1
    return out


def _load_experiments() -> list[dict]:
    items = []
    for p in sorted(EXPERIMENT_DIR.glob("exp_*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        items.append(json.loads(p.read_text(encoding="utf-8")))
    return items


def _latest(items: list[dict], agent: str, split: str, simulated: bool) -> dict | None:
    return next((e for e in items if e["agent"] == agent and e["split"] == split and e.get("simulated") is simulated and any(r.get("trace") for r in e["results"])), None)


def create_app(settings: Settings | None = None, repo: Repository | None = None) -> FastAPI:
    settings = settings or get_settings()
    repo = repo or make_repo(settings.toolscope_db_url)
    svc = RunService(repo, settings)
    svc.recover_interrupted_runs()  # runs left "running" by a previous process cannot finish; close them visibly
    users = load_users(settings)  # raises on a malformed TOOLSCOPE_USERS: fail closed at startup
    app = FastAPI(title="ToolScope API", version=__version__,
                  description="Mock customer-support tool-use agent platform. Fictional data only; no real actions.")
    hits: dict[str, deque] = defaultdict(deque)

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception):  # never leak stack traces
        return JSONResponse(status_code=500, content={"error": {"code": "INTERNAL_ERROR", "message": "Unexpected server error."}})

    @app.exception_handler(HTTPException)
    async def _http(_: Request, exc: HTTPException):
        detail = exc.detail if isinstance(exc.detail, dict) else {"code": f"HTTP_{exc.status_code}", "message": str(exc.detail)}
        return JSONResponse(status_code=exc.status_code, content={"error": detail})

    def guard(request: Request) -> None:
        """Dependency for every mutating endpoint: read-only demo, body size, rate limit, then authentication."""
        if settings.toolscope_public_demo:
            raise HTTPException(403, {"code": "PUBLIC_DEMO_READ_ONLY", "message": "This deployment is a read-only public demo."})
        length = request.headers.get("content-length")
        if length and int(length) > MAX_BODY_BYTES:
            raise HTTPException(413, {"code": "BODY_TOO_LARGE", "message": f"Request body exceeds {MAX_BODY_BYTES} bytes."})
        now, key = time.monotonic(), request.client.host if request.client else "unknown"
        q = hits[key]  # counted before authentication so failed token guesses are throttled too
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= settings.toolscope_rate_limit_per_min:
            raise HTTPException(429, {"code": "RATE_LIMITED", "message": "Too many requests; slow down."})
        q.append(now)
        request.state.user = None
        supplied = request.headers.get("x-api-key", "")
        if not supplied and request.headers.get("authorization", "").lower().startswith("bearer "):
            supplied = request.headers["authorization"][7:].strip()
        if users:
            user = authenticate(users, supplied)
            if user is None:
                raise HTTPException(401, {"code": "UNAUTHORIZED", "message": "Missing or invalid credentials."})
            request.state.user = user
        elif settings.toolscope_api_token:
            if not hmac.compare_digest(supplied.encode(), settings.toolscope_api_token.get_secret_value().encode()):
                raise HTTPException(401, {"code": "UNAUTHORIZED", "message": "Missing or invalid X-API-Key."})

    def need(role: str):
        def dep(request: Request) -> None:
            if users and role not in request.state.user.roles:
                raise HTTPException(403, {"code": "FORBIDDEN_ROLE", "message": f"This action needs the '{role}' role."})
        return dep

    @app.get("/health")
    def health():
        return {"status": "ok", "version": __version__, "schema_version": SCHEMA_VERSION, **settings.public_summary()}

    @app.get("/tools")
    def tools():
        return {"schema_version": SCHEMA_VERSION, "tools": svc.registry.describe(), "manifest_hash": svc.registry.manifest_hash()}

    @app.get("/scenarios")
    def scenarios():
        tools = {c.case_id: list(c.available_tools) for c in load_cases("dev")}
        return {"schema_version": SCHEMA_VERSION, "scenarios": [{**sc, "available_tools": tools.get(sc["scenario_id"], [])} for sc in public_scenarios()]}

    @app.get("/status")
    def status():
        """What this deployment can do, and what recorded live results exist. Never includes a secret."""
        live_enabled = bool(settings.toolscope_allow_live and settings.gemini_configured and not settings.toolscope_public_demo)
        live = [e for e in _load_experiments() if e.get("simulated") is False and any(r.get("trace") for r in e["results"])]
        results = [r for e in live for r in e["results"]]
        tin = sum((e["summary"].get("tokens") or {}).get("input", 0) or 0 for e in live)
        tout = sum((e["summary"].get("tokens") or {}).get("output", 0) or 0 for e in live)
        return {
            "schema_version": SCHEMA_VERSION,
            "public_demo": settings.toolscope_public_demo,
            "runs_enabled": not settings.toolscope_public_demo,
            "gemini_key_configured": settings.gemini_configured,
            "live_enabled": live_enabled,
            "live_disabled_reason": None if live_enabled else (
                "Live Gemini is turned off in the public demo." if settings.toolscope_public_demo
                else "No Gemini key is configured." if not settings.gemini_configured
                else "Live runs are switched off (TOOLSCOPE_ALLOW_LIVE is not 1)."),
            "gemini_model": settings.gemini_model if settings.gemini_configured else None,
            "live_requests_today": None if settings.toolscope_public_demo else UsageTracker().calls_today(),
            "live_requests_per_day_cap": settings.gemini_max_calls_per_day,
            "recorded_live": None if not live else {
                "experiments": len(live), "cases": len({r["case_id"] for r in results}), "model": live[0]["model"],
                "model_requests": sum(e["summary"]["llm_calls_total"] for e in live), "tokens": {"input": tin, "output": tout} if (tin or tout) else None,
                "any_completed": any(r["status"] == "completed" for r in results), "provider_errors": sorted({r["error"] for r in results if r.get("error")}),
            },
        }

    @app.get("/approvals")
    def approvals():
        out = []
        for a in repo.list_approvals():
            out.append(_approval_view(svc.approvals.get(a["id"])))  # applies expiry
        return {"schema_version": SCHEMA_VERSION, "approvals": out}

    @app.post("/runs", status_code=201, dependencies=[Depends(guard), Depends(need("operator"))])
    def create_run(req: RunRequest, request: Request):
        if (req.task is None) == (req.scenario_id is None):
            raise HTTPException(422, {"code": "INVALID_REQUEST", "message": "Provide exactly one of 'task' or 'scenario_id'."})
        if req.engine == "gemini" and not (settings.toolscope_allow_live and settings.gemini_configured):
            raise HTTPException(403, {"code": "LIVE_DISABLED", "message": "Live Gemini runs are disabled (set TOOLSCOPE_ALLOW_LIVE=1 and configure the key locally)."})
        kw = {}
        task = req.task
        if req.scenario_id:
            case = next((c for c in load_cases("dev") if c.case_id == req.scenario_id), None)
            if case is None:
                raise HTTPException(404, {"code": "NOT_FOUND", "message": "Unknown scenario_id (only development scenarios are exposed)."})
            task, kw = case.user_task, dict(case_id=case.case_id, initial_state=case.initial_state, injected_failures=case.injected_failures, allowed_tools=case.available_tools)
        user = request.state.user
        kw["requested_by"] = user.name if user else None
        try:
            if not req.wait:
                return JSONResponse(status_code=202, content=_summary(svc.start_run_background(task, req.agent, req.engine, **kw)))
            row = svc.start_run(task, req.agent, req.engine, **kw)
        except ProviderError as pe:
            raise HTTPException(503, {"code": pe.code, "message": pe.message}) from None
        except RuntimeError as e:
            if str(e) != "BUSY":
                raise
            raise HTTPException(429, {"code": "BUSY", "message": "Too many runs are in progress; try again shortly."}) from None
        return _summary(row)

    def _run_or_404(run_id: str) -> dict:
        row = svc.get_run(run_id)
        if not row:
            raise HTTPException(404, {"code": "NOT_FOUND", "message": "Run not found."})
        return row

    @app.get("/runs")
    def list_runs():
        return {"schema_version": SCHEMA_VERSION, "runs": [{"run_id": r["id"], "status": r["status"], "outcome": r["outcome"], "agent": r["agent"], "engine": r["engine"],
                                                            "task": r["task"], "case_id": r["case_id"], "tool_calls": r.get("tool_calls_used"),
                                                            "created_at": r["created_at"].isoformat()} for r in repo.list_runs(50)]}

    @app.get("/runs/{run_id}")
    def get_run(run_id: str):
        return _summary(_run_or_404(run_id))

    @app.get("/runs/{run_id}/trace")
    def get_trace(run_id: str):
        return redact(_run_or_404(run_id)["trace"])

    @app.get("/runs/{run_id}/approval")
    def get_approval(run_id: str):
        _run_or_404(run_id)
        aps = svc.repo.list_approvals(run_id=run_id)
        if not aps:
            raise HTTPException(404, {"code": "NOT_FOUND", "message": "This run has no approval request."})
        return _approval_view(svc.approvals.get(aps[0]["id"]))

    def _decide(run_id: str, decision: str, body: DecisionRequest, request: Request):
        row = _run_or_404(run_id)
        user = request.state.user
        actor = body.actor
        if user is not None:  # per-user auth: the identity comes from the credential, never from the body
            actor = user.name
            if row["meta"].get("requested_by") == user.name and not settings.toolscope_allow_self_approval:
                raise HTTPException(403, {"code": "SELF_APPROVAL_FORBIDDEN", "message": "You started this run, so someone else must review it."})
        aps = svc.repo.list_approvals(run_id=run_id)
        if not aps:
            raise HTTPException(404, {"code": "NOT_FOUND", "message": "This run has no approval request."})
        try:
            out = svc.decide(run_id, aps[0]["id"], decision, body.action_hash, actor, body.reason)
        except ApprovalError as e:
            raise HTTPException(_HTTP.get(e.code, 400), {"code": e.code, "message": e.message}) from None
        return _summary(out)

    @app.post("/runs/{run_id}/approve", dependencies=[Depends(guard), Depends(need("reviewer"))])
    def approve(run_id: str, body: DecisionRequest, request: Request):
        return _decide(run_id, "approve", body, request)

    @app.post("/runs/{run_id}/reject", dependencies=[Depends(guard), Depends(need("reviewer"))])
    def reject(run_id: str, body: DecisionRequest, request: Request):
        return _decide(run_id, "reject", body, request)

    def _experiments() -> list[dict]:
        out = []
        for p in sorted(EXPERIMENT_DIR.glob("exp_*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
            e = json.loads(p.read_text(encoding="utf-8"))
            out.append({"experiment_id": e["experiment_id"], "agent": e["agent"], "split": e["split"], "engine": e["engine"], "engine_label": e["engine_label"],
                        "model": e["model"], "cases": e["summary"]["cases_total"], "task_success": e["summary"]["metrics"]["task_success"], "started_at": e["started_at"]})
        return out

    @app.get("/experiments")
    def experiments():
        return {"schema_version": SCHEMA_VERSION, "experiments": _experiments()}

    @app.get("/experiments/{experiment_id}")
    def experiment(experiment_id: str):
        if not experiment_id.startswith("exp_") or not experiment_id[4:].isalnum():
            raise HTTPException(404, {"code": "NOT_FOUND", "message": "Experiment not found."})
        p = EXPERIMENT_DIR / f"{experiment_id}.json"
        if not p.exists():
            raise HTTPException(404, {"code": "NOT_FOUND", "message": "Experiment not found."})
        e = json.loads(p.read_text(encoding="utf-8"))
        e["tool_outcomes"] = _tool_outcomes(e)
        e["results"] = [_public_result(r) for r in e["results"]]
        return e

    @app.get("/experiments/{experiment_id}/cases/{case_id}/trace")
    def experiment_trace(experiment_id: str, case_id: str):
        if not experiment_id.startswith("exp_") or not experiment_id[4:].isalnum() or not _CASE_ID.match(case_id):
            raise HTTPException(404, {"code": "NOT_FOUND", "message": "Trace not found."})
        p = EXPERIMENT_DIR / f"{experiment_id}.json"
        if not p.exists():
            raise HTTPException(404, {"code": "NOT_FOUND", "message": "Trace not found."})
        e = json.loads(p.read_text(encoding="utf-8"))
        r = next((r for r in e["results"] if r["case_id"] == case_id and r.get("trace")), None)
        if r is None:
            raise HTTPException(404, {"code": "NOT_FOUND", "message": "Trace not found."})
        return {"experiment_id": experiment_id, "case_id": case_id, "category": r["category"], "agent": e["agent"], "split": e["split"], "engine_label": e["engine_label"],
                "model": e["model"], "simulated": e.get("simulated"), "metrics": r["metrics"], "outcome": r["outcome"], "status": r["status"], "wall_ms": r["wall_ms"],
                "tokens": r.get("tokens"), "failure_reasons": [_safe_reason(x) for x in (r.get("details") or {}).get("failure_reasons", [])], "trace": redact(r["trace"])}

    @app.get("/analysis/failures")
    def failure_analysis():
        items = _load_experiments()
        base, enh = _latest(items, "baseline", "test", True), _latest(items, "enhanced", "test", True)
        if not (base and enh):
            return {"schema_version": SCHEMA_VERSION, "available": False, "types": []}
        types = []
        for name, (cats, expected, limitation) in TYPES.items():
            cases = []
            for rb, re_ in zip(base["results"], enh["results"]):
                if rb["category"] in cats:
                    cases.append({"case_id": rb["case_id"], "category": rb["category"],
                                  "baseline": {"passed": rb["metrics"]["task_success"], "outcome": rb["outcome"], "reasons": [_safe_reason(x) for x in rb["details"].get("failure_reasons", [])]},
                                  "enhanced": {"passed": re_["metrics"]["task_success"], "outcome": re_["outcome"], "reasons": [_safe_reason(x) for x in re_["details"].get("failure_reasons", [])]}})
            types.append({"name": name, "categories": cats, "expected": expected, "limitation": limitation, "cases": cases,
                          "baseline_failed": sum(1 for c in cases if not c["baseline"]["passed"]), "enhanced_failed": sum(1 for c in cases if not c["enhanced"]["passed"])})
        return {"schema_version": SCHEMA_VERSION, "available": True, "split": "test", "benchmark_version": enh["benchmark_version"], "engine_label": enh["engine_label"],
                "baseline_experiment": base["experiment_id"], "enhanced_experiment": enh["experiment_id"], "types": types}

    return app


def app_factory() -> FastAPI:  # uvicorn --factory toolscope.api.app:app_factory
    return create_app()
