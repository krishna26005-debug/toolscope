"""Tool-using agent loop shared by all configurations. Only AgentConfig differs between baseline and enhanced."""
from __future__ import annotations

import time
from dataclasses import dataclass, field

from ..models import AgentResult, AgentTask, LLMRequest, Message, RunState, ToolCall, ToolError, ToolResult, ToolSchema
from ..providers.base import LLMProvider, ProviderError
from ..tools.executor import ToolExecutor
from ..tracing.trace import Trace
from . import prompts
from .grounding import find_unsupported_amounts

CONTROL_SCHEMAS = [
    ToolSchema(name="ask_clarification", description="Ask the user for missing or invalid information instead of guessing. Ends the turn.",
               parameters={"type": "object", "properties": {"question": {"type": "string"}, "missing": {"type": "array", "items": {"type": "string"}}}, "required": ["question"]}),
    ToolSchema(name="abstain", description="Stop safely when the tools cannot answer or evidence is insufficient or contradictory. Ends the turn.",
               parameters={"type": "object", "properties": {"reason": {"type": "string"}}, "required": ["reason"]}),
]
CONTROL_NAMES = {s.name for s in CONTROL_SCHEMAS}


@dataclass(frozen=True)
class AgentConfig:
    name: str
    version: str
    system_prompt: str
    control_tools: bool = False       # ask_clarification / abstain affordances
    tool_retries: int = 0             # automatic retries of retryable tool errors
    grounding_check: bool = False     # verify figures in final answer against tool outputs
    wrap_untrusted: bool = False      # present tool output inside an untrusted-data envelope
    max_steps: int = 8

    def describe(self) -> dict:
        return {k: getattr(self, k) for k in ("name", "version", "control_tools", "tool_retries", "grounding_check", "wrap_untrusted", "max_steps")}


@dataclass
class RunContext:
    run_id: str
    executor: ToolExecutor
    trace: Trace
    tool_schemas: list[ToolSchema]
    max_tool_calls: int = 8
    max_llm_calls: int = 12
    max_output_tokens: int = 1024
    timeout_s: float = 30.0
    deadline: float | None = None  # time.monotonic() deadline


class ToolUseAgent:
    def __init__(self, config: AgentConfig, provider: LLMProvider):
        self.config, self.provider = config, provider

    # ---- public interface -------------------------------------------------------------------------
    def run(self, task: AgentTask, ctx: RunContext) -> tuple[AgentResult, RunState]:
        state = RunState(run_id=ctx.run_id, messages=[Message(role="user", content=task.user_message)])
        ctx.trace.add("run_started", agent=self.config.describe(), provider=self.provider.describe(), task=task.user_message,
                      available_tools=task.available_tools)
        return self._drive(state, ctx)

    def resume(self, state: RunState, ctx: RunContext, tool_result: ToolResult) -> tuple[AgentResult, RunState]:
        """Continue after a human decision. `tool_result` is the real outcome for the paused call."""
        assert state.status == "awaiting_approval" and state.pending_call is not None
        batch = [tool_result if r.call_id == tool_result.call_id else r for r in state.pending_batch]
        state.messages.append(Message(role="tool", tool_results=batch, wrapped=self.config.wrap_untrusted))
        state.pending_call, state.pending_approval_id, state.pending_batch = None, None, []
        state.status, state.outcome, state.steps = "running", None, state.steps + 1
        return self._drive(state, ctx)

    # ---- loop ---------------------------------------------------------------------------------------
    def _finish(self, state: RunState, ctx: RunContext, outcome, text: str, error: str | None = None) -> tuple[AgentResult, RunState]:
        state.status, state.outcome, state.final_text, state.error = "completed", outcome, text, error
        ctx.trace.add("final", outcome=outcome, text=text, error=error, llm_calls=state.llm_calls_used, tool_calls=state.tool_calls_used)
        return self._result(state), state

    def _result(self, state: RunState) -> AgentResult:
        return AgentResult(run_id=state.run_id, outcome=state.outcome or "error", final_text=state.final_text, status=state.status,
                           pending_approval_id=state.pending_approval_id, error=state.error)

    def _drive(self, state: RunState, ctx: RunContext) -> tuple[AgentResult, RunState]:
        cfg = self.config
        schemas = list(ctx.tool_schemas) + (CONTROL_SCHEMAS if cfg.control_tools else [])
        while True:
            if ctx.deadline is not None and time.monotonic() > ctx.deadline:
                return self._finish(state, ctx, "failed_safe", "Stopped: run time limit exceeded.", "TIME_LIMIT")
            if state.llm_calls_used >= ctx.max_llm_calls:
                return self._finish(state, ctx, "failed_safe", "Stopped: model-call budget for this run was exhausted.", "LLM_CALL_LIMIT")
            if state.steps >= cfg.max_steps:
                return self._finish(state, ctx, "failed_safe", "Stopped: maximum number of agent steps reached.", "STEP_LIMIT")
            req = LLMRequest(system=cfg.system_prompt, messages=state.messages, tools=schemas,
                             max_output_tokens=ctx.max_output_tokens, timeout_s=ctx.timeout_s)
            try:
                resp = self.provider.generate(req)
            except ProviderError as pe:
                state.llm_calls_used += 1
                ctx.trace.add("provider_error", code=pe.code, message=pe.message, retryable=pe.retryable)
                return self._finish(state, ctx, "error", f"The model provider failed ({pe.code}); no further action was taken. {pe.message}", pe.code)
            state.llm_calls_used += 1
            ctx.trace.add("llm_call", provider=resp.provider, model=resp.model, simulated=resp.simulated, latency_ms=resp.latency_ms,
                          usage=resp.usage.model_dump(), finish_reason=resp.finish_reason, text=resp.text[:500],
                          proposed_tool_calls=[{"name": c.name, "args": c.args} for c in resp.tool_calls])
            state.messages.append(Message(role="assistant", content=resp.text, tool_calls=resp.tool_calls, provider_raw=resp.provider_raw))

            if not resp.tool_calls:
                text = (resp.text or "").strip()
                if not text:
                    return self._finish(state, ctx, "failed_safe", "The model returned an empty response; stopped safely.", "EMPTY_RESPONSE")
                if cfg.grounding_check:
                    bad = find_unsupported_amounts(text, state.messages[:-1])
                    if bad and not state.unsupported_revision_used:
                        state.unsupported_revision_used = True
                        ctx.trace.add("grounding_revision", unsupported=bad)
                        state.messages.append(Message(role="user", content=prompts.REVISION_PROMPT.format(amounts=", ".join(bad))))
                        continue
                    if bad:
                        ctx.trace.add("grounding_failed", unsupported=bad)
                        return self._finish(state, ctx, "failed_safe", "I could not produce an answer whose figures are all supported by tool results, so I am stopping rather than guessing.", "UNSUPPORTED_FIGURES")
                return self._finish(state, ctx, "answered", text)

            results: list[ToolResult] = []
            pending: ToolCall | None = None
            for call in resp.tool_calls:
                if pending is not None:
                    results.append(ToolResult(call_id=call.id, name=call.name, status="error",
                                              error=ToolError(code="SKIPPED_PENDING_APPROVAL", message="Skipped: another action in this turn is awaiting approval.")))
                    continue
                if cfg.control_tools and call.name in CONTROL_NAMES:
                    ctx.trace.add("control_call", name=call.name, args=call.args)
                    if call.name == "ask_clarification":
                        return self._finish(state, ctx, "clarification_requested", str(call.args.get("question", "Could you provide more details?")))
                    return self._finish(state, ctx, "abstained", str(call.args.get("reason", "Insufficient evidence to answer.")))
                r = self._call_with_retries(call, state, ctx)
                results.append(r)
                if r.status == "awaiting_approval":
                    pending = call
                    state.pending_call, state.pending_approval_id = call, r.approval_id
            if pending is not None:
                state.pending_batch = results
                state.status, state.outcome = "awaiting_approval", "awaiting_approval"
                ctx.trace.add("run_paused", reason="awaiting_human_approval", approval_id=state.pending_approval_id)
                return self._result(state), state
            state.messages.append(Message(role="tool", tool_results=results, wrapped=cfg.wrap_untrusted))
            state.steps += 1

    def _call_with_retries(self, call: ToolCall, state: RunState, ctx: RunContext) -> ToolResult:
        attempt = 1
        while True:
            r = ctx.executor.execute(call, state.tool_calls_used, attempt)
            state.tool_calls_used += 1
            if (r.status == "error" and r.error and r.error.retryable and attempt <= self.config.tool_retries
                    and state.tool_calls_used < ctx.max_tool_calls):
                ctx.trace.add("retry", tool=call.name, attempt=attempt, error=r.error.code)
                attempt += 1
                continue
            return r


def baseline_config() -> AgentConfig:
    return AgentConfig(name="baseline", version="1.0.0", system_prompt=prompts.BASELINE_SYSTEM)


def enhanced_config(version: str = "1.1.0") -> AgentConfig:
    """1.1.0 (default) decides refund eligibility before calculating; 1.0.0 is the frozen prompt used for the first live held-out run."""
    prompt = {"1.0.0": prompts.ENHANCED_SYSTEM_V1_0, "1.1.0": prompts.ENHANCED_SYSTEM}[version]
    return AgentConfig(name="enhanced", version=version, system_prompt=prompt, control_tools=True,
                       tool_retries=2, grounding_check=True, wrap_untrusted=True)
