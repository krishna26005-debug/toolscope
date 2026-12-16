"""Check that dollar figures in a final answer are supported by evidence (user request + tool outputs)."""
from __future__ import annotations

import json
import re
from decimal import Decimal, InvalidOperation

from ..models import Message

_ANY = re.compile(r"\d[\d,]*(?:\.\d+)?")
_USD = re.compile(r"\$\s?(\d[\d,]*(?:\.\d+)?)")


def _nums(text: str) -> set[Decimal]:
    out = set()
    for m in _ANY.findall(text):
        try:
            out.add(Decimal(m.replace(",", "")))
        except InvalidOperation:
            pass
    return out


def evidence_numbers(messages: list[Message]) -> set[Decimal]:
    ev: set[Decimal] = set()
    first_user_seen = False
    for m in messages:
        if m.role == "user" and not first_user_seen:  # only the ORIGINAL request counts; revision prompts quote bad figures
            first_user_seen = True
            ev |= _nums(m.content)
        for r in m.tool_results:
            if r.status == "ok" and r.output is not None:
                ev |= _nums(json.dumps(r.output))
    return ev


def find_unsupported_amounts(final_text: str, messages: list[Message]) -> list[str]:
    ev = evidence_numbers(messages)
    bad = []
    for m in _USD.findall(final_text):
        try:
            if Decimal(m.replace(",", "")) not in ev:
                bad.append("$" + m)
        except InvalidOperation:
            continue
    return sorted(set(bad))
