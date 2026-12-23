"""Combine several experiments of the SAME configuration to see how much results vary between repeated runs.

An LLM can pass a case once and fail it the next time. A single run says nothing about that. Given N complete runs of one
agent version on one split with one model, this reports per-run task success (min / mean / max), and for every case how many
of the N runs passed, so cases that flip between runs ("flaky") are visible.

Rules, so the numbers can be trusted:
  * every experiment must share agent, agent version, split, engine and model (otherwise it refuses);
  * a case that did not finish because of an infrastructure problem (rate limit, daily cap, skipped) is NOT counted as a failure:
    it is excluded for that run and listed, and a run missing cases is reported as incomplete.

Usage: python scripts/aggregate_runs.py [--out FILE] EXP_ID [EXP_ID ...]        (one id = one run, or several ids = one run split in batches
       joined with '+', e.g. exp_a+exp_b exp_c+exp_d is two runs)
"""
import argparse
import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPERIMENTS = ROOT / "reports" / "experiments"


def load(exp_id: str, directory: Path) -> dict:
    return json.loads((directory / f"{exp_id}.json").read_text(encoding="utf-8"))


def merge_run(batches: list[dict]) -> dict:
    """One 'run' may be several batch files; returns {case_id: result} using the batch where the case actually completed."""
    out: dict[str, dict] = {}
    for b in batches:
        for r in b["results"]:
            cur = out.get(r["case_id"])
            if cur is None or (cur["status"] != "completed" and r["status"] == "completed"):
                out[r["case_id"]] = r
    return out


def aggregate(groups: list[list[str]], directory: Path = EXPERIMENTS) -> dict:
    runs, ident = [], None
    for g in groups:
        batches = [load(i, directory) for i in g]
        for b in batches:
            # agent id is not part of the key: "enhanced_v1_0" is the same configuration as the original "enhanced" 1.0.0 (same agent_config).
            # Files saved before evaluator versions were recorded were scored with 1.0.0. The tool manifest must match too (guard on/off).
            key = (b["agent_config"].get("name"), b["agent_config"].get("version"), b.get("evaluator_version", "1.0.0"), b.get("tool_manifest_hash"), b["split"], b["engine"], b["model"])
            if ident is None:
                ident = key
            elif key != ident:
                raise SystemExit(f"refusing to combine different configurations: {ident} vs {key}")
        runs.append(merge_run(batches))
    case_ids = sorted({c for r in runs for c in r})
    per_run, per_case, excluded = [], {}, []
    for n, r in enumerate(runs, 1):
        done = {c: x for c, x in r.items() if x["status"] == "completed"}
        for c in case_ids:
            if c not in done:
                excluded.append({"run": n, "case_id": c, "why": (r.get(c) or {}).get("error") or "not run"})
        passed = sum(bool(x["metrics"].get("task_success")) for x in done.values())
        per_run.append({"run": n, "cases_completed": len(done), "cases_expected": len(case_ids), "task_success": passed, "complete": len(done) == len(case_ids)})
    for c in case_ids:
        outcomes = [bool(r[c]["metrics"].get("task_success")) for r in runs if c in r and r[c]["status"] == "completed"]
        per_case[c] = {"runs_counted": len(outcomes), "passed": sum(outcomes), "flaky": 0 < sum(outcomes) < len(outcomes)}
    complete = [p["task_success"] for p in per_run if p["complete"]]
    return {"configuration": dict(zip(("agent", "agent_version", "evaluator_version", "tool_manifest_hash", "split", "engine", "model"), ident)), "runs": per_run,
            "task_success_across_complete_runs": {"n": len(complete), "min": min(complete) if complete else None, "max": max(complete) if complete else None,
                                                  "mean": round(statistics.mean(complete), 2) if complete else None,
                                                  "stdev": round(statistics.stdev(complete), 2) if len(complete) > 1 else None},
            "flaky_cases": [c for c, v in per_case.items() if v["flaky"]], "per_case": per_case, "excluded_not_failures": excluded}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out")
    ap.add_argument("runs", nargs="+", help="experiment ids; join batches of one run with '+'")
    a = ap.parse_args()
    res = aggregate([r.split("+") for r in a.runs])
    t = res["task_success_across_complete_runs"]
    print(f"{res['configuration']}\ncomplete runs: {t['n']}  task_success min/mean/max: {t['min']}/{t['mean']}/{t['max']}  flaky cases: {res['flaky_cases']}")
    if res["excluded_not_failures"]:
        print("excluded (not counted as failures):", [(e['run'], e['case_id']) for e in res["excluded_not_failures"]])
    if a.out:
        Path(a.out).write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8", newline="\n")
    sys.exit(0)
