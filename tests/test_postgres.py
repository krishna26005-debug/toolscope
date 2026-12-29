"""Run against a real Postgres. Skipped unless TOOLSCOPE_TEST_POSTGRES_URL is set, e.g.
   TOOLSCOPE_TEST_POSTGRES_URL=postgresql+psycopg://postgres:<password>@localhost:55432/toolscope pytest tests/test_postgres.py
(needs requirements-postgres.txt). CI runs it against a Postgres service container."""
import os
import threading
import time

import pytest
from sqlalchemy import text as sql

from toolscope.approvals.service import ApprovalError
from toolscope.service import RunService
from toolscope.storage.db import make_repo
from toolscope.utils.clock import FakeClock
from toolscope.utils.config import Settings

URL = os.environ.get("TOOLSCOPE_TEST_POSTGRES_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TOOLSCOPE_TEST_POSTGRES_URL not set")
REFUND = "Process the refund for order 1042; the customer changed their mind."


@pytest.fixture
def pg():
    repo = make_repo(URL)
    with repo.engine.begin() as c:
        c.execute(sql("TRUNCATE approvals, runs"))
    yield repo
    repo.engine.dispose()


def test_really_talks_to_postgres(pg):
    assert pg.engine.dialect.name == "postgresql"


def test_run_roundtrip_and_listing(pg):
    svc = RunService(pg, Settings(_env_file=None), FakeClock())
    row = svc.start_run("What's the status of order 1043?", "enhanced")
    got = svc.get_run(row["id"])
    assert got["outcome"] == "answered" and got["trace"]["events"] and got["world"]["ledger"] == []
    assert [r["id"] for r in pg.list_runs(5)] == [row["id"]] and pg.list_runs(5)[0]["tool_calls_used"] >= 1


def test_approval_flow_persists_and_executes_exactly_once(pg):
    svc = RunService(pg, Settings(_env_file=None), FakeClock())
    row = svc.start_run(REFUND, "enhanced")
    assert row["status"] == "awaiting_approval"
    ap = pg.list_approvals(run_id=row["id"])[0]
    out = svc.decide(row["id"], ap["id"], "approve", ap["action_hash"], "bob")
    assert out["status"] == "completed" and len(out["world"]["ledger"]) == 1
    with pytest.raises(ApprovalError):
        svc.decide(row["id"], ap["id"], "approve", ap["action_hash"], "bob")
    assert len(svc.get_run(row["id"])["world"]["ledger"]) == 1


def test_concurrent_approvals_execute_the_action_once(pg):
    svc = RunService(pg, Settings(_env_file=None), FakeClock())
    row = svc.start_run(REFUND, "enhanced")
    ap = pg.list_approvals(run_id=row["id"])[0]
    results = []

    def go(name):
        try:
            results.append(("ok", svc.decide(row["id"], ap["id"], "approve", ap["action_hash"], name)["status"]))
        except ApprovalError as e:
            results.append(("refused", e.code))

    threads = [threading.Thread(target=go, args=(f"r{i}",)) for i in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert [r for r in results if r[0] == "ok"] and len(svc.get_run(row["id"])["world"]["ledger"]) == 1
    assert pg.get_approval(ap["id"])["state"] == "EXECUTED"


def test_background_run_on_postgres(pg):
    svc = RunService(pg, Settings(_env_file=None), FakeClock())
    row = svc.start_run_background("What's the status of order 1043?", "enhanced")
    end = time.time() + 20
    while time.time() < end and svc.get_run(row["id"])["status"] == "running":
        time.sleep(0.1)
    assert svc.get_run(row["id"])["outcome"] == "answered"


def test_migrations_build_exactly_the_model_schema_on_postgres():
    """Runs the Alembic migrations in a throwaway schema (so the other tests' tables are untouched) and checks for drift."""
    pytest.importorskip("alembic")
    import uuid

    from alembic import command
    from alembic.autogenerate import compare_metadata
    from alembic.runtime.migration import MigrationContext
    from sqlalchemy import create_engine, inspect
    from sqlalchemy.engine import make_url

    from toolscope.storage import migrate
    from toolscope.storage.db import Base

    schema = "mig_" + uuid.uuid4().hex[:10]
    admin = create_engine(URL)
    with admin.begin() as c:
        c.execute(sql(f'CREATE SCHEMA "{schema}"'))
    scoped = make_url(URL).update_query_dict({"options": f"-csearch_path={schema}"}).render_as_string(hide_password=False)
    eng = create_engine(scoped)
    try:
        migrate.upgrade(scoped)
        assert set(inspect(eng).get_table_names(schema=schema)) == {"runs", "approvals", "alembic_version"}
        assert migrate.current_revision(eng) == "0001"
        with eng.connect() as conn:
            ctx = MigrationContext.configure(conn, opts={"compare_type": True})
            assert compare_metadata(ctx, Base.metadata) == []           # no drift between migrations and models
        command.downgrade(migrate._config(scoped), "base")
        assert set(inspect(eng).get_table_names(schema=schema)) <= {"alembic_version"}
    finally:
        eng.dispose()
        with admin.begin() as c:
            c.execute(sql(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()
