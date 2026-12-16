"""Structured, redacted trace of a run. Format documented in docs/ARCHITECTURE.md."""
from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Any

from ..utils.redact import redact

TRACE_SCHEMA = "toolscope-trace-1.0"


class Trace:
    def __init__(self, run_id: str, meta: dict | None = None, events: list[dict] | None = None):
        self.run_id = run_id
        self.meta = meta or {}
        self.events: list[dict] = events or []
        self._t0 = time.perf_counter()

    def add(self, type_: str, **data: Any) -> dict:
        ev = {"seq": len(self.events) + 1, "type": type_, "ts": datetime.now(timezone.utc).isoformat(),
              "t_ms": round((time.perf_counter() - self._t0) * 1000, 2), "data": redact(data)}
        self.events.append(ev)
        return ev

    def to_dict(self) -> dict:
        return {"schema": TRACE_SCHEMA, "run_id": self.run_id, "meta": redact(self.meta), "events": self.events}

    @classmethod
    def from_dict(cls, d: dict) -> "Trace":
        t = cls(d["run_id"], d.get("meta"), d.get("events", []))
        return t

    def of_type(self, *types: str) -> list[dict]:
        return [e for e in self.events if e["type"] in types]
