"""Schema migrations (Alembic). Optional: the app still creates missing tables itself (create_all), which is fine for a fresh
database. Use migrations when a database must be upgraded in place after a schema change.

    python scripts/migrate.py upgrade            # to the latest revision
    python scripts/migrate.py stamp-existing     # a database created by the app before migrations existed: mark it as revision 0001
    python scripts/migrate.py current

Rule for contributors: change the models in storage/db.py AND add a new revision under migrations/versions; a test fails if
the migrated schema and the model schema ever differ.
"""
from __future__ import annotations

from pathlib import Path

from sqlalchemy import Engine

MIGRATIONS = Path(__file__).resolve().parents[1] / "migrations"


def _config(url: str | None = None, connection=None):
    from alembic.config import Config  # imported lazily: alembic is an optional dependency
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS))
    if url:
        cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    if connection is not None:
        cfg.attributes["connection"] = connection
    return cfg


def upgrade(url: str, revision: str = "head") -> None:
    from alembic import command
    command.upgrade(_config(url), revision)


def stamp(url: str, revision: str = "head") -> None:
    from alembic import command
    command.stamp(_config(url), revision)


def current_revision(engine: Engine) -> str | None:
    from alembic.runtime.migration import MigrationContext
    with engine.connect() as conn:
        return MigrationContext.configure(conn).get_current_revision()
