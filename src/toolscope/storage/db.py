"""SQLite persistence via SQLAlchemy 2.0: runs, approvals, experiments."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import JSON, DateTime, String, create_engine, select, update
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker
from sqlalchemy.pool import StaticPool


class Base(DeclarativeBase):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


class RunRow(Base):
    __tablename__ = "runs"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    case_id: Mapped[str | None] = mapped_column(String, nullable=True)
    experiment_id: Mapped[str | None] = mapped_column(String, nullable=True)
    agent: Mapped[str] = mapped_column(String)
    engine: Mapped[str] = mapped_column(String)
    status: Mapped[str] = mapped_column(String)
    outcome: Mapped[str | None] = mapped_column(String, nullable=True)
    task: Mapped[str] = mapped_column(String)
    state: Mapped[dict] = mapped_column(JSON)
    world: Mapped[dict] = mapped_column(JSON)
    trace: Mapped[dict] = mapped_column(JSON)
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    allowed_tools: Mapped[list] = mapped_column(JSON, default=list)


class ApprovalRow(Base):
    __tablename__ = "approvals"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    run_id: Mapped[str] = mapped_column(String, index=True)
    state: Mapped[str] = mapped_column(String)
    tool: Mapped[str] = mapped_column(String)
    tool_version: Mapped[str] = mapped_column(String)
    call_id: Mapped[str] = mapped_column(String)
    action: Mapped[dict] = mapped_column(JSON)  # original proposed action (immutable)
    action_hash: Mapped[str] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    decision: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # decision stored separately
    result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    history: Mapped[list] = mapped_column(JSON, default=list)


def make_repo(url: str | None = None) -> "Repository":
    if url is None or url in ("sqlite://", "sqlite:///:memory:"):
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    elif url.startswith("sqlite"):
        engine = create_engine(url, connect_args={"check_same_thread": False})
    else:  # e.g. postgresql+psycopg://user:pass@host/db  (install requirements-postgres.txt)
        engine = create_engine(url, pool_pre_ping=True)
    Base.metadata.create_all(engine)
    return Repository(engine)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


class Repository:
    def __init__(self, engine):
        self.engine = engine
        self._Session = sessionmaker(engine, expire_on_commit=False)

    def session(self) -> Session:
        return self._Session()

    # --- runs ---
    def save_run(self, row: dict[str, Any]) -> None:
        with self.session() as s, s.begin():
            existing = s.get(RunRow, row["id"])
            if existing:
                for k, v in row.items():
                    setattr(existing, k, v)
            else:
                s.add(RunRow(**row))

    def get_run(self, run_id: str) -> dict | None:
        with self.session() as s:
            r = s.get(RunRow, run_id)
            return None if r is None else {c.name: getattr(r, c.name) for c in RunRow.__table__.columns}

    def list_runs(self, limit: int = 100) -> list[dict]:
        with self.session() as s:
            rows = s.scalars(select(RunRow).order_by(RunRow.created_at.desc()).limit(limit)).all()
            return [{**{c.name: getattr(r, c.name) for c in RunRow.__table__.columns if c.name not in ("state", "world", "trace")},
                     "tool_calls_used": (r.state or {}).get("tool_calls_used")} for r in rows]

    # --- approvals ---
    def add_approval(self, row: dict[str, Any]) -> None:
        with self.session() as s, s.begin():
            s.add(ApprovalRow(**row))

    def get_approval(self, approval_id: str) -> dict | None:
        with self.session() as s:
            r = s.get(ApprovalRow, approval_id)
            return None if r is None else {c.name: getattr(r, c.name) for c in ApprovalRow.__table__.columns}

    def list_approvals(self, state: str | None = None, run_id: str | None = None) -> list[dict]:
        with self.session() as s:
            q = select(ApprovalRow).order_by(ApprovalRow.created_at.desc())
            if state:
                q = q.where(ApprovalRow.state == state)
            if run_id:
                q = q.where(ApprovalRow.run_id == run_id)
            return [{c.name: getattr(r, c.name) for c in ApprovalRow.__table__.columns} for r in s.scalars(q).all()]

    def cas_approval(self, approval_id: str, from_states: tuple[str, ...], to_state: str, **fields: Any) -> bool:
        """Atomic compare-and-set state transition. Returns False if the current state was not in from_states."""
        with self.session() as s, s.begin():
            res = s.execute(
                update(ApprovalRow).where(ApprovalRow.id == approval_id, ApprovalRow.state.in_(from_states)).values(state=to_state, **fields)
            )
            return res.rowcount == 1

    def append_history(self, approval_id: str, entry: dict) -> None:
        with self.session() as s, s.begin():
            r = s.get(ApprovalRow, approval_id)
            r.history = [*(r.history or []), entry]
