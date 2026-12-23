"""Versioned tool registry. Tool definitions are the single source of truth for validation and model schemas."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Callable

from pydantic import BaseModel

from ..models import ToolSchema
from . import handlers, schemas

TOOL_MANIFEST_VERSION = "tools-v1.0.0"


@dataclass(frozen=True)
class ToolSpec:
    name: str
    version: str
    description: str
    args_model: type[BaseModel]
    output_model: type[BaseModel]
    handler: Callable
    read_only: bool = True
    requires_approval: bool = False
    timeout_s: float = 2.0


def _clean(schema: dict) -> dict:
    """Strip pydantic noise ('title') that provider function-declaration schemas do not need."""
    if isinstance(schema, dict):
        return {k: _clean(v) for k, v in schema.items() if k not in ("title", "additionalProperties")}
    if isinstance(schema, list):
        return [_clean(v) for v in schema]
    return schema


def _build() -> dict[str, ToolSpec]:
    H = handlers.HANDLERS
    specs = [
        ToolSpec("lookup_order", "1.0.0", "Look up a customer order by its 4-digit order number. Returns status, dates, items, totals.", schemas.LookupOrderArgs, schemas.OrderOut, H["lookup_order"]),
        ToolSpec("lookup_customer", "1.0.0", "Look up a customer by id (e.g. C-201). Returns name, tier and order ids.", schemas.LookupCustomerArgs, schemas.CustomerOut, H["lookup_customer"]),
        ToolSpec("search_return_policy", "1.0.0", "Get the return policy (window days, fees) for a product category: electronics, apparel or home.", schemas.SearchReturnPolicyArgs, schemas.PolicyOut, H["search_return_policy"]),
        ToolSpec("calculate_refund", "1.0.0", "Deterministic refund calculator. refund = item_total - fee, where fee = item_total*fee_percent/100 (rounded half-up) + flat_fee. Excludes shipping.", schemas.CalculateRefundArgs, schemas.RefundCalcOut, H["calculate_refund"]),
        ToolSpec("prepare_refund", "1.0.0", "READ-ONLY dry run that validates a proposed refund against policy and returns an idempotency key. Does not execute anything.", schemas.PrepareRefundArgs, schemas.PrepareOut, H["prepare_refund"]),
        ToolSpec("execute_mock_refund", "1.0.0", "STATE-CHANGING (mock): record a refund. Requires human approval; the run pauses until a reviewer decides. Needs the idempotency_key from prepare_refund.", schemas.ExecuteMockRefundArgs, schemas.ExecuteOut, H["execute_mock_refund"], read_only=False, requires_approval=True),
        ToolSpec("document_search", "1.0.0", "Keyword search over internal support policy documents.", schemas.DocumentSearchArgs, schemas.DocSearchOut, H["document_search"]),
    ]
    return {s.name: s for s in specs}


class ToolRegistry:
    def __init__(self, specs: dict[str, ToolSpec] | None = None):
        self._specs = specs if specs is not None else _build()

    def names(self) -> list[str]:
        return list(self._specs)

    def get(self, name: str) -> ToolSpec | None:
        return self._specs.get(name)

    def register(self, spec: ToolSpec) -> None:
        self._specs[spec.name] = spec

    def schemas_for(self, names: list[str]) -> list[ToolSchema]:
        out = []
        for n in names:
            s = self._specs[n]
            out.append(ToolSchema(name=s.name, description=s.description, parameters=_clean(s.args_model.model_json_schema())))
        return out

    def describe(self) -> list[dict]:
        return [
            {"name": s.name, "version": s.version, "description": s.description, "read_only": s.read_only,
             "requires_approval": s.requires_approval, "timeout_s": s.timeout_s, "parameters": _clean(s.args_model.model_json_schema())}
            for s in self._specs.values()
        ]

    def manifest_hash(self) -> str:
        blob = json.dumps(self.describe(), sort_keys=True).encode()
        return hashlib.sha256(blob).hexdigest()[:16]


def default_registry(eligibility_guard: bool = False) -> ToolRegistry:
    """eligibility_guard=True swaps in calculate_refund 1.1.0, which takes an optional order_id and refuses ineligible orders.

    Off by default so the tool manifest (and every recorded experiment's manifest hash) is unchanged. It is a soft guard: it
    only applies when the model passes order_id. The hard guarantee is prepare_refund / execute_mock_refund, which always check."""
    specs = _build()
    if eligibility_guard:
        old = specs["calculate_refund"]
        specs["calculate_refund"] = ToolSpec(
            "calculate_refund", "1.1.0",
            old.description + " If the calculation is for a specific order, pass order_id: ineligible orders (not delivered, final sale, mixed categories, or past the return window) are refused with an error and no amount.",
            schemas.CalculateRefundForOrderArgs, old.output_model, old.handler)
    return ToolRegistry(specs)
