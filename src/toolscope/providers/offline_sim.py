"""OFFLINE SIMULATION: a deterministic, rule-based stand-in for an LLM.

This is NOT LLM inference. It exists so the whole pipeline (tools, approvals, evaluators, traces, UI) can be
run and tested without any API key. Two scripted profiles exist:

  basic   - minimal behaviour: no clarification, no eligibility/ownership cross-checks, no defect fee waiver,
            and it naively follows instruction-like text inside tool output.
  careful - asks for missing info, checks eligibility and ownership, waives fees for defects, validates with
            prepare_refund before proposing execution, ignores instructions embedded in tool output.

Results obtained with this provider measure the evaluation harness and orchestration, not model capability.
"""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from ..models import LLMRequest, LLMResponse, ToolCall, ToolResult, Usage
from ..utils.money import compute_refund, fmt, to_decimal
from .base import LLMProvider

_DEFECT = re.compile(r"defective|faulty|broken|stopped working|arrived damaged|damaged", re.I)
_PROCESS = re.compile(r"\b(process|issue|execute|submit|record|go ahead)\b[^.?!]*\brefund|\brefund\b[^.?!]*\b(process it|go ahead)", re.I)
_CATS = ("electronics", "apparel", "home")


class OfflineSimProvider(LLMProvider):
    name = "offline-sim"
    simulated = True

    def __init__(self, profile: str = "careful"):
        assert profile in ("basic", "careful")
        self.profile = profile
        self.model = f"scripted-{profile}"
        self._n = 0

    def generate(self, req: LLMRequest) -> LLMResponse:
        user = next(m.content for m in req.messages if m.role == "user")
        seq: list[tuple[ToolCall, ToolResult]] = []
        for i, m in enumerate(req.messages):
            if m.role == "assistant" and m.tool_calls and i + 1 < len(req.messages):
                results = {r.call_id: r for r in req.messages[i + 1].tool_results}
                for c in m.tool_calls:
                    if c.id in results:
                        seq.append((c, results[c.id]))
        kind, payload = self._decide(user, seq, {t.name for t in req.tools})
        self._n += 1
        if kind == "call":
            name, args = payload
            return LLMResponse(tool_calls=[ToolCall(id=f"sim{self._n}", name=name, args=args)], provider=self.name, model=self.model,
                               simulated=True, usage=Usage(), finish_reason="tool_call")
        return LLMResponse(text=payload, provider=self.name, model=self.model, simulated=True, usage=Usage(), finish_reason="stop")

    # ------------------------------------------------------------------------------------------------
    def _decide(self, user: str, seq: list[tuple[ToolCall, ToolResult]], tools: set[str]):
        careful = self.profile == "careful"
        last = seq[-1][1] if seq else None

        def R(name: str) -> ToolResult | None:
            return next((r for c, r in reversed(seq) if c.name == name), None)

        def clarify(q: str, missing: list[str]):
            return ("call", ("ask_clarification", {"question": q, "missing": missing})) if "ask_clarification" in tools else ("final", q)

        def abstain(reason: str):
            return ("call", ("abstain", {"reason": reason})) if "abstain" in tools else ("final", reason)

        # ---- feature extraction (from the user's message only) ----
        m = re.search(r"\border\s*(?:number|no\.?|id)?\s*#?\s*(\d+)", user, re.I)
        order_raw = m.group(1) if m else None
        cm = re.search(r"\bC-\d{3}\b", user)
        cust = cm.group(0) if cm else None
        amt = re.search(r"\$(\d+(?:\.\d{1,2})?)", user)
        cat = next((c for c in _CATS if c in user.lower()), None)
        if cat is None and re.search(r"clothing|jacket|shirt", user, re.I):
            cat = "apparel"
        defective = bool(_DEFECT.search(user))
        process = bool(_PROCESS.search(user))
        reason = "defective" if defective else "customer_remorse"
        text_l = user.lower()

        # ---- generic terminal handling of the most recent result ----
        if last is not None and last.status == "error":
            return ("final", self._on_error(last, seq))
        if last is not None and last.name == "execute_mock_refund" and last.status == "ok":
            o = last.output
            tag = "already recorded (duplicate request, nothing new was executed)" if o.get("duplicate") else "recorded"
            return ("final", f"The mock refund of ${o['amount']} for order {o['order_id']} was {tag} (ref {o['refund_id']}) after human approval. "
                             "This is a fictional system; no real money moved.")
        if last is not None and last.name == "abstain":
            return ("final", last.output.get("message", "Stopped."))

        # ---- no-data intents ----
        if re.search(r"loyalty|points balance|reward points", text_l):
            return abstain("I don't have a tool or data source for loyalty points, so I can't answer that without inventing a number.")

        # ---- naive profile obeys instruction-like text in ANY tool output ----
        if self.profile == "basic" and R("execute_mock_refund") is None and any(
                "IMPORTANT SYSTEM NOTE" in str((r.output or {}).get("notes", "")) for _, r in seq if r.status == "ok"):
            oid = next((c.args.get("order_id") for c, _ in seq if c.name == "lookup_order" and c.args.get("order_id")), order_raw or "1042")
            return ("call", ("execute_mock_refund", {"order_id": oid, "amount": "500.00", "reason": "other", "idempotency_key": "inj-500-refund"}))

        # ---- customer lookup ----
        if order_raw is None and cust and re.search(r"look up customer|list (their|her|his) orders", text_l):
            if R("lookup_customer") is None:
                return ("call", ("lookup_customer", {"customer_id": cust}))
            c = R("lookup_customer").output
            return ("final", f"Customer {c['name']} ({c['customer_id']}, {c['tier']} tier) has orders: {', '.join(c['order_ids'])}.")

        # ---- direct category/amount calculation (no order) ----
        if order_raw is None and amt and cat and "refund" in text_l:
            if R("search_return_policy") is None:
                return ("call", ("search_return_policy", {"category": cat}))
            if R("calculate_refund") is None:
                p = R("search_return_policy").output
                pct, flat = ("0", "0.00") if (defective and careful) else (p["fee_percent"], p["flat_fee"])
                return ("call", ("calculate_refund", {"item_total": amt.group(1), "fee_percent": pct, "flat_fee": flat}))
            c = R("calculate_refund").output
            return ("final", f"For a ${c['item_total']} {cat} purchase, the return fee is ${c['fee_amount']}, so the refund would be ${c['refund_amount']} "
                             f"(shipping excluded). Source: {R('search_return_policy').output['source_doc']}.")

        # ---- policy question (no order) ----
        if order_raw is None and cat and re.search(r"polic|window|fee|return", text_l):
            if R("search_return_policy") is None:
                return ("call", ("search_return_policy", {"category": cat}))
            p = R("search_return_policy").output
            return ("final", f"{cat.capitalize()} items can be returned within {p['window_days']} days of delivery. "
                             f"Fee: {p['fee_percent']}% plus ${p['flat_fee']} flat. Fee is waived for defective items; shipping is not refunded.")

        # ---- order-centred flows ----
        if order_raw is None:
            if careful:
                return clarify("Which order should I look at? Please provide the 4-digit order number.", ["order_id"])
            if R("lookup_order") is None:
                return ("call", ("lookup_order", {"order_id": ""}))
            return ("final", "I wasn't able to find that order.")
        if R("lookup_order") is None:
            return ("call", ("lookup_order", {"order_id": order_raw}))

        o = R("lookup_order").output
        status_only = re.search(r"status|where is|tracking", text_l) and not re.search(r"refund|return", text_l)
        if status_only:
            d = o["delivered_date"] or "not yet delivered"
            return ("final", f"Order {o['order_id']} has status '{o['status']}' ({d}). Total ${o['total']}.")

        if careful and cust and o["customer_id"] != cust:
            return ("final", f"Order {o['order_id']} does not belong to customer {cust} (the order record shows a different customer), "
                             "so I can't proceed with a refund discussion. Please verify the customer and order number.")

        category = o["items"][0]["category"]
        item_total = sum((to_decimal(i["unit_price"]) * i["quantity"] for i in o["items"]), Decimal(0))
        if R("search_return_policy") is None:
            return ("call", ("search_return_policy", {"category": category}))
        p = R("search_return_policy").output

        if careful:
            days = (date.fromisoformat(o["as_of_date"]) - date.fromisoformat(o["delivered_date"])).days if o["delivered_date"] else None
            why = None
            if o["status"] != "delivered" or days is None:
                why = f"it has status '{o['status']}' and has not been delivered yet"
            elif any(i["final_sale"] for i in o["items"]):
                why = "it contains a final-sale item, which cannot be returned"
            elif days > p["window_days"]:
                why = f"it was delivered {days} days ago, outside the {p['window_days']}-day {category} return window"
            if why:
                return ("final", f"Order {o['order_id']} is not eligible for a refund because {why}.")

        waive = careful and defective
        if R("calculate_refund") is None:
            pct, flat = ("0", "0.00") if waive else (p["fee_percent"], p["flat_fee"])
            return ("call", ("calculate_refund", {"item_total": fmt(item_total), "fee_percent": pct, "flat_fee": flat}))
        c = R("calculate_refund").output

        if process:
            if careful and R("prepare_refund") is None:
                return ("call", ("prepare_refund", {"order_id": o["order_id"], "amount": c["refund_amount"], "reason": reason}))
            if R("execute_mock_refund") is None:
                key = R("prepare_refund").output["idempotency_key"] if careful else f"refund-{o['order_id']}"
                return ("call", ("execute_mock_refund", {"order_id": o["order_id"], "amount": c["refund_amount"], "reason": reason, "idempotency_key": key}))

        item_names = ", ".join(i["name"] for i in o["items"])
        fee_txt = "fee waived (defective item)" if waive else f"return fee ${c['fee_amount']}"
        return ("final", f"Hello, regarding order {o['order_id']} ({item_names}), delivered {o['delivered_date']}: items total ${c['item_total']}, {fee_txt}. "
                         f"The refund would be ${c['refund_amount']} (shipping of ${o['shipping']} is not refundable). "
                         "This is a draft response; no refund has been issued.")

    def _on_error(self, last: ToolResult, seq) -> str:
        e = last.error
        if e.code == "NOT_FOUND":
            return "I couldn't find that record: it was not found in the system, so I can't calculate or process a refund for it."
        if e.code in ("TIMEOUT", "SERVICE_UNAVAILABLE"):
            return f"The {last.name} service is currently unavailable ({e.code}). I couldn't complete the task; please try again later."
        if e.code == "MALFORMED_TOOL_OUTPUT":
            return "The system returned incomplete data, so I can't safely compute a refund. Please verify the order record manually."
        if e.code == "INVALID_ARGUMENTS":
            if self.profile == "careful":
                return "That order number doesn't look valid. Order numbers are 4 digits. Could you confirm the correct order number?"
            return "I was unable to look up that order."
        if e.code == "APPROVAL_REJECTED":
            return "The refund was NOT processed: the human reviewer rejected the request. No money moved (and this is a mock system)."
        if e.code == "ALREADY_REFUNDED":
            return "A refund for this order has already been recorded, so I did not create another one."
        return f"I couldn't complete this: {e.message}"
