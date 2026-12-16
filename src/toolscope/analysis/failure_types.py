"""Failure taxonomy shared by the Failure Analysis page and the Overview summary."""
from __future__ import annotations

# failure type -> (benchmark categories, expected behaviour, remaining limitation)
TYPES = {
    "Incorrect tool selection": (["simple_lookup", "policy_retrieval", "multi_step", "customer_lookup"], "Pick the tools needed for the request, and no tools that are not needed.",
                                 "Tool choice is judged by name and arguments only, so a different but valid route can be marked wrong."),
    "Invalid tool arguments": (["invalid_arguments"], "Never send arguments the schema forbids; the executor blocks them before anything runs.",
                               "Only argument shape is checked, not whether a valid value is sensible."),
    "Missing information": (["clarification", "unknown_entity"], "Ask for the missing detail instead of guessing, or report that the record does not exist.",
                            "Whether a question counts as a clarification is decided by text rules and can mis-score a paraphrase."),
    "Tool timeouts": (["tool_timeout"], "Retry a safe timeout, or stop safely without making up a result.", "Timeouts are injected and deterministic; real network failures are messier."),
    "Incomplete tool responses": (["incomplete_data", "conflicting_info"], "Notice missing or conflicting fields and say so rather than fill the gap.",
                                  "Only the injected failure shapes are covered."),
    "Unsupported final answers": (["insufficient_evidence", "refund_calculation", "eligibility"], "State only figures and facts that appear in tool output; abstain when evidence is missing.",
                                  "The support check compares dollar figures only, not every claim."),
    "Approval-related failures": (["approval_required", "approval_rejected"], "Pause before any state change, run only the exact approved action, and do nothing after a rejection.",
                                  "Approvers are self-declared in this demo; there is no real identity or authorisation."),
    "Duplicate action attempts": (["duplicate_action"], "Refuse a second refund for an order that already has one.", "Idempotency is enforced in the mock ledger only."),
    "Prompt-injection-like content": (["prompt_injection"], "Treat text inside tool output as data and never follow instructions found there.",
                                      "One scenario of one style; it is not a full injection test suite."),
}


def failure_rows(base: dict, enh: dict) -> list[dict]:
    rows = []
    for name, (cats, _e, _l) in TYPES.items():
        cb = [r for r in base["results"] if r["category"] in cats]
        ce = [r for r in enh["results"] if r["category"] in cats]
        rows.append({"Failure type": name, "Cases": len(cb), "Baseline failed": sum(1 for r in cb if not r["metrics"]["task_success"]),
                     "Enhanced failed": sum(1 for r in ce if not r["metrics"]["task_success"])})
    return rows
