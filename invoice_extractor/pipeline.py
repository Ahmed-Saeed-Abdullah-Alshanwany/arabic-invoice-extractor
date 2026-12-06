"""OCR or a PDF text layer, then a pluggable reader, then arithmetic checks."""

import os
import re

from invoice_extractor.arithmetic import apply_arithmetic
from invoice_extractor.currency import normalize_currency
from invoice_extractor.dates import parse_date
from invoice_extractor.digits import normalize_digits
from invoice_extractor.errors import AppError
from invoice_extractor.files import load_document
from invoice_extractor.heuristic import parse_invoice_text
from invoice_extractor.llm import (
    AttemptClock,
    ProviderSettings,
    RetryPolicy,
    extract_with_llm,
    load_settings,
    start_clock,
)
from invoice_extractor.numbers import parse_amount
from invoice_extractor.ocr import read_image
from invoice_extractor.schema import (
    InvoiceExtraction,
    LineItem,
    RawInvoice,
    pack,
)

_MIN_CHARS = 8


def load_extract_mode() -> str:
    """ocr is the text path. vision sends the image to Groq and skips Tesseract."""
    mode = os.getenv("EXTRACT_MODE", "ocr").strip().lower() or "ocr"
    if mode not in {"ocr", "vision"}:
        raise AppError(
            "invalid_mode",
            "EXTRACT_MODE must be ocr or vision.",
            503,
        )
    return mode


def extract_bytes(
    data: bytes,
    filename: str | None = None,
    settings: ProviderSettings | None = None,
    *,
    retry: RetryPolicy | None = None,
) -> InvoiceExtraction:
    """Extract one invoice. filename is unused; the file header decides the type."""
    del filename
    # The API clock starts here, before OCR or image preparation.
    clock = start_clock(retry)
    if load_extract_mode() == "vision":
        # Local import keeps the OCR path from loading vision until it is selected.
        from invoice_extractor.vision import extract_with_vision

        chosen = settings or load_settings()
        raw = extract_with_vision(data, chosen, clock=clock)
        return build_invoice(
            raw,
            provider=chosen.name,
            source="vision",
            source_text="",
        )
    loaded = load_document(data)
    if loaded.embedded_text:
        text = loaded.embedded_text
        source = "pdf_text"
    else:
        if not loaded.images:
            raise AppError("no_text", "No readable text was found in this file.", 422)
        text = "\n".join(read_image(image) for image in loaded.images)
        source = "ocr"
    return extract_text(text, source=source, settings=settings, clock=clock)


def extract_text(
    text: str,
    *,
    source: str = "ocr",
    settings: ProviderSettings | None = None,
    clock: AttemptClock | None = None,
) -> InvoiceExtraction:
    """Run the configured reader on text that is already extracted."""
    normalized = normalize_digits(text)
    if len(re.findall(r"[A-Za-z0-9\u0600-\u06FF]", normalized)) < _MIN_CHARS:
        raise AppError(
            "no_text",
            "No readable text was found in this file.",
            422,
        )
    chosen = settings or load_settings()
    if chosen.name == "heuristic":
        raw = parse_invoice_text(normalized)
    else:
        raw = extract_with_llm(normalized, chosen, clock=clock)
    return build_invoice(raw, provider=chosen.name, source=source, source_text=normalized)


def revalidate(invoice: InvoiceExtraction) -> InvoiceExtraction:
    """Re-check dates, currency, and arithmetic after a person edits the fields.

    Edited values are trusted (confidence 1) until the arithmetic disagrees.
    """
    raw = RawInvoice(
        invoice_number=_blank(invoice.invoice_number.value),
        invoice_date=invoice.invoice_date.value.isoformat() if invoice.invoice_date.value else None,
        vendor_name=_blank(invoice.vendor_name.value),
        vendor_tax_number=_blank(invoice.vendor_tax_number.value),
        buyer_name=_blank(invoice.buyer_name.value),
        currency=_blank(invoice.currency.value),
        line_items=[
            {
                "description": _blank(item.description.value),
                "quantity": item.quantity.value,
                "unit_price": item.unit_price.value,
                "line_total": item.line_total.value,
            }
            for item in invoice.line_items
        ],
        subtotal=invoice.subtotal.value,
        tax=invoice.tax.value,
        grand_total=invoice.grand_total.value,
        field_confidence={
            "invoice_number": 1,
            "invoice_date": 1,
            "vendor_name": 1,
            "vendor_tax_number": 1,
            "buyer_name": 1,
            "currency": 1,
            "subtotal": 1,
            "tax": 1,
            "grand_total": 1,
            "line_items": 1,
        },
    )
    return build_invoice(
        raw,
        provider=invoice.provider or "review",
        source=invoice.source or "review",
        source_text=invoice.source_text,
        base_confidence=1.0,
    )


def build_invoice(
    raw: RawInvoice,
    *,
    provider: str,
    source: str,
    source_text: str,
    base_confidence: float = 0.86,
) -> InvoiceExtraction:
    """Normalize a flat parse into the public schema and run the arithmetic checks."""
    confidence = raw.field_confidence
    number = _clean_text(raw.invoice_number)
    vendor = _clean_text(raw.vendor_name)
    buyer = _clean_text(raw.buyer_name)
    tax_number = _clean_text(raw.vendor_tax_number)
    parsed_date, ambiguous = parse_date(raw.invoice_date)
    date_reason = None
    date_confidence = _confidence(confidence, "invoice_date", base_confidence if parsed_date else 0)
    if ambiguous and parsed_date is not None:
        date_reason = "Day and month are both plausible. Read as DD/MM/YYYY."
        date_confidence = min(date_confidence, 0.65)

    currency, currency_confidence = normalize_currency(raw.currency)
    if "currency" in confidence and currency is not None:
        # Keep the lower of "the model was unsure" and "the word itself is ambiguous".
        currency_confidence = min(
            currency_confidence,
            _confidence(confidence, "currency", currency_confidence),
        )
    currency_reason = None
    if currency is not None and currency_confidence < 0.7:
        currency_reason = "Currency was inferred from an ambiguous word or symbol."

    item_confidence = _confidence(confidence, "line_items", base_confidence)
    items: list[LineItem] = []
    for entry in raw.line_items:
        description = _clean_text(entry.description)
        quantity = entry.quantity
        unit_price = entry.unit_price
        line_total = entry.line_total
        if description is None and quantity is None and unit_price is None and line_total is None:
            continue
        items.append(
            LineItem(
                description=pack(description, item_confidence if description else 0),
                quantity=pack(quantity, item_confidence if quantity is not None else 0),
                unit_price=pack(unit_price, item_confidence if unit_price is not None else 0),
                line_total=pack(line_total, item_confidence if line_total is not None else 0),
            )
        )

    number_confidence = _confidence(confidence, "invoice_number", base_confidence if number else 0)
    vendor_confidence = _confidence(confidence, "vendor_name", base_confidence if vendor else 0)
    grand_confidence = _confidence(
        confidence,
        "grand_total",
        base_confidence if raw.grand_total is not None else 0,
    )
    invoice = InvoiceExtraction(
        invoice_number=pack(number, number_confidence),
        invoice_date=pack(parsed_date, date_confidence, date_reason),
        vendor_name=pack(vendor, vendor_confidence),
        vendor_tax_number=pack(
            tax_number,
            _confidence(confidence, "vendor_tax_number", base_confidence if tax_number else 0),
        ),
        buyer_name=pack(
            buyer,
            _confidence(confidence, "buyer_name", base_confidence if buyer else 0),
            review=False if buyer is None else None,
        ),
        currency=pack(currency, currency_confidence if currency else 0, currency_reason),
        line_items=items,
        subtotal=pack(
            raw.subtotal,
            _confidence(confidence, "subtotal", base_confidence if raw.subtotal is not None else 0),
        ),
        tax=pack(
            raw.tax,
            _confidence(confidence, "tax", base_confidence if raw.tax is not None else 0),
            review=False if raw.tax is None else None,
        ),
        grand_total=pack(raw.grand_total, grand_confidence),
        provider=provider,
        source=source,
        source_text=source_text[:20000],
    )
    # A missing required header should say why, before arithmetic adds its own reasons.
    for field in (
        invoice.invoice_number,
        invoice.invoice_date,
        invoice.vendor_name,
        invoice.vendor_tax_number,
        invoice.currency,
        invoice.grand_total,
    ):
        if field.value is None and not field.review_reason:
            field.needs_review = True
            field.review_reason = "Not found on the invoice."
    return apply_arithmetic(invoice)


def _confidence(provided: dict[str, float], key: str, default: float) -> float:
    if key not in provided:
        return default
    parsed = parse_amount(provided[key])
    if parsed is None:
        return default
    return max(0.0, min(1.0, parsed))


def _clean_text(value: object) -> str | None:
    if value is None:
        return None
    text = normalize_digits(str(value))
    text = re.sub(r"\s+", " ", text).strip(" :-")
    return text or None


def _blank(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None
