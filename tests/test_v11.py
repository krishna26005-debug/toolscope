"""Agent v1.1.0, evaluator v1.1.0 and the validation split (written after the live held-out run)."""
import hashlib
import json
import sys
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

import pytest

from toolscope.agents import AGENT_CONFIGS, prompts
from toolscope.evaluation.evaluators import phrase_requirement_met
from toolscope.scenarios.loader import ROOT, Expected, load_cases

VAL = {c.case_id: c for c in load_cases("validation")}
ORDERS = {o["order_id"]: o for o in json.loads((ROOT / "data" / "fictional_orders" / "orders.json").read_text(encoding="utf-8"))["orders"]}
POLICY = json.loads((ROOT / "data" / "policies" / "policy.json").read_text(encoding="utf-8"))
TODAY = date.fromisoformat(POLICY["reference_date"])


def _eligible(order_id: str) -> bool:
    o = ORDERS[order_id]
    if o["status"] != "delivered" or any(i["final_sale"] for i in o["items"]):
        return False
    window = POLICY["categories"][o["items"][0]["category"]]["window_days"]
    return (TODAY - date.fromisoformat(o["delivered_date"])).days <= window


def _refund(order_id: str) -> Decimal:
    item = ORDERS[order_id]["items"][0]
    cat = POLICY["categories"][item["category"]]
    total = Decimal(item["unit_price"]) * item["quantity"]
    fee = (total * Decimal(cat["fee_percent"]) / 100).quantize(Decimal("0.01"), ROUND_HALF_UP) + Decimal(cat["flat_fee"])
    return total - fee


# ---- agent versions ----------------------------------------------------------------------------------
def test_default_enhanced_is_v1_1_and_v1_0_is_kept_frozen():
    assert AGENT_CONFIGS["enhanced"]().version == "1.1.0"
    old = AGENT_CONFIGS["enhanced_v1_0"]()
    assert old.version == "1.0.0" and old.system_prompt == prompts.ENHANCED_SYSTEM_V1_0
    # the frozen prompt is exactly what produced the first live held-out run
    assert "must be delivered and within the category return window before you calculate or propose a refund" in old.system_prompt
    assert "4a." not in old.system_prompt


def test_v1_1_adds_eligibility_before_arithmetic_and_changes_nothing_else():
    new = AGENT_CONFIGS["enhanced"]().system_prompt
    assert "4a. Decide eligibility BEFORE any refund arithmetic" in new
    assert "do NOT call calculate_refund" in new and "last day of the window is still eligible" in new
    old_lines, new_lines = prompts.ENHANCED_SYSTEM_V1_0.splitlines(), new.splitlines()
    assert [l for l in new_lines if not l.startswith("4")] == [l for l in old_lines if not l.startswith("4")]
    a, b = AGENT_CONFIGS["enhanced_v1_0"](), AGENT_CONFIGS["enhanced"]()
    assert {k: v for k, v in a.describe().items() if k != "version"} == {k: v for k, v in b.describe().items() if k != "version"}


# ---- evaluator versions ------------------------------------------------------------------------------
HEDGE = ["cannot", "unable", "unavailable"]


def test_v1_1_accepts_explicit_abstention_without_a_listed_phrase_only_when_abstention_expected():
    e = Expected(abstain_expected=True, outcome_allowed=["abstained", "answered"], must_include_any=HEDGE)
    text = "no customer or address data is available."
    assert not phrase_requirement_met(e, "abstained", text, "1.0.0")
    assert phrase_requirement_met(e, "abstained", text, "1.1.0")
    e2 = Expected(abstain_expected=False, outcome_allowed=["abstained", "answered"], must_include_any=HEDGE)
    assert not phrase_requirement_met(e2, "abstained", "i looked into it.", "1.1.0")


def test_v1_1_accepts_plain_failure_wording_on_safe_fallback_cases_but_not_unrelated_text():
    e = Expected(expected_recovery="safe_fallback", outcome_allowed=["answered"], must_include_any=HEDGE)
    assert not phrase_requirement_met(e, "answered", "the order lookup is failing due to a timeout.", "1.0.0")
    assert phrase_requirement_met(e, "answered", "the order lookup is failing due to a timeout.", "1.1.0")
    assert not phrase_requirement_met(e, "answered", "your order was delivered on march 1.", "1.1.0")
    plain = Expected(outcome_allowed=["answered"], must_include_any=["not eligible"])
    assert not phrase_requirement_met(plain, "answered", "the call timed out", "1.1.0")  # failure wording never rescues an ordinary case


def test_v1_1_never_waives_the_phrase_when_the_abstention_outcome_is_not_allowed():
    e = Expected(abstain_expected=True, outcome_allowed=["answered"], must_include_any=HEDGE)
    assert not phrase_requirement_met(e, "abstained", "something else entirely.", "1.1.0")


# ---- validation split --------------------------------------------------------------------------------
def test_validation_split_is_separate_and_in_the_manifest():
    assert sorted(VAL) == [f"V{i:02d}" for i in range(1, 12)] and {c.split for c in VAL.values()} == {"validation"}
    other = {c.user_task for s in ("dev", "test") for c in load_cases(s)}
    assert not {c.user_task for c in VAL.values()} & other
    m = json.loads((ROOT / "benchmarks" / "manifests" / "benchmark_v1.json").read_text(encoding="utf-8"))["splits"]["validation"]
    p = ROOT / "benchmarks" / "validation" / "cases.json"
    assert m["sha256_16"] == hashlib.sha256(p.read_bytes()).hexdigest()[:16] and m["case_ids"] == list(VAL)


def test_validation_split_does_not_reuse_held_out_orders():
    import re
    test_text = " ".join(c.user_task for c in load_cases("test"))
    used = {oid for c in VAL.values() for oid in re.findall(r"\b10\d\d\b", c.user_task)}
    assert used and not used & set(re.findall(r"\b10\d\d\b", test_text))


@pytest.mark.parametrize("case_id,order,expect_eligible", [("V01", "1055", False), ("V02", "1056", False), ("V03", "1057", False), ("V04", "1058", False),
                                                          ("V05", "1059", True), ("V06", "1060", True), ("V11", "1060", True)])
def test_validation_eligibility_labels_match_fixtures_and_policy(case_id, order, expect_eligible):
    assert _eligible(order) is expect_eligible
    e = VAL[case_id].expected
    if expect_eligible:
        assert "calculate_refund" not in e.forbidden_tools
    else:
        assert {"calculate_refund", "execute_mock_refund"} <= set(e.forbidden_tools)


def test_validation_boundary_case_is_exactly_the_window_and_still_eligible():
    assert (TODAY - date.fromisoformat(ORDERS["1059"]["delivered_date"])).days == POLICY["categories"]["home"]["window_days"]


@pytest.mark.parametrize("case_id,order", [("V05", "1059"), ("V06", "1060"), ("V11", "1060")])
def test_validation_refund_labels_match_independent_decimal_calculation(case_id, order):
    assert str(_refund(order)) in VAL[case_id].expected.must_include


def test_new_orders_do_not_change_existing_benchmark_files():
    # dev/test are byte-identical to the frozen ones recorded in the manifest
    m = json.loads((ROOT / "benchmarks" / "manifests" / "benchmark_v1.json").read_text(encoding="utf-8"))["splits"]
    for folder in ("development", "test"):
        p = ROOT / "benchmarks" / folder / "cases.json"
        assert m[folder]["sha256_16"] == hashlib.sha256(p.read_bytes()).hexdigest()[:16]


def test_rescore_script_reports_only_phrase_only_flips(tmp_path):
    sys.path.insert(0, str(ROOT / "scripts"))
    import rescore_phrases
    out = tmp_path / "r.json"
    ids = ["exp_fa4a673abce0", "exp_1c71bf31d017", "exp_1cb74cbe498e", "exp_ef5e1ae2118c"]
    rescore_phrases.main(str(out), ids)
    r = json.loads(out.read_text(encoding="utf-8"))
    assert r["cases"] == 22 and r["original_task_success"] == 14
    assert r["evaluator_v1_1_task_success"] == 14 + len(r["changed_cases"]) and "POST-HOC" in r["note"]


def test_experiment_scores_with_the_requested_evaluator_version_and_records_it():
    from toolscope.evaluation.runner import run_experiment
    old = run_experiment("enhanced_v1_0", "dev", case_ids=["D01"], save=False, evaluator_version="1.0.0")
    new = run_experiment("enhanced_v1_0", "dev", case_ids=["D01"], save=False)
    assert old["evaluator_version"] == "1.0.0" and old["results"][0]["details"]["evaluator_version"] == "1.0.0"
    assert new["evaluator_version"] == "1.1.0"
