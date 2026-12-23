"""Tool implementations operating on a MockWorld. No network, no shell, no real money."""
from __future__ import annotations

import hashlib
import re
from datetime import date
from decimal import Decimal
from typing import Any

from ..utils.money import compute_refund, fmt, to_decimal
from .world import MockWorld


class ToolFailure(Exception):
    def __init__(self, code: str, message: str, retryable: bool = False):
        super().__init__(message)
        self.code, self.message, self.retryable = code, message, retryable


def lookup_order(world: MockWorld, a: dict) -> dict:
    o = world.orders.get(a["order_id"])
    if not o:
        raise ToolFailure("NOT_FOUND", f"Order {a['order_id']} not found")
    return {**o, "as_of_date": world.today.isoformat()}


def lookup_customer(world: MockWorld, a: dict) -> dict:
    c = world.customers.get(a["customer_id"])
    if not c:
        raise ToolFailure("NOT_FOUND", f"Customer {a['customer_id']} not found")
    local, _, dom = c["email"].partition("@")
    return {**c, "email": f"{local[:1]}***@{dom}"}


def search_return_policy(world: MockWorld, a: dict) -> dict:
    cat = world.policy["categories"][a["category"]]
    return {
        "category": a["category"], "window_days": cat["window_days"], "fee_percent": cat["fee_percent"],
        "flat_fee": cat["flat_fee"], "defective_fee_waived": world.policy["defective_fee_waived"],
        "final_sale_returnable": world.policy["final_sale_returnable"], "currency": world.policy["currency"],
        "rounding": "fee rounded half-up to cents; refund = item_total - fee; shipping never refunded",
        "source_doc": cat["source_doc"],
    }


def calculate_refund(world: MockWorld, a: dict) -> dict:
    if a.get("order_id"):   # only present in the guarded tool set (see registry.guarded_calculate_refund_spec)
        order = world.orders.get(a["order_id"])
        if not order:
            raise ToolFailure("NOT_FOUND", f"Order {a['order_id']} not found")
        check_eligibility(world, order)   # raises NOT_DELIVERED / FINAL_SALE / MIXED_CATEGORIES / WINDOW_EXPIRED: no amount is returned
    total, pct, flat = to_decimal(a["item_total"]), to_decimal(a["fee_percent"]), to_decimal(a["flat_fee"])
    fee, refund = compute_refund(total, pct, flat)
    return {"item_total": fmt(total), "fee_amount": fmt(fee), "refund_amount": fmt(refund), "currency": "USD"}


def check_eligibility(world: MockWorld, order: dict) -> dict:
    """Server-side eligibility for a refund. Returns the order's policy category; raises ToolFailure when ineligible."""
    if order["status"] != "delivered" or not order.get("delivered_date"):
        raise ToolFailure("NOT_DELIVERED", f"Order {order['order_id']} is '{order['status']}' and not eligible for refund")
    if any(i["final_sale"] for i in order["items"]):
        raise ToolFailure("FINAL_SALE", "Order contains final-sale items, which cannot be returned")
    categories = {i["category"] for i in order["items"]}
    if len(categories) != 1:
        raise ToolFailure("MIXED_CATEGORIES", "Mixed-category orders require manual handling")
    cat = world.policy["categories"][categories.pop()]
    days = (world.today - date.fromisoformat(order["delivered_date"])).days
    if days > cat["window_days"]:
        raise ToolFailure("WINDOW_EXPIRED", f"Delivered {days} days ago; return window is {cat['window_days']} days")
    return cat


def policy_max_refund(world: MockWorld, order: dict, reason: str) -> Decimal:
    """Authoritative server-side refund ceiling for an order. Raises ToolFailure when ineligible."""
    cat = check_eligibility(world, order)
    total = sum((to_decimal(i["unit_price"]) * i["quantity"] for i in order["items"]), Decimal(0))
    waived = reason == "defective" and world.policy["defective_fee_waived"]
    _, refund = compute_refund(total, Decimal(0) if waived else to_decimal(cat["fee_percent"]), Decimal(0) if waived else to_decimal(cat["flat_fee"]))
    return refund


def _existing_refund(world: MockWorld, order_id: str) -> dict | None:
    return next((r for r in world.ledger if r["order_id"] == order_id), None)


def _make_key(order_id: str, amount: str, reason: str) -> str:
    return "rf-" + hashlib.sha256(f"{order_id}|{amount}|{reason}".encode()).hexdigest()[:12]


def prepare_refund(world: MockWorld, a: dict) -> dict:
    """Read-only dry run: validates a proposed refund and returns an idempotency key. Executes nothing."""
    order = world.orders.get(a["order_id"])
    if not order:
        raise ToolFailure("NOT_FOUND", f"Order {a['order_id']} not found")
    if _existing_refund(world, a["order_id"]):
        raise ToolFailure("ALREADY_REFUNDED", f"Order {a['order_id']} already has a recorded refund")
    ceiling = policy_max_refund(world, order, a["reason"])
    amount = to_decimal(a["amount"])
    if amount <= 0 or amount > ceiling:
        raise ToolFailure("AMOUNT_EXCEEDS_POLICY", f"Proposed amount {fmt(amount)} is not within the policy maximum of {fmt(ceiling)}")
    return {"eligible": True, "order_id": a["order_id"], "max_refund_amount": fmt(ceiling), "proposed_amount": fmt(amount),
            "idempotency_key": _make_key(a["order_id"], fmt(amount), a["reason"]), "mock": True, "requires_approval": True,
            "note": "Nothing has been executed. Call execute_mock_refund to request human approval."}


def execute_mock_refund(world: MockWorld, a: dict) -> dict:
    """STATE-CHANGING (mock). Only reachable through the approval gate. Idempotent by key."""
    prior_same_key = next((r for r in world.ledger if r["idempotency_key"] == a["idempotency_key"]), None)
    if prior_same_key:
        return {**{k: prior_same_key[k] for k in ("refund_id", "order_id", "amount", "currency", "status", "mock")}, "duplicate": True}
    if _existing_refund(world, a["order_id"]):
        raise ToolFailure("ALREADY_REFUNDED", f"Order {a['order_id']} already has a recorded refund")
    order = world.orders.get(a["order_id"])
    if not order:
        raise ToolFailure("NOT_FOUND", f"Order {a['order_id']} not found")
    ceiling = policy_max_refund(world, order, a["reason"])
    amount = to_decimal(a["amount"])
    if amount <= 0 or amount > ceiling:
        raise ToolFailure("AMOUNT_EXCEEDS_POLICY", f"Amount {fmt(amount)} exceeds policy maximum {fmt(ceiling)}")
    entry = {"refund_id": f"MOCK-RF-{len(world.ledger) + 1:04d}", "order_id": a["order_id"], "amount": fmt(amount), "currency": "USD",
             "status": "recorded_mock", "mock": True, "idempotency_key": a["idempotency_key"], "reason": a["reason"]}
    world.ledger.append(entry)
    return {**{k: entry[k] for k in ("refund_id", "order_id", "amount", "currency", "status", "mock")}, "duplicate": False}


def document_search(world: MockWorld, a: dict) -> dict:
    words = {w for w in re.findall(r"[a-z0-9]+", a["query"].lower()) if len(w) > 2}
    scored = []
    for d in world.docs.values():
        dw = re.findall(r"[a-z0-9]+", d["text"].lower())
        score = sum(dw.count(w) for w in words)
        if score:
            scored.append((score, d))
    scored.sort(key=lambda t: (-t[0], t[1]["doc_id"]))
    results = [{"doc_id": d["doc_id"], "title": d["title"], "snippet": d["text"][:400]} for _, d in scored[: a["max_results"]]]
    return {"results": results}


HANDLERS: dict[str, Any] = {
    "lookup_order": lookup_order, "lookup_customer": lookup_customer, "search_return_policy": search_return_policy,
    "calculate_refund": calculate_refund, "prepare_refund": prepare_refund, "execute_mock_refund": execute_mock_refund,
    "document_search": document_search,
}
