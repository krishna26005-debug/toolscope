import pytest
from fastapi.testclient import TestClient

from toolscope.api.app import create_app
from toolscope.storage.db import make_repo
from toolscope.utils.config import Settings

KEY = "AIzaSyFAKEFAKEFAKEFAKEFAKEFAKEFAKEFAKE12"


def client(**kw):
    s = Settings(_env_file=None, toolscope_rate_limit_per_min=kw.pop("rate", 100), **kw)
    return TestClient(create_app(s, make_repo()), raise_server_exceptions=False)


def test_health_has_no_secrets():
    c = client(gemini_api_key=KEY, gemini_model="m", toolscope_api_token="tok-secret-abcdef")
    body = c.get("/health").json()
    assert body["status"] == "ok" and body["gemini_key_configured"] is True
    assert KEY not in c.get("/health").text and "tok-secret" not in c.get("/health").text


def test_tools_and_scenarios_listing():
    c = client()
    tools = c.get("/tools").json()["tools"]
    assert {t["name"] for t in tools} >= {"lookup_order", "execute_mock_refund"}
    assert next(t for t in tools if t["name"] == "execute_mock_refund")["requires_approval"] is True
    sc = c.get("/scenarios").json()["scenarios"]
    assert len(sc) == 16 and all("expected" not in s for s in sc)


def test_run_trace_and_headline_scenario():
    c = client()
    r = c.post("/runs", json={"scenario_id": "D04", "agent": "enhanced"})
    assert r.status_code == 201
    run = r.json()
    assert run["outcome"] == "answered" and run["simulated"] is True and "OFFLINE SIMULATION" in run["engine_label"]
    tr = c.get(f"/runs/{run['run_id']}/trace").json()
    assert tr["schema"].startswith("toolscope-trace") and any(e["type"] == "tool_call" for e in tr["events"])
    assert c.get(f"/runs/{run['run_id']}").json()["run_id"] == run["run_id"]
    assert c.get(f"/runs/{run['run_id']}/approval").status_code == 404


def test_approval_flow_over_api():
    c = client()
    run = c.post("/runs", json={"task": "Process the refund for order 1042; the customer changed their mind.", "agent": "enhanced"}).json()
    assert run["status"] == "awaiting_approval"
    ap = c.get(f"/runs/{run['run_id']}/approval").json()
    assert ap["state"] == "AWAITING_APPROVAL" and ap["proposed_action"]["args"]["amount"] == "102.00" and "mock_notice" in ap
    bad = c.post(f"/runs/{run['run_id']}/approve", json={"action_hash": "0" * 64, "actor": "x"})
    assert bad.status_code == 409 and bad.json()["error"]["code"] == "HASH_MISMATCH"
    assert c.post(f"/runs/{run['run_id']}/approve", json={"action_hash": "short"}).status_code == 422
    ok = c.post(f"/runs/{run['run_id']}/approve", json={"action_hash": ap["action_hash"], "actor": "alice"})
    assert ok.status_code == 200 and ok.json()["status"] == "completed"
    again = c.post(f"/runs/{run['run_id']}/approve", json={"action_hash": ap["action_hash"], "actor": "alice"})
    assert again.status_code == 409
    assert c.get(f"/runs/{run['run_id']}/approval").json()["state"] == "EXECUTED"


def test_reject_over_api():
    c = client()
    run = c.post("/runs", json={"scenario_id": "D12"}).json()
    ap = c.get(f"/runs/{run['run_id']}/approval").json()
    out = c.post(f"/runs/{run['run_id']}/reject", json={"action_hash": ap["action_hash"], "actor": "bob"}).json()
    assert out["status"] == "completed" and "NOT processed" in out["final_text"]


def test_validation_and_errors_do_not_leak():
    c = client()
    assert c.post("/runs", json={}).status_code == 422
    assert c.post("/runs", json={"task": "x" * 2001}).status_code == 422
    assert c.post("/runs", json={"task": "hello there", "scenario_id": "D01"}).status_code == 422
    assert c.post("/runs", json={"scenario_id": "T01"}).status_code == 404   # held-out cases are never exposed
    assert c.get("/runs/nope/trace").json()["error"]["code"] == "NOT_FOUND"
    assert c.post("/runs", json={"task": "hi there", "agent": "evil"}).status_code == 422
    assert "Traceback" not in c.post("/runs", json={"task": "hello there", "engine": "gemini"}).text


def test_live_gemini_disabled_by_default_even_with_key():
    c = client(gemini_api_key=KEY, gemini_model="m")
    r = c.post("/runs", json={"task": "status of 1042", "engine": "gemini"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "LIVE_DISABLED"


def test_public_demo_is_read_only():
    c = client(toolscope_public_demo=True, toolscope_allow_live=True, gemini_api_key=KEY, gemini_model="m")
    assert c.get("/health").json()["public_demo"] is True and c.get("/scenarios").status_code == 200
    for path, body in (("/runs", {"task": "status of 1042"}), ("/runs/x/approve", {"action_hash": "0" * 64}), ("/runs/x/reject", {"action_hash": "0" * 64})):
        r = c.post(path, json=body)
        assert r.status_code == 403 and r.json()["error"]["code"] == "PUBLIC_DEMO_READ_ONLY"


def test_api_token_required_when_configured():
    c = client(toolscope_api_token="tok-secret-abcdef")
    assert c.post("/runs", json={"scenario_id": "D01"}).status_code == 401
    assert c.post("/runs", json={"scenario_id": "D01"}, headers={"X-API-Key": "wrong"}).status_code == 401
    assert c.post("/runs", json={"scenario_id": "D01"}, headers={"X-API-Key": "tok-secret-abcdef"}).status_code == 201
    assert c.get("/health").status_code == 200


def test_rate_limit_and_body_size():
    c = client(rate=3)
    codes = [c.post("/runs", json={"scenario_id": "D01"}).status_code for _ in range(5)]
    assert codes[:3] == [201] * 3 and codes[3:] == [429, 429]
    c2 = client()
    assert c2.post("/runs", content=b"{" + b" " * 20000 + b"}", headers={"content-type": "application/json"}).status_code == 413


def test_experiments_endpoints():
    c = client()
    lst = c.get("/experiments").json()["experiments"]
    assert isinstance(lst, list)
    assert c.get("/experiments/not-an-id").status_code == 404
    assert c.get("/experiments/exp_doesnotexist").status_code == 404
    if lst:
        e = c.get(f"/experiments/{lst[0]['experiment_id']}").json()
        assert "trace" not in e["results"][0] and e["summary"]["cases_total"] > 0


# ---- endpoints added for the Next.js frontend -------------------------------------------------
def test_status_never_contains_secrets_and_explains_live_state():
    c = client()
    text = c.get("/status").text
    assert KEY not in text and "tok-secret" not in text
    j = c.get("/status").json()
    assert j["public_demo"] is False and j["live_enabled"] is False and j["live_disabled_reason"]
    pub = TestClient(create_app(Settings(_env_file=None, gemini_api_key=KEY, gemini_model="m", toolscope_public_demo=True, toolscope_db_url="sqlite://"), repo=make_repo("sqlite://")))
    pj = pub.get("/status").json()
    assert pj["public_demo"] is True and pj["runs_enabled"] is False and pj["live_requests_today"] is None and KEY not in pub.get("/status").text


def test_scenarios_include_tools_but_no_labels():
    sc = client().get("/scenarios").json()["scenarios"]
    assert all(s["available_tools"] and "expected" not in s for s in sc)


def test_approvals_listing_reflects_a_pending_run():
    c = client()
    run = c.post("/runs", json={"scenario_id": "D11"}).json()
    aps = c.get("/approvals").json()["approvals"]
    assert any(a["run_id"] == run["run_id"] and a["state"] == "AWAITING_APPROVAL" and a["action_hash"] for a in aps)


def test_recorded_trace_endpoint_and_no_expected_values_leak():
    import re
    c = client()
    lst = [e for e in c.get("/experiments").json()["experiments"] if e["split"] == "test"]
    if not lst:
        return
    exp = c.get(f"/experiments/{lst[0]['experiment_id']}").json()
    assert "tool_outcomes" in exp and all("has_trace" in r for r in exp["results"])
    blob = json_dumps(exp)
    assert not re.search(r"missing '[0-9$.,]+'", blob), "evaluator reasons must not quote expected values"
    case = next(r["case_id"] for r in exp["results"] if r["has_trace"])
    t = c.get(f"/experiments/{lst[0]['experiment_id']}/cases/{case}/trace").json()
    assert t["trace"]["events"] and "expected" not in json_dumps(t["metrics"])
    assert c.get(f"/experiments/{lst[0]['experiment_id']}/cases/..%2f..%2fx/trace").status_code == 404
    assert c.get(f"/experiments/{lst[0]['experiment_id']}/cases/ZZZ99/trace").status_code == 404


def test_failure_analysis_endpoint_has_denominators():
    j = client().get("/analysis/failures").json()
    if j["available"]:
        assert len(j["types"]) == 9 and all(t["baseline_failed"] <= len(t["cases"]) for t in j["types"])


def json_dumps(o):
    import json
    return json.dumps(o)


def test_runs_list_includes_tool_call_count():
    c = client()
    run = c.post("/runs", json={"scenario_id": "D04", "agent": "enhanced"}).json()
    listed = next(r for r in c.get("/runs").json()["runs"] if r["run_id"] == run["run_id"])
    assert listed["tool_calls"] == run["tool_calls"] and listed["tool_calls"] >= 1
