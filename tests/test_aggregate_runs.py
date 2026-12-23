import json
import sys

import pytest

from toolscope.scenarios.loader import ROOT

sys.path.insert(0, str(ROOT / "scripts"))
import aggregate_runs  # noqa: E402


def exp(path, eid, results, agent="enhanced", version="1.1.0", model="m", **extra):
    rows = [{"case_id": c, "status": st, "error": err, "metrics": {"task_success": ok}} for c, st, ok, err in results]
    (path / f"{eid}.json").write_text(json.dumps({"experiment_id": eid, "agent": agent, "agent_config": {"version": version}, "split": "test",
                                                   "engine": "gemini", "model": model, "results": rows, **extra}), encoding="utf-8")


def test_flaky_cases_and_run_spread(tmp_path):
    exp(tmp_path, "a", [("T01", "completed", True, None), ("T02", "completed", False, None), ("T03", "completed", True, None)])
    exp(tmp_path, "b", [("T01", "completed", True, None), ("T02", "completed", True, None), ("T03", "completed", True, None)])
    r = aggregate_runs.aggregate([["a"], ["b"]], tmp_path)
    assert r["flaky_cases"] == ["T02"]
    assert r["task_success_across_complete_runs"] == {"n": 2, "min": 2, "max": 3, "mean": 2.5, "stdev": 0.71}
    assert r["per_case"]["T01"] == {"runs_counted": 2, "passed": 2, "flaky": False}


def test_infrastructure_errors_are_excluded_not_counted_as_failures(tmp_path):
    exp(tmp_path, "a", [("T01", "completed", True, None), ("T02", "error", False, "RATE_LIMIT")])
    exp(tmp_path, "b", [("T01", "completed", True, None), ("T02", "completed", True, None)])
    r = aggregate_runs.aggregate([["a"], ["b"]], tmp_path)
    assert r["runs"][0]["complete"] is False and r["task_success_across_complete_runs"]["n"] == 1
    assert r["per_case"]["T02"] == {"runs_counted": 1, "passed": 1, "flaky": False}
    assert r["excluded_not_failures"] == [{"run": 1, "case_id": "T02", "why": "RATE_LIMIT"}]


def test_batches_of_one_run_are_joined_and_a_later_completed_case_replaces_an_errored_one(tmp_path):
    exp(tmp_path, "a1", [("T01", "completed", True, None), ("T02", "error", False, "BUDGET_EXCEEDED")])
    exp(tmp_path, "a2", [("T02", "completed", False, None)])
    r = aggregate_runs.aggregate([["a1", "a2"]], tmp_path)
    assert r["runs"][0]["complete"] and r["runs"][0]["task_success"] == 1 and r["excluded_not_failures"] == []


def test_refuses_to_mix_agent_versions_or_models(tmp_path):
    exp(tmp_path, "a", [("T01", "completed", True, None)], version="1.0.0")
    exp(tmp_path, "b", [("T01", "completed", True, None)], version="1.1.0")
    with pytest.raises(SystemExit):
        aggregate_runs.aggregate([["a"], ["b"]], tmp_path)
    exp(tmp_path, "c", [("T01", "completed", True, None)], model="other")
    with pytest.raises(SystemExit):
        aggregate_runs.aggregate([["b"], ["c"]], tmp_path)


def test_same_config_under_a_different_agent_id_combines_but_evaluator_or_tool_changes_do_not(tmp_path):
    ok = [("T01", "completed", True, None)]
    exp(tmp_path, "orig", ok, agent="enhanced", version="1.0.0")                 # saved before evaluator versions were recorded (= 1.0.0)
    exp(tmp_path, "rep", ok, agent="enhanced_v1_0", version="1.0.0", evaluator_version="1.0.0")
    assert aggregate_runs.aggregate([["orig"], ["rep"]], tmp_path)["configuration"]["evaluator_version"] == "1.0.0"
    exp(tmp_path, "new_eval", ok, version="1.0.0", evaluator_version="1.1.0")
    with pytest.raises(SystemExit):
        aggregate_runs.aggregate([["orig"], ["new_eval"]], tmp_path)
    exp(tmp_path, "guarded", ok, version="1.0.0", tool_manifest_hash="other")
    exp(tmp_path, "plain", ok, version="1.0.0", tool_manifest_hash="base")
    with pytest.raises(SystemExit):
        aggregate_runs.aggregate([["plain"], ["guarded"]], tmp_path)
