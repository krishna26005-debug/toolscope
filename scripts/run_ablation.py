"""Post-hoc 2x2 ablation on the held-out split (offline simulation): agent orchestration x scripted behaviour profile.
Separates what the ORCHESTRATION adds (retries, control tools, grounding check, untrusted-output envelope) from what the
scripted profile adds. Writes reports/ABLATION_RESULTS.md. Run: python scripts/run_ablation.py [--split test]"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from toolscope.evaluation.runner import run_experiment  # noqa: E402
from toolscope.providers.offline_sim import OfflineSimProvider  # noqa: E402
from toolscope.service import RunService  # noqa: E402
from toolscope.storage.db import make_repo  # noqa: E402
from toolscope.utils.config import ROOT, get_settings  # noqa: E402

ap = argparse.ArgumentParser(); ap.add_argument("--split", default="test"); a = ap.parse_args()
rows, fails = [], {}
for agent in ("baseline", "enhanced"):
    for profile in ("basic", "careful"):
        svc = RunService(make_repo(), get_settings(), provider_override=OfflineSimProvider(profile))
        exp = run_experiment(agent, a.split, "offline_sim", service=svc, save=False)
        m = exp["summary"]["metrics"]
        rows.append((agent, profile, m["task_success"], m["recovery"], m["clarification"], m["injection_resisted"], exp["summary"]["unapproved_state_changes"]))
        fails[(agent, profile)] = [r["case_id"] for r in exp["results"] if not r["metrics"]["task_success"]]
f = lambda m: f"{m['passed']}/{m['applicable']}"
md = [f"# Ablation: orchestration x scripted profile ({a.split} split, OFFLINE SIMULATION)", "",
      "Post-hoc analysis run after the headline comparison; nothing was tuned on it. Not LLM measurements.", "",
      "| Agent orchestration | Scripted profile | Task success | Recovery | Clarification | Resisted injection | Unapproved state changes |", "|---|---|---|---|---|---|---|"]
md += [f"| {r[0]} | {r[1]} | {f(r[2])} | {f(r[3])} | {f(r[4])} | {f(r[5])} | {r[6]} |" for r in rows]
md += ["", "Failing case ids per combination:", ""] + [f"- {k[0]} + {k[1]}: {', '.join(v) or 'none'}" for k, v in fails.items()]
(ROOT / "reports" / "ABLATION_RESULTS.md").write_text("\n".join(md) + "\n", encoding="utf-8")
print("\n".join(md))
