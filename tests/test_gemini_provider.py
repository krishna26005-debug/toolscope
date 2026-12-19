"""Gemini adapter tests use a MOCKED client: no network, no API key, no quota."""
from types import SimpleNamespace

import pytest
from google.genai import types

from toolscope.models import LLMRequest, Message, ToolCall, ToolResult, ToolSchema
from toolscope.providers.base import ProviderError
from toolscope.providers.factory import make_provider
from toolscope.providers.gemini import GeminiProvider, UsageTracker, classify_error
from toolscope.utils.config import Settings

SCHEMA = ToolSchema(name="lookup_order", description="d", parameters={"type": "object", "properties": {"order_id": {"type": "string"}}, "required": ["order_id"]})


class FakeApiError(Exception):
    def __init__(self, code, msg):
        super().__init__(msg)
        self.code = code


class FakeModels:
    def __init__(self, behaviors):
        self.behaviors, self.calls = list(behaviors), []

    def generate_content(self, model, contents, config):
        self.calls.append({"model": model, "contents": contents, "config": config})
        b = self.behaviors.pop(0)
        if isinstance(b, Exception):
            raise b
        return b


def fake_client(*behaviors):
    return SimpleNamespace(models=FakeModels(behaviors))


def resp(parts, usage=(11, 7, 18)):
    content = types.Content(role="model", parts=parts)
    um = SimpleNamespace(prompt_token_count=usage[0], candidates_token_count=usage[1], total_token_count=usage[2])
    return SimpleNamespace(candidates=[SimpleNamespace(content=content, finish_reason="STOP")], usage_metadata=um)


def settings(**kw):
    return Settings(_env_file=None, gemini_api_key="k" * 30, gemini_model="test-model", **kw)


def provider(tmp_path, *behaviors, **kw):
    sleeps = []
    p = GeminiProvider(settings(**kw), client=fake_client(*behaviors), tracker=UsageTracker(tmp_path / "usage.jsonl"), sleep=sleeps.append)
    p.sleeps = sleeps
    return p


def request():
    return LLMRequest(system="sys", messages=[Message(role="user", content="status of 1042?")], tools=[SCHEMA], max_output_tokens=256)


def test_function_call_is_parsed_and_usage_recorded(tmp_path):
    p = provider(tmp_path, resp([types.Part.from_function_call(name="lookup_order", args={"order_id": "1042"})]))
    r = p.generate(request())
    assert r.tool_calls[0].name == "lookup_order" and r.tool_calls[0].args == {"order_id": "1042"}
    assert (r.usage.input_tokens, r.usage.output_tokens) == (11, 7) and r.simulated is False and r.model == "test-model"
    sent = p.client.models.calls[0]["config"]
    assert sent.automatic_function_calling.disable is True  # SDK must never execute tools itself
    assert sent.max_output_tokens == 256 and sent.tools[0].function_declarations[0].name == "lookup_order"
    assert p.tracker.calls_today() == 1


def test_text_response_and_thought_parts_skipped(tmp_path):
    p = provider(tmp_path, resp([types.Part(text="thinking...", thought=True), types.Part.from_text(text="Order is delivered.")]))
    assert p.generate(request()).text == "Order is delivered."


def test_history_conversion_includes_function_response(tmp_path):
    p = provider(tmp_path, resp([types.Part.from_text(text="ok")]))
    msgs = [Message(role="user", content="q"),
            Message(role="assistant", tool_calls=[ToolCall(id="1", name="lookup_order", args={"order_id": "1042"})]),
            Message(role="tool", wrapped=True, tool_results=[ToolResult(call_id="1", name="lookup_order", status="ok", output={"status": "delivered"})])]
    p.generate(LLMRequest(system="s", messages=msgs, tools=[SCHEMA]))
    contents = p.client.models.calls[0]["contents"]
    assert [c.role for c in contents] == ["user", "model", "user"]
    fr = contents[2].parts[0].function_response
    assert fr.name == "lookup_order" and fr.response["untrusted_tool_output"] is True and fr.response["output"] == {"status": "delivered"}


def test_provider_raw_roundtrip_preserves_thought_signature(tmp_path):
    part = types.Part(function_call=types.FunctionCall(name="lookup_order", args={"order_id": "1042"}), thought_signature=b"sig-bytes")
    p = provider(tmp_path, resp([part]), resp([types.Part.from_text(text="ok")]))
    r = p.generate(request())
    import json
    raw = json.loads(json.dumps(r.provider_raw))  # survives DB JSON persistence
    msgs = [Message(role="user", content="q"), Message(role="assistant", tool_calls=r.tool_calls, provider_raw=raw)]
    p.generate(LLMRequest(system="s", messages=msgs, tools=[SCHEMA]))
    rebuilt = p.client.models.calls[1]["contents"][1]
    assert rebuilt.parts[0].thought_signature == b"sig-bytes"


@pytest.mark.parametrize("status,msg,code,retry", [
    (401, "API key not valid", "AUTH", False), (403, "PERMISSION_DENIED", "AUTH", False),
    (429, "RESOURCE_EXHAUSTED: quota exceeded for metric generate_content_free_tier_requests per day PerDay", "QUOTA_EXHAUSTED", False),
    (429, "RESOURCE_EXHAUSTED: rate limit PerMinute", "RATE_LIMIT", True),
    (503, "UNAVAILABLE overloaded", "UNAVAILABLE", True), (404, "models/x is not found", "BAD_REQUEST", False),
    (400, "bad schema", "BAD_REQUEST", False), (None, "ReadTimeout timed out", "TIMEOUT", True)])
def test_error_classification(status, msg, code, retry):
    e = classify_error(status, msg)
    assert (e.code, e.retryable) == (code, retry)


def test_quota_exhaustion_is_not_retried(tmp_path):
    p = provider(tmp_path, FakeApiError(429, "RESOURCE_EXHAUSTED quota exceeded PerDay"), resp([types.Part.from_text(text="x")]))
    with pytest.raises(ProviderError) as e:
        p.generate(request())
    assert e.value.code == "QUOTA_EXHAUSTED" and len(p.client.models.calls) == 1 and p.sleeps == []


def test_rate_limit_retried_with_backoff_then_gives_up(tmp_path):
    err = FakeApiError(429, "RESOURCE_EXHAUSTED rate limit PerMinute")
    p = provider(tmp_path, err, err, err, gemini_max_retries=2)
    with pytest.raises(ProviderError) as e:
        p.generate(request())
    assert e.value.code == "RATE_LIMIT" and len(p.client.models.calls) == 3 and p.sleeps == [2.0, 4.0]


def test_transient_error_then_success(tmp_path):
    p = provider(tmp_path, FakeApiError(503, "UNAVAILABLE"), resp([types.Part.from_text(text="fine")]))
    assert p.generate(request()).text == "fine" and len(p.sleeps) == 1


def test_invalid_key_not_retried(tmp_path):
    p = provider(tmp_path, FakeApiError(400, "API key not valid. Please pass a valid API key."), resp([types.Part.from_text(text="x")]))
    with pytest.raises(ProviderError) as e:
        p.generate(request())
    assert e.value.code == "AUTH" and len(p.client.models.calls) == 1


def test_daily_cap_blocks_before_any_request(tmp_path):
    p = provider(tmp_path, resp([types.Part.from_text(text="x")]), gemini_max_calls_per_day=1)
    p.generate(request())
    with pytest.raises(ProviderError) as e:
        p.generate(request())
    assert e.value.code == "BUDGET_EXCEEDED" and len(p.client.models.calls) == 1


def test_not_configured_raises_clear_error():
    with pytest.raises(ProviderError) as e:
        GeminiProvider(Settings(_env_file=None))
    assert e.value.code == "AUTH" and "GEMINI_API_KEY" in e.value.message


def test_placeholder_values_count_as_unconfigured():
    s = Settings(_env_file=None, gemini_api_key="your_key_here", gemini_model="your_configured_model")
    assert s.gemini_configured is False


def test_public_demo_blocks_live_provider():
    s = Settings(_env_file=None, gemini_api_key="k" * 30, gemini_model="m", toolscope_public_demo=True)
    with pytest.raises(ProviderError):
        make_provider("gemini", "enhanced", s)


def test_full_agent_run_with_mocked_gemini(tmp_path):
    """Gemini proposes; ToolScope executes. Mocked responses: this is NOT a live benchmark result."""
    from toolscope.service import RunService
    from toolscope.storage.db import make_repo
    p = provider(tmp_path,
                 resp([types.Part.from_function_call(name="lookup_order", args={"order_id": "1042"})]),
                 resp([types.Part.from_text(text="Order 1042 total is $128.00.")]))
    svc = RunService(make_repo(), settings(), provider_override=p)
    row = svc.start_run("status of 1042", "enhanced", "gemini")
    assert row["outcome"] == "answered" and row["meta"]["simulated"] is False and row["meta"]["model"] == "test-model"
    assert row["meta"]["request_config"]["max_output_tokens"] > 0
    llm = [e for e in row["trace"]["events"] if e["type"] == "llm_call"]
    assert llm[0]["data"]["usage"]["input_tokens"] == 11


def test_min_interval_paces_consecutive_requests_and_is_off_by_default(tmp_path, monkeypatch):
    ok = lambda: resp([types.Part.from_text(text="hi")])  # noqa: E731
    clock = {"t": 100.0}
    monkeypatch.setattr("toolscope.providers.gemini.time.monotonic", lambda: clock["t"])
    monkeypatch.setattr(GeminiProvider, "_last_request_at", None)
    p = provider(tmp_path, ok(), ok(), ok(), gemini_min_interval_s=12.0)
    p.generate(request())
    assert p.sleeps == []                      # first request is never delayed
    clock["t"] += 5.0
    p.generate(request())
    assert p.sleeps == [7.0]                   # only the remaining gap is waited
    clock["t"] += 30.0
    p.generate(request())
    assert p.sleeps == [7.0]                   # already past the gap: no wait
    monkeypatch.setattr(GeminiProvider, "_last_request_at", None)
    q = provider(tmp_path, ok(), ok())
    q.generate(request()); q.generate(request())
    assert q.sleeps == []                      # default interval 0 = off
