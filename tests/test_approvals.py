import pytest

from toolscope.approvals.service import ApprovalError, ApprovalService, action_hash
from toolscope.storage.db import make_repo
from toolscope.utils.clock import FakeClock

ARGS = {"order_id": "1042", "amount": "102.00", "reason": "customer_remorse", "idempotency_key": "rf-abc123456"}


@pytest.fixture
def ap():
    clock = FakeClock()
    return ApprovalService(make_repo(), clock, ttl_seconds=60), clock


def make(ap_):
    return ap_.create("run1", "c1", "execute_mock_refund", "1.0.0", ARGS)


def test_created_awaiting_with_bound_hash(ap):
    s, _ = ap
    a = make(s)
    assert a["state"] == "AWAITING_APPROVAL" and a["action_hash"] == action_hash("execute_mock_refund", "1.0.0", ARGS)
    assert [h["event"] for h in a["history"]] == ["prepared", "awaiting_approval"]


def test_execution_blocked_before_approval(ap):
    s, _ = ap
    a = make(s)
    with pytest.raises(ApprovalError) as e:
        s.begin_execution(a["id"])
    assert e.value.code == "NOT_APPROVED"


def test_approve_then_execute_exactly_once(ap):
    s, _ = ap
    a = make(s)
    s.decide(a["id"], "approve", a["action_hash"], "alice")
    s.begin_execution(a["id"])
    with pytest.raises(ApprovalError) as e:
        s.begin_execution(a["id"])  # replay / duplicate execution
    assert e.value.code in ("NOT_APPROVED", "DUPLICATE_EXECUTION")
    done = s.finish(a["id"], True, {"ok": 1})
    assert done["state"] == "EXECUTED" and done["decision"]["actor"] == "alice"
    assert done["action"]["args"] == ARGS  # original proposal stored separately & unchanged


def test_rejected_cannot_execute(ap):
    s, _ = ap
    a = make(s)
    s.decide(a["id"], "reject", a["action_hash"], "bob", "no")
    with pytest.raises(ApprovalError):
        s.begin_execution(a["id"])
    assert s.get(a["id"])["state"] == "REJECTED"


def test_modified_parameters_invalidate_approval(ap):
    s, _ = ap
    a = make(s)
    forged = action_hash("execute_mock_refund", "1.0.0", {**ARGS, "amount": "500.00"})
    with pytest.raises(ApprovalError) as e:
        s.decide(a["id"], "approve", forged, "mallory")
    assert e.value.code == "HASH_MISMATCH" and s.get(a["id"])["state"] == "AWAITING_APPROVAL"


def test_tampered_stored_action_detected(ap):
    s, _ = ap
    a = make(s)
    s.decide(a["id"], "approve", a["action_hash"], "alice")
    from toolscope.storage.db import ApprovalRow
    with s.repo.session() as sess, sess.begin():
        row = sess.get(ApprovalRow, a["id"])
        row.action = {**row.action, "args": {**ARGS, "amount": "999.00"}}
    with pytest.raises(ApprovalError) as e:
        s.begin_execution(a["id"])
    assert e.value.code == "TAMPERED"


def test_expired_before_decision(ap):
    s, clock = ap
    a = make(s)
    clock.advance(61)
    with pytest.raises(ApprovalError) as e:
        s.decide(a["id"], "approve", a["action_hash"], "alice")
    assert e.value.code == "EXPIRED" and s.get(a["id"])["state"] == "EXPIRED"


def test_approved_but_expired_before_execution(ap):
    s, clock = ap
    a = make(s)
    s.decide(a["id"], "approve", a["action_hash"], "alice")
    clock.advance(61)
    with pytest.raises(ApprovalError):
        s.begin_execution(a["id"])
    assert s.get(a["id"])["state"] == "EXPIRED"


def test_duplicate_decision_rejected(ap):
    s, _ = ap
    a = make(s)
    s.decide(a["id"], "approve", a["action_hash"], "alice")
    for d in ("approve", "reject"):
        with pytest.raises(ApprovalError) as e:
            s.decide(a["id"], d, a["action_hash"], "alice")
        assert e.value.code == "INVALID_STATE"


def test_invalid_decision_value(ap):
    s, _ = ap
    a = make(s)
    with pytest.raises(ApprovalError):
        s.decide(a["id"], "maybe", a["action_hash"], "alice")
