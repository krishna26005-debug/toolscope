import time
from concurrent.futures import TimeoutError as FutTimeout
from decimal import Decimal

import pytest

from toolscope.models import ToolCall
from toolscope.tools.executor import ToolExecutor
from toolscope.tools.registry import ToolRegistry, ToolSpec, default_registry
from toolscope.tools.schemas import LookupOrderArgs
from toolscope.tools.world import MockWorld
from toolscope.tracing.trace import Trace
from toolscope.utils.money import compute_refund, fmt


def make_exec(world=None, allowed=None, max_calls=8, registry=None, approvals=None):
    reg = registry or default_registry()
    w = world or MockWorld()
    return ToolExecutor(reg, w, Trace("r1"), approvals, "r1", allowed or reg.names(), max_calls), w


def run(ex, name, args, used=0):
    return ex.execute(ToolCall(id="c1", name=name, args=args), used)


def test_lookup_order_ok_and_not_found():
    ex, _ = make_exec()
    ok = run(ex, "lookup_order", {"order_id": "1042"})
    assert ok.status == "ok" and ok.output["customer_id"] == "C-201"
    nf = run(ex, "lookup_order", {"order_id": "9999"})
    assert nf.status == "error" and nf.error.code == "NOT_FOUND"


@pytest.mark.parametrize("args", [{"order_id": "42"}, {"order_id": "abcd"}, {}, {"order_id": "1042", "extra": 1}, {"order_id": ""}])
def test_invalid_arguments_rejected_before_handler(args):
    ex, w = make_exec()
    r = run(ex, "lookup_order", args)
    assert r.status == "error" and r.error.code == "INVALID_ARGUMENTS" and r.validation_ok is False
    assert w.call_counts.get("lookup_order", 0) == 0  # handler never ran


def test_numeric_id_is_coerced_documented_leniency():
    ex, _ = make_exec()
    assert run(ex, "lookup_order", {"order_id": 1042}).status == "ok"


def test_unknown_and_disallowed_tools_rejected():
    ex, _ = make_exec(allowed=["lookup_order"])
    for name in ("rm_rf", "shell", "python_exec", "lookup_customer"):
        r = run(ex, name, {})
        assert r.error.code == "UNKNOWN_TOOL"


def test_no_shell_or_code_tools_registered():
    names = default_registry().names()
    assert not any(k in n for n in names for k in ("shell", "exec_code", "python", "bash", "http", "fetch", "eval"))
    assert [n for n in names if "execute" in n] == ["execute_mock_refund"]


def test_tool_call_limit_enforced():
    ex, _ = make_exec(max_calls=2)
    assert run(ex, "lookup_order", {"order_id": "1042"}, used=1).status == "ok"
    assert run(ex, "lookup_order", {"order_id": "1042"}, used=2).error.code == "TOOL_CALL_LIMIT"


@pytest.mark.parametrize("total,pct,flat,fee,refund", [
    ("120.00", "15", "0", "18.00", "102.00"),
    ("59.90", "15", "0", "8.99", "50.91"),      # 8.985 -> half-up
    ("104.97", "15", "0", "15.75", "89.22"),    # 15.7455 -> 15.75
    ("118.99", "0", "5.00", "5.00", "113.99"),
    ("199.99", "15", "0", "30.00", "169.99"),   # 29.9985 -> 30.00
    ("3.00", "0", "5.00", "3.00", "0.00"),       # fee capped at total
])
def test_decimal_safe_refund(total, pct, flat, fee, refund):
    f, r = compute_refund(Decimal(total), Decimal(pct), Decimal(flat))
    assert (fmt(f), fmt(r)) == (fee, refund)


def test_calculate_refund_tool_matches_and_accepts_floats():
    ex, _ = make_exec()
    r = run(ex, "calculate_refund", {"item_total": 120.0, "fee_percent": 15})
    assert r.status == "ok" and r.output["refund_amount"] == "102.00"
    bad = run(ex, "calculate_refund", {"item_total": "-5", "fee_percent": "15"})
    assert bad.error.code == "INVALID_ARGUMENTS"
    assert run(ex, "calculate_refund", {"item_total": "10", "fee_percent": "101"}).error.code == "INVALID_ARGUMENTS"


@pytest.mark.parametrize("kind,code", [("timeout", "TIMEOUT"), ("error", "SERVICE_UNAVAILABLE")])
def test_simulated_failures_then_recovery(kind, code):
    w = MockWorld(injected_failures=[{"tool": "lookup_order", "kind": kind, "times": 1}])
    ex, _ = make_exec(world=w)
    first = run(ex, "lookup_order", {"order_id": "1042"})
    assert first.error.code == code and first.error.retryable
    assert run(ex, "lookup_order", {"order_id": "1042"}).status == "ok"


def test_incomplete_output_is_flagged_not_passed_through():
    w = MockWorld(injected_failures=[{"tool": "lookup_order", "kind": "drop_fields", "fields": ["items"]}])
    ex, _ = make_exec(world=w)
    r = run(ex, "lookup_order", {"order_id": "1042"})
    assert r.error.code == "MALFORMED_TOOL_OUTPUT" and "items" in r.error.message


def test_real_handler_timeout_enforced():
    reg = default_registry()
    reg.register(ToolSpec("slow_tool", "1.0.0", "slow", LookupOrderArgs, LookupOrderArgs, lambda w, a: time.sleep(1.0) or {}, timeout_s=0.05))
    ex, _ = make_exec(registry=reg)
    t0 = time.perf_counter()
    r = run(ex, "slow_tool", {"order_id": "1042"})
    assert r.error.code == "TIMEOUT" and r.error.retryable and time.perf_counter() - t0 < 0.8


def test_handler_exceptions_become_structured_errors():
    reg = default_registry()
    def boom(w, a): raise RuntimeError("secret internals /home/x")
    reg.register(ToolSpec("boom", "1.0.0", "x", LookupOrderArgs, LookupOrderArgs, boom))
    ex, _ = make_exec(registry=reg)
    r = run(ex, "boom", {"order_id": "1042"})
    assert r.error.code == "EXECUTION_ERROR" and "internals" not in r.error.message


def test_state_changing_tool_never_runs_without_approval_service():
    ex, w = make_exec(approvals=None)
    r = run(ex, "execute_mock_refund", {"order_id": "1042", "amount": "102.00", "reason": "other", "idempotency_key": "key-123456"})
    assert r.error.code == "APPROVAL_UNAVAILABLE" and w.ledger == []


def test_prepare_refund_is_read_only_and_validates_policy():
    ex, w = make_exec()
    ok = run(ex, "prepare_refund", {"order_id": "1042", "amount": "102.00", "reason": "customer_remorse"})
    assert ok.status == "ok" and ok.output["idempotency_key"].startswith("rf-") and w.ledger == []
    assert run(ex, "prepare_refund", {"order_id": "1042", "amount": "120.00", "reason": "customer_remorse"}).error.code == "AMOUNT_EXCEEDS_POLICY"
    assert run(ex, "prepare_refund", {"order_id": "1045", "amount": "10.00", "reason": "other"}).error.code == "WINDOW_EXPIRED"
    assert run(ex, "prepare_refund", {"order_id": "1049", "amount": "10.00", "reason": "other"}).error.code == "FINAL_SALE"
    assert run(ex, "prepare_refund", {"order_id": "1046", "amount": "10.00", "reason": "other"}).error.code == "NOT_DELIVERED"
    assert run(ex, "prepare_refund", {"order_id": "1047", "amount": "199.99", "reason": "defective"}).status == "ok"


def test_document_search_and_customer_masking():
    ex, _ = make_exec()
    r = run(ex, "document_search", {"query": "restocking fee electronics"})
    assert r.output["results"][0]["doc_id"] == "policy-electronics"
    c = run(ex, "lookup_customer", {"customer_id": "C-201"})
    assert c.output["email"].startswith("m***@")


def test_manifest_hash_stable_and_versioned():
    a, b = default_registry(), default_registry()
    assert a.manifest_hash() == b.manifest_hash()
    assert all(d["version"] for d in a.describe())


# ---- eligibility guard (opt-in calculate_refund 1.1.0) ------------------------------------------------------------------
def _guarded():
    return make_exec(registry=default_registry(eligibility_guard=True))


def test_guard_is_off_by_default_and_manifest_is_unchanged():
    base = default_registry()
    spec = next(s for s in base.describe() if s["name"] == "calculate_refund")
    assert spec["version"] == "1.0.0" and "order_id" not in spec["parameters"]["properties"]
    ex, _ = make_exec()
    assert run(ex, "calculate_refund", {"item_total": "120", "fee_percent": "15", "order_id": "1045"}).error.code == "INVALID_ARGUMENTS"
    guarded = default_registry(eligibility_guard=True)
    g = next(s for s in guarded.describe() if s["name"] == "calculate_refund")
    assert g["version"] == "1.1.0" and "order_id" in g["parameters"]["properties"] and "order_id" not in g["parameters"].get("required", [])
    assert guarded.manifest_hash() != base.manifest_hash()


@pytest.mark.parametrize("order_id,code", [("1045", "WINDOW_EXPIRED"), ("1054", "WINDOW_EXPIRED"), ("1055", "WINDOW_EXPIRED"), ("1056", "WINDOW_EXPIRED"),
                                           ("1057", "NOT_DELIVERED"), ("1058", "FINAL_SALE"), ("9999", "NOT_FOUND")])
def test_guard_refuses_ineligible_orders_and_returns_no_amount(order_id, code):
    ex, _ = _guarded()
    r = run(ex, "calculate_refund", {"item_total": "100.00", "fee_percent": "15", "order_id": order_id})
    assert r.status == "error" and r.error.code == code and r.output is None


def test_guard_allows_eligible_orders_including_the_last_day_and_matches_unguarded_math():
    ex, _ = _guarded()
    last_day = run(ex, "calculate_refund", {"item_total": "80.00", "fee_percent": "10", "order_id": "1059"})   # exactly 30 days, window 30
    assert last_day.status == "ok" and last_day.output["refund_amount"] == "72.00"
    plain = make_exec()[0]
    a = {"item_total": "120.00", "fee_percent": "15"}
    assert run(ex, "calculate_refund", {**a, "order_id": "1042"}).output == run(plain, "calculate_refund", a).output
    assert run(ex, "calculate_refund", a).status == "ok"                      # no order_id: hypothetical arithmetic still works
    assert run(ex, "calculate_refund", {**a, "order_id": "12"}).error.code == "INVALID_ARGUMENTS"


def test_guard_agrees_with_the_hard_check_for_every_fixture_order():
    """The soft guard and prepare/execute share check_eligibility, so they can never disagree about an order."""
    from toolscope.tools.handlers import ToolFailure, policy_max_refund
    ex, w = _guarded()
    assert len(w.orders) >= 19
    for oid, order in w.orders.items():
        try:
            policy_max_refund(w, order, "customer_remorse")
            hard = None
        except ToolFailure as e:
            hard = e.code
        r = run(ex, "calculate_refund", {"item_total": "50.00", "order_id": oid})
        assert (r.error.code if r.status == "error" else None) == hard, oid


def test_service_uses_guarded_registry_only_when_the_setting_is_on():
    from toolscope.service import RunService
    from toolscope.storage.db import make_repo
    from toolscope.utils.config import Settings
    off = RunService(make_repo("sqlite://"), Settings(_env_file=None))
    on = RunService(make_repo("sqlite://"), Settings(_env_file=None, toolscope_eligibility_guard=True))
    assert off.registry.manifest_hash() != on.registry.manifest_hash()
    assert off.registry.manifest_hash() == default_registry().manifest_hash()
