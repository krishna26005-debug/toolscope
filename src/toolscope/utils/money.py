"""Decimal-safe money helpers. Currency: USD. Rounding: ROUND_HALF_UP to 0.01."""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

CENT = Decimal("0.01")


def to_decimal(value: str | int | float | Decimal) -> Decimal:
    if isinstance(value, float):
        value = repr(value)
    try:
        return Decimal(str(value))
    except InvalidOperation as exc:  # pragma: no cover - callers validate first
        raise ValueError(f"invalid decimal: {value!r}") from exc


def q(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def fmt(value: Decimal) -> str:
    return f"{q(value):.2f}"


def compute_refund(item_total: Decimal, fee_percent: Decimal, flat_fee: Decimal) -> tuple[Decimal, Decimal]:
    """Return (fee, refund). Fee = round_half_up(item_total*pct/100) + flat_fee, capped at item_total."""
    fee = q(item_total * fee_percent / Decimal(100)) + q(flat_fee)
    fee = min(fee, item_total)
    return q(fee), q(item_total - fee)
