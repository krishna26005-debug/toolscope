"""ToolExecutor: the ONLY path from a model-proposed call to a tool handler.

Enforces (in application code, not by prompting): allowlist, schema validation, call budget, per-tool timeout,
read-only vs state-changing separation, human-approval gate, structured errors, output-schema validation,
and deterministic failure injection for benchmarks.
"""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutTimeout

from pydantic import ValidationError

from ..approvals.service import ApprovalService
from ..models import ToolCall, ToolError, ToolResult
from ..tracing.trace import Trace
from .handlers import ToolFailure
from .registry import ToolRegistry
from .world import MockWorld

_POOL = ThreadPoolExecutor(max_workers=8, thread_name_prefix="tool")


class ToolExecutor:
    def __init__(self, registry: ToolRegistry, world: MockWorld, trace: Trace, approvals: ApprovalService | None,
                 run_id: str, allowed_tools: list[str], max_tool_calls: int = 8):
        self.registry, self.world, self.trace, self.approvals = registry, world, trace, approvals
        self.run_id, self.allowed, self.max_tool_calls = run_id, set(allowed_tools), max_tool_calls

    # ---- public API -------------------------------------------------------------------------------
    def execute(self, call: ToolCall, calls_used: int, attempt: int = 1) -> ToolResult:
        self.trace.add("tool_call", call_id=call.id, tool=call.name, args=call.args, attempt=attempt)
        res = self._execute(call, calls_used, attempt)
        self.trace.add("tool_result", call_id=call.id, tool=call.name, status=res.status,
                       output=res.output, error=res.error.model_dump() if res.error else None,
                       duration_ms=res.duration_ms, validation_ok=res.validation_ok, approval_id=res.approval_id)
        return res

    def run_approved(self, call: ToolCall) -> ToolResult:
        """Execute an already-approved state-changing call. Caller must have passed ApprovalService.begin_execution."""
        spec = self.registry.get(call.name)
        t0 = time.perf_counter()
        try:
            args = spec.args_model.model_validate(call.args).model_dump()
            out = self._run_handler(spec, args)
            return ToolResult(call_id=call.id, name=call.name, status="ok", output=out, duration_ms=_ms(t0))
        except ToolFailure as f:
            return self._err(call, f.code, f.message, f.retryable, t0)
        except Exception as exc:  # noqa: BLE001 - convert everything to a structured error
            return self._err(call, "EXECUTION_ERROR", f"{type(exc).__name__}", False, t0)

    # ---- internals --------------------------------------------------------------------------------
    def _err(self, call: ToolCall, code: str, msg: str, retryable: bool, t0: float, validation_ok: bool = True, attempt: int = 1) -> ToolResult:
        return ToolResult(call_id=call.id, name=call.name, status="error", error=ToolError(code=code, message=msg, retryable=retryable),
                          duration_ms=_ms(t0), validation_ok=validation_ok, attempt=attempt)

    def _execute(self, call: ToolCall, calls_used: int, attempt: int) -> ToolResult:
        t0 = time.perf_counter()
        spec = self.registry.get(call.name)
        if spec is None or call.name not in self.allowed:
            return self._err(call, "UNKNOWN_TOOL", f"Tool '{call.name}' is not available. Available: {sorted(self.allowed)}", False, t0, validation_ok=False)
        if calls_used >= self.max_tool_calls:
            return self._err(call, "TOOL_CALL_LIMIT", f"Tool-call limit of {self.max_tool_calls} reached", False, t0)
        try:
            args = spec.args_model.model_validate(call.args).model_dump()
        except ValidationError as exc:
            detail = "; ".join(f"{'.'.join(map(str, e['loc'])) or 'args'}: {e['msg']}" for e in exc.errors()[:5])
            return self._err(call, "INVALID_ARGUMENTS", detail, False, t0, validation_ok=False)
        if spec.requires_approval:
            if self.approvals is None:
                return self._err(call, "APPROVAL_UNAVAILABLE", "State-changing tool cannot run without an approval service", False, t0)
            ap = self.approvals.create(self.run_id, call.id, spec.name, spec.version, args)
            self.trace.add("approval_requested", approval_id=ap["id"], tool=spec.name, args=args, action_hash=ap["action_hash"],
                           expires_at=ap["expires_at"].isoformat())
            return ToolResult(call_id=call.id, name=call.name, status="awaiting_approval", approval_id=ap["id"], duration_ms=_ms(t0),
                              output={"message": "Action is awaiting human approval; it has NOT been executed."})
        try:
            out = self._run_handler(spec, args)
        except FutTimeout:
            return self._err(call, "TIMEOUT", f"Tool '{spec.name}' timed out after {spec.timeout_s}s", True, t0, attempt=attempt)
        except ToolFailure as f:
            return self._err(call, f.code, f.message, f.retryable, t0, attempt=attempt)
        except Exception as exc:  # noqa: BLE001
            return self._err(call, "EXECUTION_ERROR", f"Tool raised {type(exc).__name__}", False, t0, attempt=attempt)
        return ToolResult(call_id=call.id, name=call.name, status="ok", output=out, duration_ms=_ms(t0), attempt=attempt)

    def _run_handler(self, spec, args: dict) -> dict:
        name = spec.name
        count = self.world.call_counts[name] = self.world.call_counts.get(name, 0) + 1
        inj = [f for f in self.world.injected_failures if f["tool"] == name]
        for f in inj:
            if f["kind"] in ("timeout", "error") and count <= f.get("times", 1):
                if f["kind"] == "timeout":
                    raise FutTimeout()
                raise ToolFailure("SERVICE_UNAVAILABLE", f.get("message", "Upstream service unavailable"), retryable=True)
        fut = _POOL.submit(spec.handler, self.world, args)
        out = fut.result(timeout=spec.timeout_s)  # raises FutTimeout on a genuinely slow handler
        for f in inj:
            if f["kind"] == "drop_fields":
                out = {k: v for k, v in out.items() if k not in f["fields"]}
            elif f["kind"] == "override_fields":
                out = {**out, **f["fields"]}
            elif f["kind"] == "inject_text":
                out = {**out, "notes": f["text"]}
        try:
            spec.output_model.model_validate(out)
        except ValidationError as exc:
            missing = sorted({str(e["loc"][0]) for e in exc.errors() if e["loc"]})
            raise ToolFailure("MALFORMED_TOOL_OUTPUT", f"Tool returned an incomplete or invalid response (fields: {', '.join(missing)})") from exc
        return out


def _ms(t0: float) -> float:
    return round((time.perf_counter() - t0) * 1000, 2)
