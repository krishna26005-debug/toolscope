"""RunService: orchestrates runs, approvals and persistence. Used by the API, UI and benchmark runner."""
from __future__ import annotations

import time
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
        self.clock, self.registry = clock or Clock(), registry or default_registry()
        self.approvals = ApprovalService(repo, self.clock, approval_ttl)
        self._provider_override = provider_override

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
                  allowed_tools: list[str] | None = None, experiment_id: str | None = None) -> dict:
        if agent not in AGENT_CONFIGS:
            raise ValueError(f"unknown agent '{agent}'")
        run_id = new_id("run")
        allowed = allowed_tools or self.registry.names()
        world = MockWorld(initial_state, injected_failures)
        provider = self._provider(engine, agent)
        cfg = AGENT_CONFIGS[agent]()
        meta = {"agent": cfg.describe(), "engine": engine, "engine_label": FINAL_ENGINES_LABEL.get(engine, engine), **provider.describe(),
                "tool_manifest_version": TOOL_MANIFEST_VERSION, "tool_manifest_hash": self.registry.manifest_hash(),
                "app_version": __version__, "started_at": datetime.now(timezone.utc).isoformat(), "case_id": case_id,
                "request_config": getattr(provider, "request_config", lambda n: None)(self.settings.gemini_max_output_tokens)}
        trace = Trace(run_id, meta)
        ctx = self._ctx(run_id, trace, world, allowed, engine)
        t0 = time.perf_counter()
        result, state = ToolUseAgent(cfg, provider).run(AgentTask(user_message=task, available_tools=allowed), ctx)
        meta["elapsed_ms"] = round((time.perf_counter() - t0) * 1000, 1)
        if state.status == "completed":
            meta["ended_at"] = datetime.now(timezone.utc).isoformat()
        trace.meta = meta
        return self._save(run_id, state=state, world=world, trace=trace, case_id=case_id, experiment_id=experiment_id, agent=agent,
                          engine=engine, task=task, meta=meta, allowed_tools=allowed)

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
        _, state = ToolUseAgent(cfg, provider).resume(state, ctx, res)
        meta = {**row["meta"], "ended_at": datetime.now(timezone.utc).isoformat() if state.status == "completed" else None}
        out = self._save(run_id, state=state, world=world, trace=trace, meta=meta)
        if expired:
            raise ApprovalError("EXPIRED", "approval request expired; the run was closed without executing the action")
        return out

    def get_run(self, run_id: str) -> dict | None:
        return self.repo.get_run(run_id)
