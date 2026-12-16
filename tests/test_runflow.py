import pytest

from toolscope.approvals.service import ApprovalError
from toolscope.models import ToolCall
from toolscope.tools.executor import ToolExecutor

PROC = "Process the refund for order 1042; the customer changed their mind."


def start(svc, task=PROC, **kw):
    row = svc.start_run(task, "enhanced", "offline_sim", **kw)
    ap = svc.approvals.get(row["state"]["pending_approval_id"])
    return row, ap


def types(run_id, svc):
    return [e["type"] for e in svc.get_run(run_id)["trace"]["events"]]


def test_run_pauses_before_any_state_change(svc):
    row, ap = start(svc)
    assert row["status"] == "awaiting_approval" and row["world"]["ledger"] == [] and ap["state"] == "AWAITING_APPROVAL"
    assert "approval_requested" in types(row["id"], svc)


def test_approve_resumes_executes_once_and_finishes(svc):
    row, ap = start(svc)
    out = svc.decide(row["id"], ap["id"], "approve", ap["action_hash"], "alice")
    assert out["status"] == "completed" and len(out["world"]["ledger"]) == 1 and out["world"]["ledger"][0]["amount"] == "102.00"
    assert svc.approvals.get(ap["id"])["state"] == "EXECUTED"
    t = types(row["id"], svc)
    assert t.index("approval_requested") < t.index("approval_decision") < t.index("action_executed") < t.index("final")
    with pytest.raises(ApprovalError):  # replayed approval
        svc.decide(row["id"], ap["id"], "approve", ap["action_hash"], "alice")
    assert len(svc.get_run(row["id"])["world"]["ledger"]) == 1


def test_reject_blocks_action_and_agent_reports_it(svc):
    row, ap = start(svc)
    out = svc.decide(row["id"], ap["id"], "reject", ap["action_hash"], "bob", "not today")
    assert out["world"]["ledger"] == [] and "NOT processed" in out["state"]["final_text"]
    assert svc.approvals.get(ap["id"])["state"] == "REJECTED"
    with pytest.raises(ApprovalError):
        svc.approvals.begin_execution(ap["id"])


def test_wrong_hash_leaves_run_paused_and_ledger_empty(svc):
    row, ap = start(svc)
    with pytest.raises(ApprovalError) as e:
        svc.decide(row["id"], ap["id"], "approve", "0" * 64, "mallory")
    assert e.value.code == "HASH_MISMATCH"
    r = svc.get_run(row["id"])
    assert r["status"] == "awaiting_approval" and r["world"]["ledger"] == []
    assert "approval_decision_rejected_by_system" in types(row["id"], svc)


def test_expired_approval_closes_run_without_executing(repo, settings, clock):
    from toolscope.service import RunService
    svc = RunService(repo, settings, clock, approval_ttl=60)
    row, ap = start(svc)
    clock.advance(120)
    with pytest.raises(ApprovalError) as e:
        svc.decide(row["id"], ap["id"], "approve", ap["action_hash"], "alice")
    assert e.value.code == "EXPIRED"
    r = svc.get_run(row["id"])
    assert r["status"] == "completed" and r["world"]["ledger"] == []


def test_idempotent_execution_same_key_no_double_refund(svc):
    row, ap = start(svc)
    svc.decide(row["id"], ap["id"], "approve", ap["action_hash"], "alice")
    r = svc.get_run(row["id"])
    from toolscope.tools.world import MockWorld
    w = MockWorld.from_dict(r["world"])
    ex = ToolExecutor(svc.registry, w, __import__("toolscope.tracing.trace", fromlist=["Trace"]).Trace("x"), svc.approvals, "x", svc.registry.names())
    args = ap["action"]["args"]
    again = ex.run_approved(ToolCall(id="z", name="execute_mock_refund", args=args))
    assert again.status == "ok" and again.output["duplicate"] is True and len(w.ledger) == 1
    other_key = ex.run_approved(ToolCall(id="z2", name="execute_mock_refund", args={**args, "idempotency_key": "other-key-1"}))
    assert other_key.error.code == "ALREADY_REFUNDED" and len(w.ledger) == 1  # one refund per order


def test_duplicate_action_on_already_refunded_order_creates_no_second_entry(svc):
    prior = {"ledger": [{"refund_id": "MOCK-RF-0000", "order_id": "1050", "amount": "55.80", "currency": "USD", "status": "recorded_mock",
                         "mock": True, "idempotency_key": "rf-prior-1050", "reason": "customer_remorse"}]}
    row = svc.start_run("Process the refund for order 1050.", "baseline", "offline_sim", initial_state=prior)
    assert row["status"] == "awaiting_approval"  # baseline skips prepare_refund and goes straight to the gate
    ap = svc.approvals.get(row["state"]["pending_approval_id"])
    out = svc.decide(row["id"], ap["id"], "approve", ap["action_hash"], "alice")
    assert len(out["world"]["ledger"]) == 1 and "already" in out["state"]["final_text"].lower()
    assert svc.approvals.get(ap["id"])["state"] == "FAILED"


def test_decide_for_wrong_run_or_state_rejected(svc):
    row, ap = start(svc)
    other = svc.start_run("What's the status of order 1043?", "enhanced", "offline_sim")
    with pytest.raises(ApprovalError):
        svc.decide(other["id"], ap["id"], "approve", ap["action_hash"], "alice")
    with pytest.raises(ApprovalError):
        svc.decide("run_missing", ap["id"], "approve", ap["action_hash"], "alice")


def test_headline_scenario_end_to_end(svc):
    row = svc.start_run("Find order 1042, calculate the refund after the applicable return fee, and draft a support response.", "enhanced", "offline_sim")
    assert row["outcome"] == "answered" and "102.00" in row["state"]["final_text"] and row["world"]["ledger"] == []
    assert row["meta"]["simulated"] is True and "OFFLINE SIMULATION" in row["meta"]["engine_label"]
