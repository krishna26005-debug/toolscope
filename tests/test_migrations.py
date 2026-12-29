"""Schema migrations: the migrated schema must always equal what the models describe."""
import pytest

pytest.importorskip("alembic")
from alembic.autogenerate import compare_metadata  # noqa: E402
from alembic.runtime.migration import MigrationContext  # noqa: E402
from sqlalchemy import create_engine, inspect  # noqa: E402

from toolscope.storage import migrate  # noqa: E402
from toolscope.storage.db import Base, make_repo  # noqa: E402


def _url(tmp_path, name="m.db"):
    return f"sqlite:///{(tmp_path / name).as_posix()}"


def _diff(engine):
    with engine.connect() as conn:
        return compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}), Base.metadata)


def test_upgrade_creates_exactly_the_model_schema(tmp_path):
    url = _url(tmp_path)
    migrate.upgrade(url)
    eng = create_engine(url)
    assert set(inspect(eng).get_table_names()) == {"runs", "approvals", "alembic_version"}
    assert _diff(eng) == []                                   # no drift between migrations and models
    assert migrate.current_revision(eng) == "0001"


def test_downgrade_and_upgrade_round_trip(tmp_path):
    from alembic import command
    url = _url(tmp_path)
    migrate.upgrade(url)
    command.downgrade(migrate._config(url), "base")
    assert set(inspect(create_engine(url)).get_table_names()) <= {"alembic_version"}
    migrate.upgrade(url)
    assert _diff(create_engine(url)) == []


def test_database_created_by_the_app_can_be_stamped_without_touching_data(tmp_path):
    url = _url(tmp_path)
    repo = make_repo(url)                                      # the app's own create_all path
    repo.save_run({"id": "run_x", "agent": "enhanced", "engine": "offline_sim", "status": "completed", "outcome": "answered", "task": "t",
                   "state": {}, "world": {}, "trace": {}, "meta": {}, "allowed_tools": []})
    eng = create_engine(url)
    assert _diff(eng) == [] and migrate.current_revision(eng) is None
    migrate.stamp(url, "0001")
    assert migrate.current_revision(eng) == "0001"
    migrate.upgrade(url)                                       # already at head: a no-op
    assert make_repo(url).get_run("run_x")["outcome"] == "answered"
