"""Per-user authentication for reviewers, and background (async) runs."""
import json
import threading
import time

import pytest
from fastapi.testclient import TestClient

from conftest import ScriptedProvider, text
from toolscope.api.app import create_app
from toolscope.api.auth import AuthConfigError, load_users
from toolscope.service import RunService
from toolscope.storage.db import make_repo
from toolscope.utils.clock import FakeClock
from toolscope.utils.config import Settings

TOK = {"alice": "alice-operator-token-0001", "bob": "bob-reviewer-token-00002", "carol": "carol-both-roles-token-3"}
USERS = json.dumps({"alice": {"token": TOK["alice"], "roles": ["operator"]}, "bob": {"token": TOK["bob"], "roles": ["reviewer"]},
                    "carol": {"token": TOK["carol"], "roles": ["operator", "reviewer"]}})
REFUND = {"task": "Process the refund for order 1042; the customer changed their mind.", "agent": "enhanced"}


def make(tmp_path, **kw):
    s = Settings(_env_file=None, toolscope_rate_limit_per_min=500, toolscope_users=kw.pop("users", USERS), **kw)
    return TestClient(create_app(s, make_repo(f"sqlite:///{(tmp_path / 't.db').as_posix()}")), raise_server_exceptions=False)


def h(user):
    return {"X-API-Key": TOK[user]}


def test_reads_stay_open_but_mutations_need_a_known_token(tmp_path):
    c = make(tmp_path)
    assert c.get("/health").status_code == 200 and c.get("/runs").status_code == 200
    assert c.post("/runs", json={"task": "status of order 1042"}).status_code == 401
    assert c.post("/runs", json={"task": "status of order 1042"}, headers={"X-API-Key": "wrong-token-wrong-token"}).status_code == 401
    assert c.post("/runs", json={"task": "status of order 1042"}, headers={"Authorization": f"Bearer {TOK['alice']}"}).status_code == 201


def test_roles_separate_starting_runs_from_approving_them(tmp_path):
    c = make(tmp_path)
    assert c.post("/runs", json={"task": "status of order 1042"}, headers=h("bob")).json()["error"]["code"] == "FORBIDDEN_ROLE"
    run = c.post("/runs", json=REFUND, headers=h("alice")).json()
    ap = c.get(f"/runs/{run['run_id']}/approval").json()
    body = {"action_hash": ap["action_hash"]}
    assert c.post(f"/runs/{run['run_id']}/approve", json=body, headers=h("alice")).json()["error"]["code"] == "FORBIDDEN_ROLE"
    assert c.get(f"/runs/{run['run_id']}/approval").json()["state"] == "AWAITING_APPROVAL"  # nothing happened
    ok = c.post(f"/runs/{run['run_id']}/approve", json=body, headers=h("bob"))
    assert ok.status_code == 200 and ok.json()["status"] == "completed"


def test_approval_actor_comes_from_the_credential_not_the_body(tmp_path):
    c = make(tmp_path)
    run = c.post("/runs", json=REFUND, headers=h("alice")).json()
    ap = c.get(f"/runs/{run['run_id']}/approval").json()
    c.post(f"/runs/{run['run_id']}/approve", json={"action_hash": ap["action_hash"], "actor": "someone-else"}, headers=h("bob"))
    done = c.get(f"/runs/{run['run_id']}/approval").json()
    assert done["state"] == "EXECUTED" and done["decision"]["actor"] == "bob"
    assert "someone-else" not in json.dumps(c.get(f"/runs/{run['run_id']}/trace").json())


def test_nobody_approves_their_own_run_unless_explicitly_allowed(tmp_path):
    c = make(tmp_path)
    run = c.post("/runs", json=REFUND, headers=h("carol")).json()
    ap = c.get(f"/runs/{run['run_id']}/approval").json()
    r = c.post(f"/runs/{run['run_id']}/approve", json={"action_hash": ap["action_hash"]}, headers=h("carol"))
    assert r.status_code == 403 and r.json()["error"]["code"] == "SELF_APPROVAL_FORBIDDEN"
    assert c.get(f"/runs/{run['run_id']}/approval").json()["state"] == "AWAITING_APPROVAL"
    (tmp_path / "x").mkdir()
    c2 = make(tmp_path / "x", toolscope_allow_self_approval=True)
    run2 = c2.post("/runs", json=REFUND, headers=h("carol")).json()
    ap2 = c2.get(f"/runs/{run2['run_id']}/approval").json()
    assert c2.post(f"/runs/{run2['run_id']}/approve", json={"action_hash": ap2["action_hash"]}, headers=h("carol")).status_code == 200


@pytest.mark.parametrize("bad", ["not json", "[]", "{}", json.dumps({"a": {"token": "short", "roles": ["operator"]}}),
                                 json.dumps({"a": {"token": "x" * 20, "roles": ["admin"]}}), json.dumps({"a b": {"token": "x" * 20, "roles": ["operator"]}}),
                                 json.dumps({"a": {"token": "x" * 20, "roles": ["operator"]}, "b": {"token": "x" * 20, "roles": ["reviewer"]}})])
def test_malformed_user_config_stops_startup(bad):
    with pytest.raises(AuthConfigError):
        load_users(Settings(_env_file=None, toolscope_users=bad))


def test_tokens_never_appear_in_responses(tmp_path):
    c = make(tmp_path)
    out = "".join(c.get(p).text for p in ("/health", "/status", "/runs", "/approvals"))
    assert not any(t in out for t in TOK.values())


# ---- background runs ---------------------------------------------------------------------------------
def wait_done(c, run_id, timeout=20):
    end = time.time() + timeout
    while time.time() < end:
        r = c.get(f"/runs/{run_id}").json()
        if r["status"] != "running":
            return r
        time.sleep(0.05)
    raise AssertionError("run did not finish")


def test_background_run_returns_202_then_completes(tmp_path):
    c = make(tmp_path, users="")
    r = c.post("/runs", json={"scenario_id": "D04", "wait": False})
    assert r.status_code == 202 and r.json()["status"] == "running"
    done = wait_done(c, r.json()["run_id"])
    assert done["status"] == "completed" and done["outcome"] == "answered" and done["tool_calls"] >= 2


def test_background_run_can_pause_for_approval_and_be_approved(tmp_path):
    c = make(tmp_path, users="")
    rid = c.post("/runs", json={**REFUND, "wait": False}).json()["run_id"]
    assert wait_done(c, rid)["status"] == "awaiting_approval"
    ap = c.get(f"/runs/{rid}/approval").json()
    assert c.post(f"/runs/{rid}/approve", json={"action_hash": ap["action_hash"], "actor": "bob"}).json()["status"] == "completed"


def test_background_failure_leaves_a_visible_safe_record_and_frees_the_slot(tmp_path):
    class Boom(ScriptedProvider):
        def generate(self, request):
            raise RuntimeError("provider exploded")
    svc = RunService(make_repo(f"sqlite:///{(tmp_path / 'b.db').as_posix()}"), Settings(_env_file=None, toolscope_max_concurrent_runs=1), FakeClock(), provider_override=Boom([]))
    row = svc.start_run_background("status of order 1042", "enhanced")
    end = time.time() + 10
    while time.time() < end and svc.get_run(row["id"])["status"] == "running":
        time.sleep(0.05)
    got = svc.get_run(row["id"])
    assert got["status"] == "completed" and got["outcome"] == "error" and got["state"]["error"] == "RUN_FAILED"
    svc.start_run_background("status of order 1042", "enhanced")  # slot was released, so this is accepted


def test_too_many_background_runs_are_refused_with_busy(tmp_path):
    gate = threading.Event()

    class Slow(ScriptedProvider):
        def generate(self, request):
            gate.wait(10)
            return text("done")
    svc = RunService(make_repo(f"sqlite:///{(tmp_path / 's.db').as_posix()}"), Settings(_env_file=None, toolscope_max_concurrent_runs=1), FakeClock(), provider_override=Slow([]))
    first = svc.start_run_background("status of order 1042", "enhanced")
    with pytest.raises(RuntimeError, match="BUSY"):
        svc.start_run_background("status of order 1042", "enhanced")
    gate.set()
    end = time.time() + 10
    while time.time() < end and svc.get_run(first["id"])["status"] == "running":
        time.sleep(0.05)
    assert svc.get_run(first["id"])["status"] == "completed"


def test_live_background_run_is_still_refused_when_live_is_disabled(tmp_path):
    c = make(tmp_path, users="")
    r = c.post("/runs", json={"scenario_id": "D04", "engine": "gemini", "wait": False})
    assert r.status_code == 403 and r.json()["error"]["code"] == "LIVE_DISABLED"


def test_restart_closes_stale_background_runs_but_leaves_fresh_and_finished_ones(tmp_path):
    from datetime import datetime, timedelta, timezone
    from toolscope.models import RunState
    from toolscope.service import RunService
    from toolscope.storage.db import make_repo
    from toolscope.utils.config import Settings
    repo = make_repo(f"sqlite:///{(tmp_path / 'r.db').as_posix()}")
    svc = RunService(repo, Settings(_env_file=None))
    now = datetime.now(timezone.utc)

    def put(rid, status, age_s):
        st = RunState(run_id=rid, status=status, messages=[])
        repo.save_run({"id": rid, "agent": "enhanced", "engine": "offline_sim", "status": status, "outcome": None, "task": "t", "state": st.model_dump(mode="json"),
                       "world": {}, "trace": {}, "meta": {"started_at": (now - timedelta(seconds=age_s)).isoformat()}, "allowed_tools": []})
    put("stale", "running", 3600)
    put("fresh", "running", 5)
    put("done", "completed", 3600)
    assert svc.recover_interrupted_runs() == ["stale"]
    s = repo.get_run("stale")
    assert s["status"] == "completed" and s["outcome"] == "error" and s["state"]["error"] == "INTERRUPTED" and "no action was taken" in s["state"]["final_text"]
    assert repo.get_run("fresh")["status"] == "running" and repo.get_run("done")["outcome"] is None
    assert svc.recover_interrupted_runs() == []          # idempotent
