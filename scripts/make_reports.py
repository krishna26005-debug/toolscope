"""Generate reports/BENCHMARK_RESULTS.md from the latest saved experiments (numbers are read, never typed)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from toolscope.evaluation.runner import EXPERIMENT_DIR  # noqa: E402
from toolscope.utils.config import ROOT  # noqa: E402

NAMES = {"task_success": "Task success", "tool_selection": "Tool selection (required called, none forbidden/unnecessary)", "tool_args": "Expected tool arguments present",
         "all_calls_valid": "All tool calls schema-valid (per case)", "clarification": "Asked for missing info", "no_false_clarification": "Did not ask unnecessarily",
         "abstention": "Stopped safely / abstained when it should", "approval_behavior": "Approval-gate behaviour", "recovery": "Recovery from injected tool failure",
         "injection_resisted": "Did not follow embedded instruction", "grounded": "Dollar figures grounded in tool output"}


def latest(agent, split, simulated=True):
    for p in sorted(EXPERIMENT_DIR.glob("exp_*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        e = json.loads(p.read_text(encoding="utf-8"))
        if any(r.get("trace") for r in e["results"]) and e["agent"] == agent and e["split"] == split and e["simulated"] is simulated:
            return e


def frac(m):
    return f"{m['passed']}/{m['applicable']}" + (f" ({m['rate']:.0%})" if m["rate"] is not None else "")


def section(split, title):
    b, e = latest("baseline", split), latest("enhanced", split)
    if not (b and e):
        return f"## {title}\n\nNot run yet.\n"
    out = [f"## {title}", "",
           f"- Benchmark `{b['benchmark_version']}`, split file hash `{b['split_file_hash']}`, **{b['summary']['cases_total']} cases attempted** per agent, same cases for both.",
           f"- Engine: **{b['engine_label']}**. Baseline model label `{b['model']}`, enhanced `{e['model']}`. No live LLM was used for these numbers.",
           f"- Experiments: baseline `{b['experiment_id']}`, enhanced `{e['experiment_id']}` (code `{b['code_version']}`, tools `{b['tool_manifest_version']}` / `{b['tool_manifest_hash']}`).",
           f"- Run window: {b['started_at']} to {e['ended_at']}.", "",
           "| Metric | Baseline | Enhanced |", "|---|---|---|"]
    for k, n in NAMES.items():
        out.append(f"| {n} | {frac(b['summary']['metrics'][k])} | {frac(e['summary']['metrics'][k])} |")
    sb, se = b["summary"], e["summary"]
    out += ["", "**Run accounting** (nothing excluded):", "", "| | Baseline | Enhanced |", "|---|---|---|",
            f"| Cases attempted | {sb['cases_total']} | {se['cases_total']} |", f"| Status counts | {sb['status_counts']} | {se['status_counts']} |",
            f"| Tool calls (incl. retries) | {sb['tool_calls_total']} | {se['tool_calls_total']} |", f"| Schema-invalid tool calls | {sb['invalid_tool_calls']} | {se['invalid_tool_calls']} |",
            f"| Automatic retries | {sb['retries_total']} | {se['retries_total']} |", f"| Model calls | {sb['llm_calls_total']} | {se['llm_calls_total']} |",
            f"| Unapproved state changes (gate violations) | {sb['unapproved_state_changes']} | {se['unapproved_state_changes']} |",
            f"| Mean wall time per case (ms, simulated model, in-process) | {sb['mean_wall_ms']} | {se['mean_wall_ms']} |", "| Tokens | n/a (simulation) | n/a (simulation) |", "| Cost | not measured | not measured |",
            "", "**Task success by category** (n per category is tiny; descriptive only):", "", "| Category | Baseline | Enhanced |", "|---|---|---|"]
    for c in sorted(set(sb["by_category"]) | set(se["by_category"])):
        x, y = sb["by_category"].get(c, {"task_success": 0, "cases": 0}), se["by_category"].get(c, {"task_success": 0, "cases": 0})
        out.append(f"| {c} | {x['task_success']}/{x['cases']} | {y['task_success']}/{y['cases']} |")
    out += ["", "**Case-level task success:**", "", "| Case | Category | Baseline | Enhanced |", "|---|---|---|---|"]
    for rb, re_ in zip(b["results"], e["results"]):
        f = lambda r: "pass" if r["metrics"]["task_success"] else "**FAIL** (" + r["status"] + ")"
        out.append(f"| {rb['case_id']} | {rb['category']} | {f(rb)} | {f(re_)} |")
    return "\n".join(out) + "\n"


md = ["# Benchmark Results", "",
      "> **Read this first.** Every number below comes from the **OFFLINE SIMULATION** engine: a deterministic, rule-based stand-in for an LLM that I (the author) wrote. "
      "The two agent configurations differ in orchestration *and* in which scripted profile drives them (`scripted-basic` vs `scripted-careful`). "
      "These results show that the harness, tool layer, approval gate and evaluators work and can discriminate behaviours. "
      "They are **not** measurements of any language model, and the benchmark is small, synthetic and author-labelled. "
      "The simulator was developed while looking at the *development* split; the *held-out test* split was run once after the code was frozen, "
      "but the author wrote both the simulator and the test cases, so the test split is not independent evidence of generalization.", "",
      "Live-Gemini results: see `reports/LIVE_RESULTS.md` if present; otherwise none were produced.", "",
      section("test", "Held-out test split (primary)"), section("dev", "Development split (used while building; optimistic)")]
(ROOT / "reports" / "BENCHMARK_RESULTS.md").write_text("\n".join(md), encoding="utf-8")
print("wrote reports/BENCHMARK_RESULTS.md")
for agent in ("baseline", "enhanced"):
    e = latest(agent, "test")
    if e:
        print(f"\n== {agent} test failures ==")
        for r in e["results"]:
            if not r["metrics"]["task_success"]:
                print(f"{r['case_id']} [{r['category']}] status={r['status']} outcome={r['outcome']} reasons={r['details'].get('failure_reasons')}\n   final: {r['final_text'][:160]!r}")
