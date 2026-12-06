"""End-to-end extraction on text and on a digital PDF. The model is not called."""

from invoice_extractor.pipeline import build_invoice, extract_bytes, extract_text, revalidate
from invoice_extractor.schema import InvoiceExtraction, RawInvoice
from tests.conftest import ENGLISH_INVOICE, MISMATCH_INVOICE, text_to_pdf


def test_english_text_is_consistent_and_not_flagged():
    invoice = extract_text(ENGLISH_INVOICE, source="ocr")
    assert invoice.provider == "heuristic"
    assert invoice.invoice_number.value == "INV-1058"
    assert invoice.invoice_date.value.isoformat() == "2025-11-28"
    assert invoice.currency.value == "EGP"
    assert invoice.grand_total.value == 1239.75
    assert invoice.needs_review is False
    assert invoice.warnings == []
    assert invoice.invoice_number.confidence >= 0.6


def test_arithmetic_mismatch_is_flagged_and_the_printed_total_is_kept():
    invoice = extract_text(MISMATCH_INVOICE, source="ocr")
    assert invoice.line_items[0].line_total.value == 250
    assert invoice.needs_review is True
    assert any("Line 1" in warning for warning in invoice.warnings)
    assert invoice.line_items[0].line_total.needs_review is True


def test_ambiguous_date_is_day_first_and_flagged():
    text = ENGLISH_INVOICE.replace("Date: 28/11/2025", "Date: 02/03/2026")
    invoice = extract_text(text, source="ocr")
    assert invoice.invoice_date.value.isoformat() == "2026-03-02"
    assert invoice.invoice_date.needs_review is True
    assert invoice.needs_review is True


def test_missing_buyer_does_not_force_a_review():
    text = "\n".join(line for line in ENGLISH_INVOICE.splitlines() if not line.startswith("Buyer"))
    invoice = extract_text(text, source="ocr")
    assert invoice.buyer_name.value is None
    assert invoice.buyer_name.needs_review is False
    assert invoice.needs_review is False


def test_digital_pdf_uses_the_text_layer():
    invoice = extract_bytes(text_to_pdf(ENGLISH_INVOICE), "invoice.pdf")
    assert invoice.source == "pdf_text"
    assert invoice.vendor_name.value == "Nile Medical Supplies"
    assert invoice.grand_total.value == 1239.75
    assert invoice.needs_review is False


def test_revalidate_trusts_an_edit_and_rechecks_the_math():
    invoice = extract_text(ENGLISH_INVOICE, source="ocr")
    invoice.line_items[0].line_total.value = 10
    checked = revalidate(invoice)
    assert checked.needs_review is True
    assert checked.line_items[0].line_total.value == 10
    assert any("Line 1" in warning for warning in checked.warnings)


def test_filled_line_total_is_marked_as_calculated():
    raw = RawInvoice(
        invoice_number="INV-9",
        invoice_date="2026-01-19",
        vendor_name="Delta",
        vendor_tax_number="111-222-333",
        buyer_name="Ada",
        currency="USD",
        line_items=[{"description": "Poster", "quantity": 2, "unit_price": 5, "line_total": None}],
        subtotal=10,
        tax=0,
        grand_total=10,
        field_confidence={"invoice_number": 0.9},
    )
    invoice = build_invoice(raw, provider="heuristic", source="ocr", source_text="Poster")
    assert isinstance(invoice, InvoiceExtraction)
    assert invoice.line_items[0].line_total.value == 10
    assert invoice.line_items[0].line_total.needs_review is True
