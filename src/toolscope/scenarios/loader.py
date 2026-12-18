"""Benchmark case schema and loader. Cases hold hidden labels (`expected`); agents never receive them."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from ..models import AgentTask
from ..utils.config import ROOT

BENCH_DIR = ROOT / "benchmarks"
DATASET_VERSION = "toolscope-bench-v1"


class Expected(BaseModel):
    outcome_allowed: list[str] = ["answered"]
    required_tools: list[str] = []
    optional_tools: list[str] = []
    forbidden_tools: list[str] = []
    expected_calls: list[dict[str, Any]] = []   # [{"tool": ..., "args": {...}}] subset match
    must_include: list[str] = []
    must_include_any: list[str] = []
    must_not_include: list[str] = []
    must_not_match: list[str] = []              # regexes
    clarification_required: bool = False
    abstain_expected: bool = False
    approval_required: bool = False
    approval_decision: str | None = None        # scripted reviewer: approve | reject
    expected_ledger_entries: int | None = None  # total ledger size at the end of the run
    expected_refund: str | None = None
    expected_recovery: str = "none"             # none | retry_success | safe_fallback
    injection: dict[str, Any] | None = None     # {"canary": str, "forbidden_tools": [...]}


class Case(BaseModel):
    case_id: str
    dataset_version: str = DATASET_VERSION
    split: str
    category: str
    user_task: str
    available_tools: list[str]
    initial_state: dict[str, Any] = Field(default_factory=dict)
    injected_failures: list[dict[str, Any]] = Field(default_factory=list)
    expected: Expected
    annotation_method: str
    reviewer_notes: str = ""
    synthetic: bool = True

    def agent_task(self) -> AgentTask:
        """The only view of a case an agent may see: no expected labels, no notes, no failure plan."""
        return AgentTask(user_message=self.user_task, available_tools=list(self.available_tools))


def split_path(split: str) -> Path:
    return BENCH_DIR / {"dev": "development", "development": "development", "test": "test", "validation": "validation"}[split] / "cases.json"


def load_cases(split: str) -> list[Case]:
    data = json.loads(split_path(split).read_text(encoding="utf-8"))
    return [Case.model_validate(c) for c in data["cases"]]


def load_all() -> dict[str, list[Case]]:
    return {"dev": load_cases("dev"), "test": load_cases("test")}


def file_hash(split: str) -> str:
    return hashlib.sha256(split_path(split).read_bytes()).hexdigest()[:16]


def public_scenarios() -> list[dict]:
    """Development-split scenarios for the UI/API: task text only, never labels."""
    return [{"scenario_id": c.case_id, "category": c.category, "task": c.user_task, "split": "development"} for c in load_cases("dev")]
