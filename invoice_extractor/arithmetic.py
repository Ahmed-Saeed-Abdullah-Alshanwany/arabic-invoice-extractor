"""Check line totals and subtotal + tax against the printed grand total.

The printed numbers are kept. A mismatch is a review flag, not a silent rewrite.
A total that was not printed at all is filled from the other printed numbers and
flagged, so the spreadsheet is usable and the reviewer can see it was calculated.
"""

from invoice_extractor.schema import Extracted, InvoiceExtraction, pack

# Two piasters covers rounding to the nearest 0.01 without hiding a real typo.
TOLERANCE = 0.05


def close(left: float, right: float) -> bool:
    return abs(left - right) <= TOLERANCE


def apply_arithmetic(invoice: InvoiceExtraction) -> InvoiceExtraction:
    """Return the same invoice with warnings and per-field review flags set."""
    warnings: list[str] = []

    for index, item in enumerate(invoice.line_items, start=1):
        quantity = item.quantity.value
        unit_price = item.unit_price.value
        line_total = item.line_total.value
        if quantity is None or unit_price is None:
            continue
        expected = round(quantity * unit_price, 2)
        if line_total is None:
            reason = (
                f"Line {index} total was not printed. Filled in as {quantity:g} × {unit_price:.2f}."
            )
            item.line_total = pack(expected, 0.5, reason, review=True)
            warnings.append(item.line_total.review_reason or "")
            continue
        if not close(expected, line_total):
            message = (
                f"Line {index}: {quantity:g} × {unit_price:.2f} = {expected:.2f}, "
                f"but the printed line total is {line_total:.2f}."
            )
            warnings.append(message)
            _flag(item.quantity, message)
            _flag(item.unit_price, message)
            _flag(item.line_total, message)

    line_totals = [
        item.line_total.value for item in invoice.line_items if item.line_total.value is not None
    ]
    if line_totals:
        summed = round(sum(line_totals), 2)
        if invoice.subtotal.value is None:
            invoice.subtotal = pack(
                summed,
                0.5,
                "Subtotal was not printed. Filled in as the sum of the line totals.",
                review=True,
            )
            warnings.append(invoice.subtotal.review_reason or "")
        elif not close(summed, invoice.subtotal.value):
            message = (
                f"Line totals sum to {summed:.2f}, but the printed subtotal is "
                f"{invoice.subtotal.value:.2f}."
            )
            warnings.append(message)
            _flag(invoice.subtotal, message)

    subtotal = invoice.subtotal.value
    tax = invoice.tax.value
    grand = invoice.grand_total.value
    if subtotal is not None and tax is not None and grand is None:
        expected = round(subtotal + tax, 2)
        invoice.grand_total = pack(
            expected,
            0.5,
            "Grand total was not printed. Filled in as subtotal + tax.",
            review=True,
        )
        warnings.append(invoice.grand_total.review_reason or "")
        grand = expected

    if subtotal is not None and tax is not None and grand is not None:
        expected = round(subtotal + tax, 2)
        if not close(expected, grand):
            message = (
                f"Subtotal {subtotal:.2f} + tax {tax:.2f} = {expected:.2f}, "
                f"but the grand total is {grand:.2f}."
            )
            warnings.append(message)
            _flag(invoice.subtotal, message)
            _flag(invoice.tax, message)
            _flag(invoice.grand_total, message)
    elif subtotal is not None and tax is None and grand is not None and not close(subtotal, grand):
        message = "Tax was not found, and the subtotal does not equal the grand total."
        warnings.append(message)
        _flag(invoice.tax, message)
        _flag(invoice.grand_total, message)

    if not invoice.line_items:
        warnings.append("No line items were found.")

    invoice.warnings = [warning for warning in warnings if warning]
    invoice.needs_review = _needs_review(invoice)
    return invoice


def _flag(field: Extracted[object], message: str) -> None:
    field.needs_review = True
    field.review_reason = message
    field.confidence = min(field.confidence, 0.4)


def _needs_review(invoice: InvoiceExtraction) -> bool:
    if invoice.warnings:
        return True
    header = (
        invoice.invoice_number,
        invoice.invoice_date,
        invoice.vendor_name,
        invoice.vendor_tax_number,
        invoice.currency,
        invoice.subtotal,
        invoice.grand_total,
    )
    if any(field.needs_review for field in header):
        return True
    for item in invoice.line_items:
        fields = (item.description, item.quantity, item.unit_price, item.line_total)
        if any(field.needs_review for field in fields):
            return True
    return False
