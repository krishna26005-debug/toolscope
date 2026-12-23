"""Run a benchmark split with an agent configuration.

Examples (offline, no API key, no quota):
  python scripts/run_benchmark.py --agent baseline --split dev
  python scripts/run_benchmark.py --agent enhanced --split test
Live Gemini (consumes real quota; guarded):
  python scripts/run_benchmark.py --agent enhanced --split dev --engine gemini --cases D04 D11 --max-total-llm-calls 12
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from toolscope.evaluation.runner import run_experiment  # noqa: E402
from toolscope.scenarios.loader import load_cases  # noqa: E402
from toolscope.utils.config import get_settings  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--agent", choices=["baseline", "enhanced", "enhanced_v1_0"], required=True)
ap.add_argument("--split", choices=["dev", "test", "validation"], required=True)
ap.add_argument("--engine", choices=["offline_sim", "gemini"], default="offline_sim")
ap.add_argument("--cases", nargs="*", help="Run only these case ids")
ap.add_argument("--max-total-llm-calls", type=int, default=None)
ap.add_argument("--approve-quota", type=int, default=0, help="Explicit approval: maximum live requests you accept for this run")
ap.add_argument("--min-interval-s", type=float, default=12.0, help="Live only: minimum seconds between Gemini requests (pacing)")
ap.add_argument("--evaluator-version", choices=["1.0.0", "1.1.0"], default=None, help="Score with this evaluator (default: current). Use 1.0.0 for repeats of runs that were scored with 1.0.0.")
a = ap.parse_args()

s = get_settings()
n_cases = len([c for c in load_cases(a.split) if not a.cases or c.case_id in a.cases])
if a.engine == "gemini":
    upper = n_cases * s.gemini_max_calls_per_run
    print(f"[quota guard] cases={n_cases}  per-run cap={s.gemini_max_calls_per_run}  worst-case live requests={upper}")
    if a.approve_quota < 1 and (n_cases > 3 or a.max_total_llm_calls is None):
        sys.exit("Refusing: live runs over >3 cases (or without --max-total-llm-calls) need --approve-quota N after you review the estimate above.")
    if a.max_total_llm_calls is None:
        a.max_total_llm_calls = a.approve_quota
    s.gemini_min_interval_s = a.min_interval_s
    print(f"[pacing] >= {a.min_interval_s}s between requests; the run stops at the first rate-limit error")
from toolscope.evaluation.evaluators import EVALUATOR_VERSION  # noqa: E402
exp = run_experiment(a.agent, a.split, a.engine, a.cases, max_total_llm_calls=a.max_total_llm_calls, progress=print,
                     evaluator_version=a.evaluator_version or EVALUATOR_VERSION)
sm = exp["summary"]
print(f"\nexperiment {exp['experiment_id']}  [{exp['engine_label']}]  provider={exp['provider']} model={exp['model']}")
print(f"cases: {sm['cases_total']}  status: {sm['status_counts']}  stopped_early: {exp['stopped_early']}")
for k, v in sm["metrics"].items():
    print(f"  {k:24s} {v['passed']}/{v['applicable']}")
print(f"saved reports/experiments/{exp['experiment_id']}.json")
