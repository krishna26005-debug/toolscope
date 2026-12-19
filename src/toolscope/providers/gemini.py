"""Gemini provider (google-genai SDK). Gemini only PROPOSES tool calls; execution happens in ToolExecutor.

Quota-aware: bounded retries with backoff for transient errors, never retries quota exhaustion, per-run call
budget (enforced by the agent loop) and a persistent per-day call cap tracked in a local usage log.
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

from ..models import LLMRequest, LLMResponse, Message, ToolCall, Usage
from ..utils.config import ROOT, Settings, get_settings
from ..utils.redact import redact_text
from .base import LLMProvider, ProviderError, render_tool_result

USAGE_LOG = ROOT / "reports" / "live_usage_log.jsonl"


def classify_error(status: int | None, message: str) -> ProviderError:
    m = (message or "").lower()
    if status in (401, 403) or "api key not valid" in m or "api_key_invalid" in m or "permission_denied" in m:
        return ProviderError("AUTH", "Gemini rejected the API key (invalid or lacks permission). Check GEMINI_API_KEY.", False)
    if status == 429 or "resource_exhausted" in m:
        if "perday" in m.replace(" ", "").replace("_", "") or "daily" in m or "limit: 0" in m or "quota exceeded" in m and "perminute" not in m.replace(" ", "").replace("_", ""):
            return ProviderError("QUOTA_EXHAUSTED", "Gemini quota appears exhausted (daily/free-tier limit). Not retrying; wait for reset or change model/key.", False)
        return ProviderError("RATE_LIMIT", "Gemini rate limit hit (requests per minute). Backing off.", True)
    if status in (500, 502, 503, 504) or "unavailable" in m or "overloaded" in m:
        return ProviderError("UNAVAILABLE", "Gemini service temporarily unavailable.", True)
    if status == 404 or "not found" in m:
        return ProviderError("BAD_REQUEST", "Gemini model not found or not supported for generateContent. Check GEMINI_MODEL.", False)
    if status == 400:
        return ProviderError("BAD_REQUEST", "Gemini rejected the request: " + redact_text(message)[:300], False)
    if "timed out" in m or "timeout" in m or status == 408:
        return ProviderError("TIMEOUT", "Gemini request timed out.", True)
    return ProviderError("UNKNOWN", "Unexpected Gemini error: " + redact_text(message)[:300], False)


class UsageTracker:
    """Counts REAL provider requests (not mocks) in a local JSONL log; enforces a per-day ceiling."""

    def __init__(self, path: Path = USAGE_LOG):
        self.path = path

    def _today(self) -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%d")

    def calls_today(self) -> int:
        if not self.path.exists():
            return 0
        n = 0
        for line in self.path.read_text(encoding="utf-8").splitlines():
            try:
                if json.loads(line).get("day") == self._today():
                    n += 1
            except json.JSONDecodeError:
                continue
        return n

    def record(self, model: str, status: str, usage: Usage | None = None, note: str = "") -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        entry = {"day": self._today(), "ts": datetime.now(timezone.utc).isoformat(), "model": model, "status": status,
                 "input_tokens": usage.input_tokens if usage else None, "output_tokens": usage.output_tokens if usage else None, "note": note}
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")


class GeminiProvider(LLMProvider):
    name = "gemini"
    simulated = False
    _last_request_at: float | None = None   # shared across instances so pacing holds across runs/cases

    def _pace(self) -> None:
        gap = self.settings.gemini_min_interval_s
        if gap > 0 and GeminiProvider._last_request_at is not None:
            wait = gap - (time.monotonic() - GeminiProvider._last_request_at)
            if wait > 0:
                self._sleep(wait)
        GeminiProvider._last_request_at = time.monotonic()

    def __init__(self, settings: Settings | None = None, client=None, tracker: UsageTracker | None = None, sleep=time.sleep):
        self.settings = settings or get_settings()
        if not self.settings.gemini_configured and client is None:
            raise ProviderError("AUTH", "Gemini is not configured: set GEMINI_API_KEY and GEMINI_MODEL in .env", False)
        self.model = self.settings.gemini_model or "unset"
        self.tracker = tracker or UsageTracker()
        self._sleep = sleep
        if client is None:
            from google import genai
            self.client = genai.Client(api_key=self.settings.gemini_api_key.get_secret_value())
        else:
            self.client = client
        self.requests_made = 0

    def request_config(self, max_output_tokens: int) -> dict:
        return {"model": self.model, "max_output_tokens": max_output_tokens, "timeout_s": self.settings.gemini_timeout_s,
                "max_retries": self.settings.gemini_max_retries, "function_calling": "AUTO (automatic execution disabled)"}

    # ---- conversion --------------------------------------------------------------------------------
    def _contents(self, messages: list[Message]):
        from google.genai import types
        out = []
        for m in messages:
            if m.role == "user":
                out.append(types.Content(role="user", parts=[types.Part.from_text(text=m.content)]))
            elif m.role == "assistant":
                if m.provider_raw:  # preserves thought signatures required by newer Gemini models
                    out.append(types.Content.model_validate(m.provider_raw))
                else:
                    parts = ([types.Part.from_text(text=m.content)] if m.content else []) + [
                        types.Part.from_function_call(name=c.name, args=c.args) for c in m.tool_calls]
                    out.append(types.Content(role="model", parts=parts))
            else:
                parts = [types.Part.from_function_response(name=r.name, response=render_tool_result(r, m.wrapped)) for r in m.tool_results]
                out.append(types.Content(role="user", parts=parts))
        return out

    def generate(self, request: LLMRequest) -> LLMResponse:
        from google.genai import types
        if self.tracker.calls_today() >= self.settings.gemini_max_calls_per_day:
            raise ProviderError("BUDGET_EXCEEDED", f"Local daily cap of {self.settings.gemini_max_calls_per_day} Gemini calls reached (GEMINI_MAX_CALLS_PER_DAY).", False)
        decls = [types.FunctionDeclaration(name=t.name, description=t.description, parameters_json_schema=t.parameters) for t in request.tools]
        cfg = types.GenerateContentConfig(
            system_instruction=request.system, tools=[types.Tool(function_declarations=decls)] if decls else None,
            max_output_tokens=request.max_output_tokens, temperature=0.0,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            http_options=types.HttpOptions(timeout=int(request.timeout_s * 1000)),
        )
        contents = self._contents(request.messages)
        attempt = 0
        while True:
            self._pace()
            t0 = time.perf_counter()
            try:
                self.requests_made += 1
                resp = self.client.models.generate_content(model=self.model, contents=contents, config=cfg)
            except ProviderError:
                raise
            except Exception as exc:  # noqa: BLE001
                status = getattr(exc, "code", None) or getattr(exc, "status_code", None)
                perr = classify_error(status if isinstance(status, int) else None, f"{type(exc).__name__}: {exc}")
                self.tracker.record(self.model, f"error:{perr.code}")
                if perr.retryable and attempt < self.settings.gemini_max_retries:
                    attempt += 1
                    self._sleep(min(2.0 * (2 ** (attempt - 1)), 20.0))
                    continue
                raise perr from None
            break
        latency = (time.perf_counter() - t0) * 1000
        um = getattr(resp, "usage_metadata", None)
        usage = Usage(input_tokens=getattr(um, "prompt_token_count", None), output_tokens=getattr(um, "candidates_token_count", None),
                      total_tokens=getattr(um, "total_token_count", None)) if um else Usage()
        self.tracker.record(self.model, "ok", usage)
        calls, text, raw = [], "", None
        cands = getattr(resp, "candidates", None) or []
        finish = None
        if cands:
            finish = str(getattr(cands[0], "finish_reason", None))
            content = cands[0].content
            if content is not None:
                raw = content.model_dump(mode="json", exclude_none=True)
                for i, part in enumerate(content.parts or []):
                    if getattr(part, "function_call", None):
                        fc = part.function_call
                        calls.append(ToolCall(id=getattr(fc, "id", None) or f"g{i}-{fc.name}", name=fc.name, args=dict(fc.args or {})))
                    elif getattr(part, "text", None) and not getattr(part, "thought", False):
                        text += part.text
        return LLMResponse(text=text, tool_calls=calls, usage=usage, latency_ms=round(latency, 1), finish_reason=finish,
                           provider=self.name, model=self.model, simulated=False, provider_raw=raw)
