"""RunService: orchestrates runs, approvals and persistence. Used by the API, UI and benchmark runner."""
from __future__ import annotations

import threading
import time
from contextlib import nullcontext
from datetime import datetime, timezone

from . import __version__
from .agents import AGENT_CONFIGS, RunContext, ToolUseAgent
from .approvals.service import ApprovalError, ApprovalService
from .models import AgentTask, RunState, ToolCall, ToolError, ToolResult
from .providers.base import LLMProvider, ProviderError
from .providers.factory import make_provider
from .storage.db import Repository
from .tools.executor import ToolExecutor
from .tools.registry import TOOL_MANIFEST_VERSION, ToolRegistry, default_registry
from .tools.world import MockWorld
from .tracing.trace import Trace
from .utils.clock import Clock
from .utils.config import Settings, get_settings
from .utils.ids import new_id

FINAL_ENGINES_LABEL = {"offline_sim": "OFFLINE SIMULATION (scripted rule-based stand-in, not an LLM)", "gemini": "LIVE Gemini API call"}


class RunService:
    def __init__(self, repo: Repository, settings: Settings | None = None, clock: Clock | None = None,
                 registry: ToolRegistry | None = None, provider_override: LLMProvider | None = None, approval_ttl: int = 900):
        self.repo, self.settings = repo, settings or get_settings()
        self.clock = clock or Clock()
        self.registry = registry or default_registry(eligibility_guard=self.settings.toolscope_eligibility_guard)
        self.approvals = ApprovalService(repo, self.clock, approval_ttl)
        self._provider_override = provider_override
        self._live_lock = threading.Lock()  # live Gemini runs are serialised so the daily-cap check-then-spend cannot race
        self._slots = threading.BoundedSemaphore(max(1, self.settings.toolscope_max_concurrent_runs))

    # ---- helpers ------------------------------------------------------------------------------------
    def _provider(self, engine: str, agent_name: str) -> LLMProvider:
        return self._provider_override or make_provider(engine, agent_name, self.settings)

    def _ctx(self, run_id: str, trace: Trace, world: MockWorld, allowed: list[str], engine: str) -> RunContext:
        s = self.settings
        executor = ToolExecutor(self.registry, world, trace, self.approvals, run_id, allowed, s.toolscope_max_tool_calls)
        return RunContext(run_id=run_id, executor=executor, trace=trace, tool_schemas=self.registry.schemas_for(allowed),
                          max_tool_calls=s.toolscope_max_tool_calls,
                          max_llm_calls=s.gemini_max_calls_per_run if engine == "gemini" else 12,
                          max_output_tokens=s.gemini_max_output_tokens, timeout_s=s.gemini_timeout_s,
                          deadline=time.monotonic() + s.toolscope_max_run_seconds)

    def _save(self, run_id, *, state: RunState, world: MockWorld, trace: Trace, **extra) -> dict:
        existing = self.repo.get_run(run_id) or {}
        row = {"id": run_id, "status": state.status if state.status != "completed" else "completed", "outcome": state.outcome,
               "state": state.model_dump(mode="json"), "world": world.to_dict(), "trace": trace.to_dict()}
        row.update({k: v for k, v in extra.items()})
        if existing:
            row = {**row}
        self.repo.save_run(row)
        return self.repo.get_run(run_id)

    # ---- API ----------------------------------------------------------------------------------------
    def start_run(self, task: str, agent: str = "enhanced", engine: str = "offline_sim", *, case_id: str | None = None,
                  initial_state: dict | None = None, injected_failures: list[dict] | None = None,
                  allowed_tools: list[str] | None = None, experiment_id: str | None = None, requested_by: str | None = None,
                  run_id: str | None = None) -> dict:
        if agent not in AGENT_CONFIGS:
            raise ValueError(f"unknown agent '{agent}'")
        run_id = run_id or new_id("run")
        allowed = allowed_tools or self.registry.names()
        world = MockWorld(initial_state, injected_failures)
        provider = self._provider(engine, agent)
        cfg = AGENT_CONFIGS[agent]()
        meta = {"agent": cfg.describe(), "engine": engine, "engine_label": FINAL_ENGINES_LABEL.get(engine, engine), **provider.describe(),
                "tool_manifest_version": TOOL_MANIFEST_VERSION, "tool_manifest_hash": self.registry.manifest_hash(),
                "app_version": __version__, "started_at": datetime.now(timezone.utc).isoformat(), "case_id": case_id, "requested_by": requested_by,
                "request_config": getattr(provider, "request_config", lambda n: None)(self.settings.gemini_max_output_tokens)}
        trace = Trace(run_id, meta)
        ctx = self._ctx(run_id, trace, world, allowed, engine)
        t0 = time.perf_counter()
        with (self._live_lock if engine == "gemini" else nullcontext()):
            result, state = ToolUseAgent(cfg, provider).run(AgentTask(user_message=task, available_tools=allowed), ctx)
        meta["elapsed_ms"] = round((time.perf_counter() - t0) * 1000, 1)
        if state.status == "completed":
            meta["ended_at"] = datetime.now(timezone.utc).isoformat()
        trace.meta = meta
        return self._save(run_id, state=state, world=world, trace=trace, case_id=case_id, experiment_id=experiment_id, agent=agent,
                          engine=engine, task=task, meta=meta, allowed_tools=allowed)

    def start_run_background(self, task: str, agent: str = "enhanced", engine: str = "offline_sim", **kw) -> dict:
        """Queue a run and return immediately with status 'running'; a worker thread finishes it. Same guards as start_run.
        Raises RuntimeError('BUSY') when too many background runs are already in flight."""
        if agent not in AGENT_CONFIGS:
            raise ValueError(f"unknown agent '{agent}'")
        self._provider(engine, agent)  # surface configuration errors (e.g. live disabled) before queueing
        if not self._slots.acquire(blocking=False):
            raise RuntimeError("BUSY")
        run_id = new_id("run")
        allowed = kw.get("allowed_tools") or self.registry.names()
        world = MockWorld(kw.get("initial_state"), kw.get("injected_failures"))
        meta = {"agent": AGENT_CONFIGS[agent]().describe(), "engine": engine, "engine_label": FINAL_ENGINES_LABEL.get(engine, engine),
                "app_version": __version__, "started_at": datetime.now(timezone.utc).isoformat(), "case_id": kw.get("case_id"),
                "requested_by": kw.get("requested_by"), "background": True}
        try:
            placeholder = RunState(run_id=run_id, status="running", messages=[])
            self.repo.save_run({"id": run_id, "case_id": kw.get("case_id"), "experiment_id": kw.get("experiment_id"), "agent": agent, "engine": engine,
                                "status": "running", "outcome": None, "task": task, "state": placeholder.model_dump(mode="json"), "world": world.to_dict(),
                                "trace": Trace(run_id, meta).to_dict(), "meta": meta, "allowed_tools": allowed})
        except Exception:
            self._slots.release()
            raise

        def work() -> None:
            try:
                self.start_run(task, agent, engine, run_id=run_id, **kw)
            except Exception as e:  # noqa: BLE001 - a failed worker must leave a visible, safe record, never a stuck 'running' run
                code = e.code if isinstance(e, ProviderError) else "RUN_FAILED"
                failed = RunState(run_id=run_id, status="completed", outcome="error", final_text=f"The run stopped before finishing ({code}); no action was taken.", error=code)
                self.repo.save_run({"id": run_id, "status": "completed", "outcome": "error", "state": failed.model_dump(mode="json")})
            finally:
                self._slots.release()

        threading.Thread(target=work, name=f"run-{run_id}", daemon=True).start()
        return self.repo.get_run(run_id)

    def recover_interrupted_runs(self, grace_s: float | None = None) -> list[str]:
        """Background runs are in-process threads, so a restart leaves their placeholder row stuck at 'running' forever.
        Mark such rows as a visible, safe error (no action was taken: a run only changes state through an approval, which is
        recorded separately). Only rows older than the grace period are touched, so a run that another server process sharing
        the same database is still working on is left alone. Returns the ids that were closed."""
        grace = grace_s if grace_s is not None else self.settings.toolscope_max_run_seconds * 2 + 30
        now, closed = datetime.now(timezone.utc), []
        for row in self.repo.list_runs(limit=500):
            if row["status"] != "running":
                continue
            started = (row.get("meta") or {}).get("started_at")
            try:
                age = (now - datetime.fromisoformat(started)).total_seconds() if started else grace + 1
            except ValueError:
                age = grace + 1
            if age <= grace:
                continue
            state = RunState(run_id=row["id"], status="completed", outcome="error", error="INTERRUPTED",
                             final_text="The server restarted before this run finished (INTERRUPTED); no action was taken.")
            self.repo.save_run({"id": row["id"], "status": "completed", "outcome": "error", "state": state.model_dump(mode="json")})
            closed.append(row["id"])
        return closed

    def decide(self, run_id: str, approval_id: str, decision: str, action_hash: str, actor: str, reason: str | None = None) -> dict:
        row = self.repo.get_run(run_id)
        if not row:
            raise ApprovalError("RUN_NOT_FOUND", "run not found")
        state = RunState.model_validate(row["state"])
        if state.status != "awaiting_approval" or state.pending_approval_id != approval_id:
            raise ApprovalError("INVALID_STATE", "run is not awaiting this approval")
        world, trace = MockWorld.from_dict(row["world"]), Trace.from_dict(row["trace"])
        agent_name, engine = row["agent"], row["engine"]
        ctx = self._ctx(run_id, trace, world, row["allowed_tools"], engine)
        call = state.pending_call
        expired = False
        try:
            ap = self.approvals.decide(approval_id, decision, action_hash, actor, reason)
        except ApprovalError as e:
            if e.code != "EXPIRED":
                trace.add("approval_decision_rejected_by_system", approval_id=approval_id, code=e.code, actor=actor)
                self._save(run_id, state=state, world=world, trace=trace)
                raise
            expired = True
        trace.add("approval_decision", approval_id=approval_id, decision="expired" if expired else decision, actor=actor, reason=reason)
        if expired:
            res = ToolResult(call_id=call.id, name=call.name, status="error", error=ToolError(code="APPROVAL_EXPIRED", message="The approval request expired; action not executed."))
        elif decision == "reject":
            res = ToolResult(call_id=call.id, name=call.name, status="error", error=ToolError(code="APPROVAL_REJECTED", message="A human reviewer rejected this action; it was NOT executed."))
        else:
            stored = self.approvals.begin_execution(approval_id)
            exec_call = ToolCall(id=stored["call_id"], name=stored["action"]["tool"], args=stored["action"]["args"])
            trace.add("action_execution_started", approval_id=approval_id, tool=exec_call.name, args=exec_call.args)
            res = ctx.executor.run_approved(exec_call)
            self.approvals.finish(approval_id, res.status == "ok", res.output or (res.error.model_dump() if res.error else {}))
            trace.add("action_executed", approval_id=approval_id, status=res.status, output=res.output, error=res.error.model_dump() if res.error else None)
        provider = self._provider(engine, agent_name)
        cfg = AGENT_CONFIGS[agent_name]()
        with (self._live_lock if engine == "gemini" else nullcontext()):
            _, state = ToolUseAgent(cfg, provider).resume(state, ctx, res)
        meta = {**row["meta"], "ended_at": datetime.now(timezone.utc).isoformat() if state.status == "completed" else None}
        out = self._save(run_id, state=state, world=world, trace=trace, meta=meta)
        if expired:
            raise ApprovalError("EXPIRED", "approval request expired; the run was closed without executing the action")
        return out

    def get_run(self, run_id: str) -> dict | None:
        return self.repo.get_run(run_id)
