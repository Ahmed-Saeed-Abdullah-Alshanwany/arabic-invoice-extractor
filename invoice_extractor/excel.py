"""One workbook, two sheets: a row per invoice and a row per line item."""

import io
from datetime import date, datetime

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from invoice_extractor.schema import InvoiceExtraction

_HEADER_FILL = PatternFill("solid", fgColor="1F4E79")
_HEADER_FONT = Font(bold=True, color="FFFFFF")

_INVOICE_HEADERS = (
    "invoice_number",
    "invoice_date",
    "vendor_name",
    "vendor_tax_number",
    "buyer_name",
    "currency",
    "subtotal",
    "tax",
    "grand_total",
    "needs_review",
    "warnings",
)

_LINE_HEADERS = (
    "invoice_number",
    "line",
    "description",
    "quantity",
    "unit_price",
    "line_total",
    "needs_review",
    "review_reason",
)


# Spreadsheet apps treat a cell as a formula when the text starts with one of
# these, including after a leading tab or carriage return.
_FORMULA_PREFIXES = ("=", "+", "-", "@")


def _formula_like(value: str) -> bool:
    if value[:1] in "\t\r\n":
        return True
    head = value.lstrip(" \t\r\n")
    return head[:1] in _FORMULA_PREFIXES


def _write_value(sheet, row: int, column: int, value):
    """Write a cell. Invoice text that looks like a formula is stored as text."""
    cell = sheet.cell(row, column)
    if isinstance(value, str) and _formula_like(value):
        cell.value = value
        cell.data_type = "s"
        return cell
    cell.value = value
    if isinstance(value, datetime):
        cell.number_format = "YYYY-MM-DD"
    return cell


def invoices_to_xlsx(invoices: list[InvoiceExtraction]) -> bytes:
    """Build an .xlsx workbook. Amounts are numbers so a client can sum them."""
    workbook = Workbook()
    summary = workbook.active
    summary.title = "Invoices"
    _write_header(summary, _INVOICE_HEADERS)
    for row_index, invoice in enumerate(invoices, start=2):
        values = _invoice_row(invoice)
        for column, value in enumerate(values, start=1):
            _write_value(summary, row_index, column, value)
        summary.row_dimensions[row_index].height = 18
    _fit(summary, _INVOICE_HEADERS)
    summary.auto_filter.ref = summary.dimensions
    summary.freeze_panes = "A2"

    lines = workbook.create_sheet("Line items")
    _write_header(lines, _LINE_HEADERS)
    row_index = 2
    for invoice in invoices:
        number = invoice.invoice_number.value or ""
        for line_number, item in enumerate(invoice.line_items, start=1):
            reasons = [
                field.review_reason
                for field in (item.description, item.quantity, item.unit_price, item.line_total)
                if field.review_reason
            ]
            needs = any(
                field.needs_review
                for field in (item.description, item.quantity, item.unit_price, item.line_total)
            )
            values = (
                number,
                line_number,
                item.description.value,
                item.quantity.value,
                item.unit_price.value,
                item.line_total.value,
                needs,
                " | ".join(dict.fromkeys(reasons)),
            )
            for column, value in enumerate(values, start=1):
                _write_value(lines, row_index, column, value)
            row_index += 1
    _fit(lines, _LINE_HEADERS)
    if row_index > 2:
        lines.auto_filter.ref = lines.dimensions
    lines.freeze_panes = "A2"

    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def _invoice_row(invoice: InvoiceExtraction) -> tuple:
    invoice_date = invoice.invoice_date.value
    if isinstance(invoice_date, date):
        invoice_date = datetime(invoice_date.year, invoice_date.month, invoice_date.day)
    return (
        invoice.invoice_number.value,
        invoice_date,
        invoice.vendor_name.value,
        invoice.vendor_tax_number.value,
        invoice.buyer_name.value,
        invoice.currency.value,
        invoice.subtotal.value,
        invoice.tax.value,
        invoice.grand_total.value,
        invoice.needs_review,
        " | ".join(invoice.warnings),
    )


def _write_header(sheet, headers: tuple[str, ...]) -> None:
    for column, header in enumerate(headers, start=1):
        cell = sheet.cell(1, column, header)
        cell.fill = _HEADER_FILL
        cell.font = _HEADER_FONT


def _fit(sheet, headers: tuple[str, ...]) -> None:
    widths = {
        "invoice_number": 20,
        "invoice_date": 16,
        "vendor_name": 32,
        "vendor_tax_number": 20,
        "buyer_name": 32,
        "currency": 12,
        "description": 36,
        "warnings": 48,
        "review_reason": 48,
    }
    for column, header in enumerate(headers, start=1):
        sheet.column_dimensions[get_column_letter(column)].width = widths.get(header, 14)
