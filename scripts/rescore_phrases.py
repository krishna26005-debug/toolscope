"""Post-hoc re-score of saved experiments under evaluator v1.1.0 (phrase check only).

Saved experiments do not keep the full run state, so only one thing can be re-checked honestly: results whose ONLY
failure reason was "none of must_include_any present". Those are re-evaluated with the v1.1.0 phrase rule using the
saved outcome and final text. Every other result keeps its original score.

This is a labelled post-hoc analysis, NOT a replacement for the original scores: the evaluator was changed after the
failures were seen. Original numbers stay the headline; this shows how much of the gap is scorer wording.

Usage: python scripts/rescore_phrases.py OUT.json EXP_ID [EXP_ID ...]
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from toolscope.evaluation.evaluators import EVALUATOR_VERSION, phrase_requirement_met  # noqa: E402
from toolscope.scenarios.loader import load_cases  # noqa: E402

PHRASE_ONLY = ["none of must_include_any present"]


def main(out: str, ids: list[str]) -> None:
    cases = {c.case_id: c for c in load_cases("test")}
    rows, original, rescored = [], 0, 0
    for exp_id in ids:
        exp = json.loads((ROOT / "reports" / "experiments" / f"{exp_id}.json").read_text(encoding="utf-8"))
        assert exp["split"] == "test", "rescoring is defined for the held-out test split"
        for r in exp["results"]:
            if r["status"] == "skipped":
                continue
            was = bool(r["metrics"].get("task_success"))
            now = was
            if not was and r["details"].get("failure_reasons") == PHRASE_ONLY:
                now = phrase_requirement_met(cases[r["case_id"]].expected, r["outcome"] or "", (r["final_text"] or "").lower(), EVALUATOR_VERSION)
            original += was
            rescored += now
            rows.append({"case_id": r["case_id"], "experiment": exp_id, "original_success": was, "evaluator_v1_1_success": now, "changed": was != now})
    n = len(rows)
    assert len({r["case_id"] for r in rows}) == n, "a case appears in more than one experiment; pass only the batches that count"
    result = {"note": "POST-HOC re-score (phrase check only) under evaluator %s; original scores remain the headline." % EVALUATOR_VERSION,
              "experiments": ids, "cases": n, "original_task_success": original, "evaluator_v1_1_task_success": rescored,
              "changed_cases": [r["case_id"] for r in rows if r["changed"]], "rows": rows}
    Path(out).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"{n} cases: original {original}/{n}, evaluator v{EVALUATOR_VERSION} {rescored}/{n}; changed: {result['changed_cases']}")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2:])
