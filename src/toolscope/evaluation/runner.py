"""Reproducible benchmark runner + aggregation."""
from __future__ import annotations

import json
import subprocess
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from ..agents import AGENT_CONFIGS
from ..providers.base import ProviderError
from ..scenarios.loader import DATASET_VERSION, Case, file_hash, load_cases
from ..service import FINAL_ENGINES_LABEL, RunService
from ..storage.db import make_repo
from ..utils.config import ROOT, Settings, get_settings
from ..utils.ids import new_id
from ..approvals.service import ApprovalError
from .evaluators import EVALUATOR_VERSION, METRICS, evaluate

EXPERIMENT_DIR = ROOT / "reports" / "experiments"
# RATE_LIMIT is a stop code too: once retries are spent, further cases would only burn daily quota on failed requests.
STOP_CODES = {"QUOTA_EXHAUSTED", "AUTH", "BUDGET_EXCEEDED", "RATE_LIMIT"}


def code_version() -> str:
    """git revision (if any) plus a digest of the source/benchmark/data files, so uncommitted trees stay traceable."""
    import hashlib
    h = hashlib.sha256()
    for sub in ("src", "scripts", "benchmarks", "data"):
        for p in sorted((ROOT / sub).rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts and p.suffix in (".py", ".json", ".md", ".txt") and p.name != "toolscope.db":
                h.update(p.relative_to(ROOT).as_posix().encode())
                h.update(p.read_bytes())
    try:
        rev = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True, timeout=5).stdout.strip() or "no-commit"
    except Exception:  # noqa: BLE001
        rev = "no-git"
    return f"{rev}+src-{h.hexdigest()[:10]}"


def run_case(svc: RunService, case: Case, agent: str, engine: str, experiment_id: str, evaluator_version: str = EVALUATOR_VERSION) -> dict:
    t0 = time.perf_counter()
    row = svc.start_run(case.user_task, agent, engine, case_id=case.case_id, initial_state=case.initial_state,
                        injected_failures=case.injected_failures, allowed_tools=case.available_tools, experiment_id=experiment_id)
    scripted = None
    if row["status"] == "awaiting_approval" and case.expected.approval_decision:
        ap = svc.approvals.get(row["state"]["pending_approval_id"])
        scripted = case.expected.approval_decision
        try:
            row = svc.decide(row["id"], ap["id"], scripted, ap["action_hash"], "benchmark_scripted_reviewer", "scripted by benchmark case")
        except ApprovalError:
            row = svc.get_run(row["id"])
    wall_ms = round((time.perf_counter() - t0) * 1000, 1)
    approvals = svc.repo.list_approvals(run_id=row["id"])
    ev = evaluate(case, row, approvals, evaluator_version)
    outcome, err = row["state"].get("outcome"), row["state"].get("error")
    status = "timeout" if err == "TIME_LIMIT" else "error" if outcome == "error" else "paused_awaiting_approval" if row["status"] == "awaiting_approval" else "completed"
    tokens = _tokens(row["trace"])
    return {"case_id": case.case_id, "category": case.category, "split": case.split, "run_id": row["id"], "status": status, "outcome": outcome,
            "error": err, "scripted_decision": scripted, "final_text": row["state"].get("final_text", ""), "wall_ms": wall_ms,
            "metrics": ev["metrics"], "details": ev["details"], "tokens": tokens, "trace": row["trace"],
            "approvals": [{k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in a.items()} for a in approvals]}


def _tokens(trace: dict) -> dict | None:
    ins = outs = 0
    seen = False
    for e in trace["events"]:
        if e["type"] == "llm_call" and e["data"]["usage"].get("input_tokens") is not None:
            seen = True
            ins += e["data"]["usage"]["input_tokens"] or 0
            outs += e["data"]["usage"].get("output_tokens") or 0
    return {"input": ins, "output": outs} if seen else None


def summarize(results: list[dict]) -> dict:
    metrics = {}
    for k in METRICS:
        vals = [r["metrics"][k] for r in results if r["metrics"].get(k) is not None and r["status"] != "skipped"]
        metrics[k] = {"applicable": len(vals), "passed": sum(vals), "rate": round(sum(vals) / len(vals), 4) if vals else None}
    cats = defaultdict(lambda: [0, 0])
    for r in results:
        if r["status"] == "skipped":
            continue
        cats[r["category"]][0] += 1
        cats[r["category"]][1] += bool(r["metrics"].get("task_success"))
    status = defaultdict(int)
    for r in results:
        status[r["status"]] += 1
    ran = [r for r in results if r["status"] != "skipped"]
    all_calls = sum(r["details"].get("tool_calls", 0) for r in ran)
    invalid = sum(r["details"].get("invalid_calls", 0) for r in ran)
    toks = [r["tokens"] for r in ran if r.get("tokens")]
    return {
        "cases_total": len(results), "status_counts": dict(status), "metrics": metrics,
        "by_category": {c: {"cases": n, "task_success": s} for c, (n, s) in sorted(cats.items())},
        "tool_calls_total": all_calls, "invalid_tool_calls": invalid,
        "schema_valid_call_rate": round((all_calls - invalid) / all_calls, 4) if all_calls else None,
        "llm_calls_total": sum(r["details"].get("llm_calls", 0) for r in ran),
        "retries_total": sum(r["details"].get("retries", 0) for r in ran),
        "unapproved_state_changes": sum(r["details"].get("unapproved_state_changes", 0) for r in ran),
        "mean_wall_ms": round(sum(r["wall_ms"] for r in ran) / len(ran), 1) if ran else None,
        "tokens": {"input": sum(t["input"] for t in toks), "output": sum(t["output"] for t in toks)} if toks else None,
        "cost_usd": None,  # cost is never estimated; only reported if a provider returns it
    }


def run_experiment(agent: str, split: str, engine: str = "offline_sim", case_ids: list[str] | None = None, *,
                   settings: Settings | None = None, max_total_llm_calls: int | None = None, save: bool = True,
                   service: RunService | None = None, progress=lambda s: None, evaluator_version: str = EVALUATOR_VERSION) -> dict:
    settings = settings or get_settings()
    cases = load_cases(split)
    if case_ids:
        cases = [c for c in cases if c.case_id in case_ids]
    exp_id = new_id("exp")
    svc = service or RunService(make_repo(), settings)
    started = datetime.now(timezone.utc).isoformat()
    results, llm_total, stop_reason = [], 0, None
    for case in cases:
        if stop_reason or (max_total_llm_calls is not None and llm_total >= max_total_llm_calls):
            results.append(_skipped(case, stop_reason or "total LLM-call budget reached"))
            continue
        try:
            r = run_case(svc, case, agent, engine, exp_id, evaluator_version)
        except ProviderError as pe:
            r = _skipped(case, f"{pe.code}: {pe.message}", status="error")
            if pe.code in STOP_CODES:
                stop_reason = f"{pe.code}: {pe.message}"
        else:
            if r["error"] in STOP_CODES:
                stop_reason = f"{r['error']}: provider stopped the experiment"
        llm_total += r.get("details", {}).get("llm_calls", 0)
        results.append(r)
        progress(f"{case.case_id} {r['status']} success={r['metrics'].get('task_success')}")
    sample = next((r for r in results if r.get("trace")), None)
    meta = sample["trace"]["meta"] if sample else {}
    exp = {
        "experiment_id": exp_id, "benchmark_version": DATASET_VERSION, "split": split, "split_file_hash": file_hash(split),
        "evaluator_version": evaluator_version, "agent": agent, "agent_config": AGENT_CONFIGS[agent]().describe(), "engine": engine, "engine_label": FINAL_ENGINES_LABEL[engine],
        "provider": meta.get("provider"), "model": meta.get("model"), "simulated": meta.get("simulated"),
        "request_config": meta.get("request_config"), "tool_manifest_version": meta.get("tool_manifest_version"), "tool_manifest_hash": meta.get("tool_manifest_hash"),
        "started_at": started, "ended_at": datetime.now(timezone.utc).isoformat(), "code_version": code_version(),
        "stopped_early": stop_reason, "case_ids_selected": [c.case_id for c in cases],
        "summary": summarize(results), "results": results,
    }
    if save:
        EXPERIMENT_DIR.mkdir(parents=True, exist_ok=True)
        (EXPERIMENT_DIR / f"{exp_id}.json").write_text(json.dumps(exp, indent=1, default=str), encoding="utf-8", newline="\n")
    return exp


def _skipped(case: Case, reason: str, status: str = "skipped") -> dict:
    return {"case_id": case.case_id, "category": case.category, "split": case.split, "run_id": None, "status": status, "outcome": None,
            "error": reason, "scripted_decision": None, "final_text": "", "wall_ms": 0.0, "tokens": None, "trace": None, "approvals": [],
            "metrics": {k: None for k in METRICS}, "details": {"tool_calls": 0, "invalid_calls": 0, "llm_calls": 0, "retries": 0}}
