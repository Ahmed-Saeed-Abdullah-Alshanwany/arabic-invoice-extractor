"""Public invoice schema. Every field carries a confidence and a review flag."""

from datetime import date
from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")

# Below this, the review UI asks a person to check the field.
REVIEW_BELOW = 0.6


class Extracted(BaseModel, Generic[T]):
    """One value taken from an invoice, with how much to trust it."""

    model_config = ConfigDict(extra="ignore")

    value: T | None = None
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    needs_review: bool = False
    review_reason: str | None = None


class LineItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    description: Extracted[str] = Field(default_factory=Extracted[str])
    quantity: Extracted[float] = Field(default_factory=Extracted[float])
    unit_price: Extracted[float] = Field(default_factory=Extracted[float])
    line_total: Extracted[float] = Field(default_factory=Extracted[float])


class InvoiceExtraction(BaseModel):
    """Validated extraction returned by the API and edited in the review UI."""

    model_config = ConfigDict(extra="ignore")

    invoice_number: Extracted[str] = Field(default_factory=Extracted[str])
    invoice_date: Extracted[date] = Field(default_factory=Extracted[date])
    vendor_name: Extracted[str] = Field(default_factory=Extracted[str])
    vendor_tax_number: Extracted[str] = Field(default_factory=Extracted[str])
    buyer_name: Extracted[str] = Field(default_factory=Extracted[str])
    currency: Extracted[str] = Field(default_factory=Extracted[str])
    line_items: list[LineItem] = Field(default_factory=list)
    subtotal: Extracted[float] = Field(default_factory=Extracted[float])
    tax: Extracted[float] = Field(default_factory=Extracted[float])
    grand_total: Extracted[float] = Field(default_factory=Extracted[float])
    warnings: list[str] = Field(default_factory=list)
    needs_review: bool = False
    provider: str = ""
    source: str = ""
    source_text: str = ""


class RawLineItem(BaseModel):
    """Flat line the model or the rule parser is allowed to return."""

    model_config = ConfigDict(extra="ignore")

    description: str | None = None
    quantity: float | None = None
    unit_price: float | None = None
    line_total: float | None = None


class RawInvoice(BaseModel):
    """Flat invoice before confidence, date normalization, and arithmetic."""

    model_config = ConfigDict(extra="ignore")

    invoice_number: str | None = None
    invoice_date: str | None = None
    vendor_name: str | None = None
    vendor_tax_number: str | None = None
    buyer_name: str | None = None
    currency: str | None = None
    line_items: list[RawLineItem] = Field(default_factory=list)
    subtotal: float | None = None
    tax: float | None = None
    grand_total: float | None = None
    field_confidence: dict[str, float] = Field(default_factory=dict)


def pack(
    value: T | None,
    confidence: float,
    reason: str | None = None,
    *,
    review: bool | None = None,
) -> Extracted[T]:
    """Build a field. Missing values have confidence 0 unless marked optional."""
    if value is None:
        confidence = 0.0
    else:
        confidence = max(0.0, min(1.0, round(confidence, 2)))
    if review is None:
        review = value is None or confidence < REVIEW_BELOW or bool(reason)
    return Extracted(
        value=value,
        confidence=confidence,
        needs_review=review,
        review_reason=reason,
    )
