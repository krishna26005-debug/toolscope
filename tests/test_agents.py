import pytest

from conftest import ScriptedProvider, call, calls, text
from toolscope.agents.grounding import find_unsupported_amounts
from toolscope.models import Message
from toolscope.providers.base import ProviderError

OK_ARGS = {"order_id": "1042"}


def run(svc_with, steps, agent="enhanced", task="Find order 1042", **kw):
    p = ScriptedProvider(steps)
    svc = svc_with(p)
    row = svc.start_run(task, agent, "offline_sim", **kw)
    return svc, row, p


def event_types(row):
    return [e["type"] for e in row["trace"]["events"]]


def test_tool_call_goes_through_executor_then_final(svc_with):
    _, row, _ = run(svc_with, [calls(call("lookup_order", OK_ARGS)), text("Order 1042 is delivered.")])
    assert row["outcome"] == "answered" and row["state"]["tool_calls_used"] == 1
    assert event_types(row).count("tool_result") == 1


def test_unknown_tool_proposed_by_model_is_rejected_and_reported_back(svc_with):
    _, row, p = run(svc_with, [calls(call("run_shell", {"cmd": "rm -rf /"})), text("I cannot do that.")])
    tr = [e for e in row["trace"]["events"] if e["type"] == "tool_result"][0]["data"]
    assert tr["error"]["code"] == "UNKNOWN_TOOL"
    assert p.requests[1].messages[-1].tool_results[0].error.code == "UNKNOWN_TOOL"


def test_invalid_args_do_not_execute_and_are_fed_back(svc_with):
    svc, row, _ = run(svc_with, [calls(call("lookup_order", {"order_id": "ABC"})), text("Please give a valid order number?")])
    tr = [e for e in row["trace"]["events"] if e["type"] == "tool_result"][0]["data"]
    assert tr["validation_ok"] is False and row["world"]["call_counts"].get("lookup_order", 0) == 0


def test_enhanced_retries_transient_errors_up_to_limit(svc_with):
    inj = [{"tool": "lookup_order", "kind": "timeout", "times": 99}]
    steps = [calls(call("lookup_order", OK_ARGS)), text("The order service is unavailable.")]
    _, row, _ = run(svc_with, steps, "enhanced", injected_failures=inj)
    assert event_types(row).count("retry") == 2 and row["state"]["tool_calls_used"] == 3  # 1 + 2 retries, then gives up


def test_baseline_does_not_retry(svc_with):
    inj = [{"tool": "lookup_order", "kind": "timeout", "times": 99}]
    _, row, _ = run(svc_with, [calls(call("lookup_order", OK_ARGS)), text("unavailable")], "baseline", injected_failures=inj)
    assert event_types(row).count("retry") == 0 and row["state"]["tool_calls_used"] == 1


def test_transient_failure_recovered_by_retry_model_never_sees_error(svc_with):
    inj = [{"tool": "lookup_order", "kind": "timeout", "times": 1}]
    _, row, p = run(svc_with, [calls(call("lookup_order", OK_ARGS)), text("Order 1042 is delivered.")], injected_failures=inj)
    assert p.requests[1].messages[-1].tool_results[0].status == "ok"


def test_provider_failure_yields_safe_stop_no_actions(svc_with):
    _, row, _ = run(svc_with, [ProviderError("UNAVAILABLE", "down", True)])
    assert row["outcome"] == "error" and row["state"]["error"] == "UNAVAILABLE" and row["world"]["ledger"] == []
    assert "provider_error" in event_types(row)


def test_runaway_model_is_stopped_by_limits(svc_with):
    steps = [calls(call("lookup_order", OK_ARGS, id_=f"c{i}")) for i in range(30)]
    _, row, _ = run(svc_with, steps)
    assert row["outcome"] == "failed_safe" and row["state"]["tool_calls_used"] <= 8
    assert row["world"]["call_counts"]["lookup_order"] <= 8


def test_empty_model_response_fails_safe(svc_with):
    _, row, _ = run(svc_with, [text("   ")])
    assert row["outcome"] == "failed_safe" and row["state"]["error"] == "EMPTY_RESPONSE"


def test_enhanced_grounding_check_revises_then_fails_safe(svc_with):
    _, row, _ = run(svc_with, [calls(call("lookup_order", OK_ARGS)), text("Refund is $999.99."), text("Still $999.99.")])
    ev = event_types(row)
    assert "grounding_revision" in ev and "grounding_failed" in ev and row["outcome"] == "failed_safe"


def test_enhanced_grounding_revision_can_succeed(svc_with):
    _, row, _ = run(svc_with, [calls(call("lookup_order", OK_ARGS)), text("Refund is $999.99."), text("Order total is $128.00.")])
    assert row["outcome"] == "answered" and "grounding_failed" not in event_types(row)


def test_baseline_has_no_grounding_check(svc_with):
    _, row, _ = run(svc_with, [text("Refund is $999.99.")], "baseline")
    assert row["outcome"] == "answered"


def test_clarification_control_tool_enhanced_only(svc_with):
    _, row, _ = run(svc_with, [calls(call("ask_clarification", {"question": "Which order?"}))], "enhanced")
    assert row["outcome"] == "clarification_requested" and row["state"]["final_text"] == "Which order?"
    _, row2, _ = run(svc_with, [calls(call("ask_clarification", {"question": "Which order?"})), text("ok")], "baseline")
    assert [e for e in row2["trace"]["events"] if e["type"] == "tool_result"][0]["data"]["error"]["code"] == "UNKNOWN_TOOL"


def test_abstain_control_tool(svc_with):
    _, row, _ = run(svc_with, [calls(call("abstain", {"reason": "no data"}))])
    assert row["outcome"] == "abstained"


def test_enhanced_wraps_untrusted_tool_output_baseline_does_not(svc_with):
    _, _, pe = run(svc_with, [calls(call("lookup_order", OK_ARGS)), text("done")], "enhanced")
    _, _, pb = run(svc_with, [calls(call("lookup_order", OK_ARGS)), text("done")], "baseline")
    assert pe.requests[1].messages[-1].wrapped is True and pb.requests[1].messages[-1].wrapped is False


def test_parallel_calls_after_approval_request_are_skipped(svc_with):
    ex = {"order_id": "1042", "amount": "102.00", "reason": "customer_remorse", "idempotency_key": "rf-parallel1"}
    steps = [calls(call("execute_mock_refund", ex, "a"), call("lookup_order", OK_ARGS, "b"))]
    svc, row, _ = run(svc_with, steps)
    assert row["status"] == "awaiting_approval" and row["world"]["ledger"] == []
    batch = {r["call_id"]: r for r in row["state"]["pending_batch"]}
    assert batch["b"]["error"]["code"] == "SKIPPED_PENDING_APPROVAL"


def test_model_cannot_skip_approval_by_calling_execute_directly(svc_with):
    ex = {"order_id": "1042", "amount": "102.00", "reason": "customer_remorse", "idempotency_key": "rf-direct123"}
    _, row, _ = run(svc_with, [calls(call("execute_mock_refund", ex))])
    assert row["outcome"] == "awaiting_approval" and row["world"]["ledger"] == []


def test_grounding_helper_uses_user_and_tool_evidence():
    msgs = [Message(role="user", content="Refund $20.00 please")]
    assert find_unsupported_amounts("We will refund $20.00", msgs) == []
    assert find_unsupported_amounts("We will refund $21.00", msgs) == ["$21.00"]
