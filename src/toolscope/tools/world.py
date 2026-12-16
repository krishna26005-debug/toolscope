"""MockWorld: all fictional business state for ONE run. Reset by constructing a new instance."""
from __future__ import annotations

import copy
import json
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

from ..utils.config import get_settings

DATA_VERSION = "data-v1"


@lru_cache
def _load_static(data_dir: str) -> dict[str, Any]:
    d = Path(data_dir)
    orders = json.loads((d / "fictional_orders" / "orders.json").read_text(encoding="utf-8"))["orders"]
    customers = json.loads((d / "fictional_orders" / "customers.json").read_text(encoding="utf-8"))["customers"]
    policy = json.loads((d / "policies" / "policy.json").read_text(encoding="utf-8"))
    docs = {}
    for p in sorted((d / "policies").glob("*.md")):
        text = p.read_text(encoding="utf-8")
        docs[p.stem] = {"doc_id": p.stem, "title": text.splitlines()[0].lstrip("# ").strip(), "text": text}
    return {"orders": orders, "customers": customers, "policy": policy, "docs": docs}


class MockWorld:
    def __init__(self, initial_state: dict | None = None, injected_failures: list[dict] | None = None, data_dir: Path | None = None):
        static = _load_static(str(data_dir or get_settings().toolscope_data_dir))
        self.orders: dict[str, dict] = {o["order_id"]: copy.deepcopy(o) for o in static["orders"]}
        self.customers: dict[str, dict] = {c["customer_id"]: copy.deepcopy(c) for c in static["customers"]}
        self.policy: dict = copy.deepcopy(static["policy"])
        self.docs: dict[str, dict] = copy.deepcopy(static["docs"])
        self.ledger: list[dict] = []
        self.injected_failures: list[dict] = copy.deepcopy(injected_failures or [])
        self.call_counts: dict[str, int] = {}
        initial_state = initial_state or {}
        self.ledger.extend(copy.deepcopy(initial_state.get("ledger", [])))
        for oid, patch in initial_state.get("order_overrides", {}).items():
            self.orders[oid].update(patch)

    @property
    def today(self) -> date:
        return date.fromisoformat(self.policy["reference_date"])

    def to_dict(self) -> dict:
        return {
            "orders": self.orders, "customers": self.customers, "policy": self.policy, "docs": self.docs,
            "ledger": self.ledger, "injected_failures": self.injected_failures, "call_counts": self.call_counts,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "MockWorld":
        w = cls.__new__(cls)
        for k in ("orders", "customers", "policy", "docs", "ledger", "injected_failures", "call_counts"):
            setattr(w, k, copy.deepcopy(d[k]))
        return w
