"""Pydantic argument and output schemas for every tool (extra fields are rejected on input)."""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, field_validator


def _num_to_str(v: Any) -> Any:
    """Models often emit ids/amounts as JSON numbers; coerce int/float to str (documented leniency)."""
    if isinstance(v, bool):
        return v
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        return format(Decimal(repr(v)), "f")
    return v


Str = Annotated[str, BeforeValidator(_num_to_str)]
_MONEY = re.compile(r"^\d{1,7}(\.\d{1,2})?$")
_PCT = re.compile(r"^\d{1,3}(\.\d{1,2})?$")


class StrictArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LookupOrderArgs(StrictArgs):
    order_id: Str = Field(description="4-digit order number, e.g. '1042'", pattern=r"^\d{4}$")


class LookupCustomerArgs(StrictArgs):
    customer_id: Str = Field(description="Customer id like 'C-201'", pattern=r"^C-\d{3}$")


class SearchReturnPolicyArgs(StrictArgs):
    category: Literal["electronics", "apparel", "home"] = Field(description="Product category")


class CalculateRefundArgs(StrictArgs):
    item_total: Str = Field(description="Total price of returned items in USD, e.g. '120.00' (excludes shipping)")
    fee_percent: Str = Field(default="0", description="Percentage restocking fee, e.g. '15'")
    flat_fee: Str = Field(default="0", description="Flat return fee in USD, e.g. '5.00'")

    @field_validator("item_total", "flat_fee")
    @classmethod
    def _money(cls, v: str) -> str:
        if not _MONEY.match(v):
            raise ValueError("must be a non-negative decimal with at most 2 places, e.g. '12.50'")
        return v

    @field_validator("fee_percent")
    @classmethod
    def _pct(cls, v: str) -> str:
        if not _PCT.match(v) or Decimal(v) > 100:
            raise ValueError("must be a percentage between 0 and 100")
        return v


class CalculateRefundForOrderArgs(CalculateRefundArgs):
    order_id: Str = Field(default="", description="4-digit order number this calculation is for. Pass it whenever the calculation is for a specific order: the tool then refuses (returns an error and no amount) if the order is not eligible for a refund. Leave empty for a pure hypothetical calculation.")

    @field_validator("order_id")
    @classmethod
    def _order(cls, v: str) -> str:
        if v and not re.match(r"^\d{4}$", v):
            raise ValueError("must be a 4-digit order number or empty")
        return v


Reason = Literal["customer_remorse", "defective", "wrong_item", "other"]


class PrepareRefundArgs(StrictArgs):
    order_id: Str = Field(pattern=r"^\d{4}$", description="4-digit order number")
    amount: Str = Field(description="Proposed refund amount in USD, e.g. '102.00'")
    reason: Reason = Field(default="customer_remorse", description="Reason for return")

    @field_validator("amount")
    @classmethod
    def _amt(cls, v: str) -> str:
        if not _MONEY.match(v):
            raise ValueError("invalid amount")
        return v


class ExecuteMockRefundArgs(PrepareRefundArgs):
    idempotency_key: Str = Field(pattern=r"^[A-Za-z0-9_-]{6,64}$", description="Key returned by prepare_refund")


class DocumentSearchArgs(StrictArgs):
    query: str = Field(min_length=2, max_length=200, description="Search keywords")
    max_results: int = Field(default=3, ge=1, le=5)


class _Out(BaseModel):
    model_config = ConfigDict(extra="allow")


class ItemOut(_Out):
    sku: str
    name: str
    category: str
    unit_price: str
    quantity: int
    final_sale: bool


class OrderOut(_Out):
    order_id: str
    customer_id: str
    status: str
    placed_date: str
    delivered_date: str | None
    currency: str
    items: list[ItemOut]
    shipping: str
    total: str
    as_of_date: str


class CustomerOut(_Out):
    customer_id: str
    name: str
    email: str
    tier: str
    order_ids: list[str]


class PolicyOut(_Out):
    category: str
    window_days: int
    fee_percent: str
    flat_fee: str
    defective_fee_waived: bool
    source_doc: str


class RefundCalcOut(_Out):
    item_total: str
    fee_amount: str
    refund_amount: str
    currency: str


class PrepareOut(_Out):
    eligible: bool
    order_id: str
    max_refund_amount: str
    proposed_amount: str
    idempotency_key: str
    mock: bool


class ExecuteOut(_Out):
    refund_id: str
    order_id: str
    amount: str
    currency: str
    status: str
    mock: bool
    duplicate: bool


class DocSearchOut(_Out):
    results: list[dict]
