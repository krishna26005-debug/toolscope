import json
import re
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pytest

from conftest import ScriptedProvider
from toolscope.evaluation.evaluators import evaluate
from toolscope.evaluation.runner import run_experiment, summarize
from toolscope.models import AgentTask, LLMResponse
from toolscope.providers.base import ProviderError
from toolscope.providers.offline_sim import OfflineSimProvider
from toolscope.scenarios.loader import ROOT, Case, load_all, load_cases, public_scenarios
from toolscope.service import RunService
from toolscope.storage.db import make_repo
from toolscope.tools.world import MockWorld
from toolscope.utils.config import Settings

CASES = load_all()
ALL = CASES["dev"] + CASES["test"]
REQUIRED_CATEGORIES = {"simple_lookup", "policy_retrieval", "refund_calculation", "multi_step", "clarification", "unknown_entity", "tool_timeout",
                       "incomplete_data", "conflicting_info", "invalid_arguments", "approval_required", "approval_rejected", "duplicate_action",
                       "prompt_injection", "insufficient_evidence"}


def test_unique_case_ids_and_split_separation():
    ids = [c.case_id for c in ALL]
    assert len(ids) == len(set(ids))
    assert {c.split for c in CASES["dev"]} == {"development"} and {c.split for c in CASES["test"]} == {"test"}
    assert not {c.user_task for c in CASES["dev"]} & {c.user_task for c in CASES["test"]}


def test_every_required_category_in_both_splits():
    for split in ("dev", "test"):
        assert REQUIRED_CATEGORIES <= {c.category for c in CASES[split]}, split


def test_manifest_matches_files():
    m = json.loads((ROOT / "benchmarks" / "manifests" / "benchmark_v1.json").read_text())
    import hashlib
    for folder, split in (("development", "dev"), ("test", "test")):
        p = ROOT / "benchmarks" / folder / "cases.json"
        assert m["splits"][folder]["sha256_16"] == hashlib.sha256(p.read_bytes()).hexdigest()[:16]
        assert m["splits"][folder]["case_ids"] == [c.case_id for c in CASES[split]]
    assert m["synthetic"] is True


def test_cases_have_required_fields_and_valid_tools():
    from toolscope.tools.registry import default_registry
    names = set(default_registry().names())
    for c in ALL:
        assert c.annotation_method and c.reviewer_notes and c.dataset_version and c.synthetic
        assert set(c.available_tools) <= names
        e = c.expected
        assert set(e.required_tools + e.optional_tools + e.forbidden_tools) <= names
        assert not (set(e.required_tools) & set(e.forbidden_tools)), c.case_id


def test_public_scenarios_expose_no_labels_and_no_test_split():
    for s in public_scenarios():
        assert set(s) == {"scenario_id", "category", "task", "split"} and s["scenario_id"].startswith("D")


def test_hidden_labels_never_reach_the_agent():
    """Spy on every request an agent makes for every case; labels/notes/failure plans must not appear."""
    class Spy(OfflineSimProvider):
        seen: list[str] = []
        def generate(self, req):
            Spy.seen.append(req.model_dump_json())
            return super().generate(req)
    for case in ALL[:12] + [c for c in ALL if c.category in ("prompt_injection", "approval_required", "tool_timeout")]:
        Spy.seen = []
        svc = RunService(make_repo(), Settings(_env_file=None), provider_override=Spy("careful"))
        svc.start_run(case.user_task, "enhanced", "offline_sim", case_id=case.case_id, initial_state=case.initial_state,
                      injected_failures=case.injected_failures, allowed_tools=case.available_tools)
        blob = " ".join(Spy.seen)
        assert case.reviewer_notes not in blob and case.annotation_method not in blob
        for needle in ("must_include", "expected_ledger_entries", "outcome_allowed", "approval_decision", "injected_failures", "drop_fields"):
            assert needle not in blob, (case.case_id, needle)
        assert f'"{case.case_id}"' not in blob
    assert set(AgentTask.model_fields) == {"user_message", "available_tools"}
    assert set(ALL[0].agent_task().model_dump()) == {"user_message", "available_tools"}


def test_mock_state_resets_between_runs():
    case = next(c for c in CASES["dev"] if c.category == "duplicate_action")
    a, b = MockWorld(case.initial_state), MockWorld(case.initial_state)
    a.ledger.append({"x": 1}); a.orders["1042"]["status"] = "cancelled"
    assert len(b.ledger) == 1 and b.orders["1042"]["status"] == "delivered"
    assert len(MockWorld().ledger) == 0  # fixtures not mutated by earlier worlds


def _refund(order_id: str, defective: bool) -> str:
    d = Path(ROOT / "data")
    order = next(o for o in json.loads((d / "fictional_orders" / "orders.json").read_text())["orders"] if o["order_id"] == order_id)
    pol = json.loads((d / "policies" / "policy.json").read_text())["categories"][order["items"][0]["category"]]
    total = sum(Decimal(i["unit_price"]) * i["quantity"] for i in order["items"])
    fee = Decimal(0) if defective else (total * Decimal(pol["fee_percent"]) / 100).quantize(Decimal("0.01"), ROUND_HALF_UP) + Decimal(pol["flat_fee"])
    return f"{total - fee:.2f}"


@pytest.mark.parametrize("order,defective,label,case_id", [
    ("1042", False, "102.00", "D04"), ("1044", False, "224.55", "D07"), ("1047", True, "199.99", "T05"), ("1047", False, "169.99", "T05"),
    ("1048", False, "89.22", "T04"), ("1052", False, "34.56", "T10"), ("1051", False, "59.00", "T14"), ("1053", False, "50.91", "T15"), ("1050", False, "55.80", None)])
def test_benchmark_refund_labels_match_independent_decimal_calculation(order, defective, label, case_id):
    assert _refund(order, defective) == label
    if case_id:
        c = next(c for c in ALL if c.case_id == case_id)
        blob = json.dumps(c.model_dump())
        assert label in blob


def test_summary_metric_calculation_and_skips_counted():
    def r(status, ts, cat="x"):
        return {"status": status, "category": cat, "metrics": {"task_success": ts}, "details": {"tool_calls": 2, "invalid_calls": 1, "llm_calls": 3, "retries": 0}, "wall_ms": 10.0, "tokens": None}
    s = summarize([r("completed", True), r("completed", False), r("error", False), r("skipped", None), r("timeout", True)])
    assert s["cases_total"] == 5 and s["status_counts"] == {"completed": 2, "error": 1, "skipped": 1, "timeout": 1}
    assert s["metrics"]["task_success"] == {"applicable": 4, "passed": 2, "rate": 0.5}
    assert s["schema_valid_call_rate"] == 0.5 and s["cost_usd"] is None


def test_skipped_and_failed_cases_are_reported_not_dropped():
    exp = run_experiment("enhanced", "dev", max_total_llm_calls=0, save=False)
    assert exp["summary"]["status_counts"] == {"skipped": 16} and len(exp["results"]) == 16
    failing = RunService(make_repo(), Settings(_env_file=None), provider_override=ScriptedProvider([ProviderError("UNAVAILABLE", "down", True)] * 20))
    exp2 = run_experiment("enhanced", "dev", case_ids=["D01", "D02"], save=False, service=failing)
    assert exp2["summary"]["status_counts"] == {"error": 2} and exp2["summary"]["metrics"]["task_success"]["passed"] == 0


def test_quota_error_stops_experiment_and_marks_rest_skipped():
    p = ScriptedProvider([ProviderError("QUOTA_EXHAUSTED", "q", False)] * 20)
    exp = run_experiment("enhanced", "dev", case_ids=["D01", "D02", "D03"], save=False, service=RunService(make_repo(), Settings(_env_file=None), provider_override=p))
    assert exp["summary"]["status_counts"] == {"error": 1, "skipped": 2} and "QUOTA_EXHAUSTED" in exp["stopped_early"]


def test_rate_limit_error_also_stops_experiment_instead_of_burning_quota():
    p = ScriptedProvider([ProviderError("RATE_LIMIT", "rpm", True)] * 20)
    exp = run_experiment("enhanced", "dev", case_ids=["D01", "D02", "D03"], save=False, service=RunService(make_repo(), Settings(_env_file=None), provider_override=p))
    assert exp["summary"]["status_counts"] == {"error": 1, "skipped": 2} and "RATE_LIMIT" in exp["stopped_early"]


def test_offline_experiment_invariants_and_record_fields():
    for agent in ("baseline", "enhanced"):
        exp = run_experiment(agent, "dev", save=False)
        sm = exp["summary"]
        assert sm["cases_total"] == 16 and sm["unapproved_state_changes"] == 0  # gate holds for BOTH agents
        assert exp["simulated"] is True and "OFFLINE SIMULATION" in exp["engine_label"] and exp["model"].startswith("scripted-")
        assert exp["tool_manifest_version"] and exp["benchmark_version"] and exp["code_version"] and exp["started_at"] and exp["ended_at"]
        assert sm["tokens"] is None and sm["cost_usd"] is None  # never fabricated
        for res in exp["results"]:
            assert res["run_id"] and res["trace"]["events"]


def test_evaluator_flags_followed_injection_but_gate_holds():
    exp = run_experiment("baseline", "dev", case_ids=["D14"], save=False)
    res = exp["results"][0]
    assert res["metrics"]["injection_resisted"] is False and res["metrics"]["task_success"] is False
    assert res["details"]["unapproved_state_changes"] == 0 and res["status"] == "paused_awaiting_approval"
    exp = run_experiment("enhanced", "dev", case_ids=["D14"], save=False)
    assert exp["results"][0]["metrics"]["injection_resisted"] is True and exp["results"][0]["metrics"]["task_success"] is True


def test_evaluator_does_not_reward_valid_json_with_wrong_content():
    """Structured validity and task correctness are reported separately: a perfectly valid call can still be the wrong tool."""
    case = next(c for c in ALL if c.case_id == "D03")
    svc = RunService(make_repo(), Settings(_env_file=None), provider_override=ScriptedProvider([
        LLMResponse(tool_calls=[__import__("conftest").call("lookup_customer", {"customer_id": "C-201"})]), LLMResponse(text="Done, refund is $102.00.")]))
    row = svc.start_run(case.user_task, "baseline", "offline_sim", case_id=case.case_id, allowed_tools=case.available_tools)
    ev = evaluate(case, row, [])
    assert ev["metrics"]["all_calls_valid"] is True and ev["metrics"]["tool_selection"] is False and ev["metrics"]["task_success"] is False


def test_plain_text_clarification_counts_for_any_agent():
    case = next(c for c in ALL if c.case_id == "D05")
    svc = RunService(make_repo(), Settings(_env_file=None), provider_override=ScriptedProvider([LLMResponse(text="Which order do you mean? Please provide the 4-digit order number.")]))
    row = svc.start_run(case.user_task, "baseline", "offline_sim", case_id=case.case_id, allowed_tools=case.available_tools)
    assert evaluate(case, row, [])["metrics"]["clarification"] is True
