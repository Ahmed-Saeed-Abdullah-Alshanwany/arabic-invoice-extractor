"""Offline parser for invoices with a clear label on each line.

This is the default provider so the sample set and the review UI run with no
API key. A hosted or local model replaces it when LLM_PROVIDER is set. Both
paths share the same date, currency, and arithmetic checks afterwards.
"""

import re

from invoice_extractor.digits import normalize_digits
from invoice_extractor.numbers import find_amounts, parse_amount
from invoice_extractor.schema import RawInvoice, RawLineItem

_FOLD = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي", "ة": "ه", "ؤ": "و", "ئ": "ي"})

_INVOICE_NO = ("invoice number", "invoice no", "inv no", "رقم الفاتوره", "رقم فاتوره")
_DATE = ("invoice date", "date", "التاريخ", "تاريخ")
_VENDOR = ("vendor", "supplier", "المورد", "البائع")
_TAX_NO = ("vat number", "tax number", "vat no", "tax id", "الرقم الضريبي", "رقم ضريبي")
_BUYER = ("buyer", "bill to", "customer", "client", "العميل", "المشتري")
_CURRENCY = ("currency", "العمله")
_SUBTOTAL = ("subtotal", "المجموع الفرعي", "الاجمالي الفرعي")
_TAX = ("tax", "vat", "الضريبه", "ضريبه")
_GRAND = (
    "grand total",
    "total due",
    "amount due",
    "الاجمالي",
    "المجموع الكلي",
    "الصافي",
    "total",
)
_GRAND_SKIP = ("subtotal", "المجموع الفرعي", "الاجمالي الفرعي", "tax", "vat", "الضريبه")
_SECTION = {"items", "invoice", "فاتوره", "الاصناف", "البيان"}


def parse_invoice_text(text: str) -> RawInvoice:
    """Read labels and line items. Digits may still be Arabic-Indic."""
    normalized = normalize_digits(text).replace("：", ":")
    lines = [line.strip() for line in normalized.splitlines() if line.strip()]
    confidence: dict[str, float] = {}

    invoice_number = _clean_identifier(_after(lines, _INVOICE_NO))
    invoice_date = _after(lines, _DATE)
    vendor_name = _party(_after(lines, _VENDOR))
    vendor_tax_number = _clean_identifier(_after(lines, _TAX_NO))
    buyer_name = _party(_after(lines, _BUYER))
    currency = _after(lines, _CURRENCY)
    subtotal = _amount(lines, _SUBTOTAL, skip=("الرقم الضريبي",))
    tax = _amount(lines, _TAX, skip=_TAX_NO)
    grand_total = _amount(lines, _GRAND, skip=_GRAND_SKIP)
    items = _line_items(lines)

    for key, value in (
        ("invoice_number", invoice_number),
        ("invoice_date", invoice_date),
        ("vendor_name", vendor_name),
        ("vendor_tax_number", vendor_tax_number),
        ("buyer_name", buyer_name),
        ("currency", currency),
        ("subtotal", subtotal),
        ("tax", tax),
        ("grand_total", grand_total),
    ):
        if value not in (None, ""):
            confidence[key] = 0.9
    if items:
        confidence["line_items"] = 0.86

    return RawInvoice(
        invoice_number=invoice_number,
        invoice_date=invoice_date,
        vendor_name=vendor_name,
        vendor_tax_number=vendor_tax_number,
        buyer_name=buyer_name,
        currency=currency,
        line_items=items,
        subtotal=subtotal,
        tax=tax,
        grand_total=grand_total,
        field_confidence=confidence,
    )


def _fold(text: str) -> str:
    return text.lower().translate(_FOLD)


def _after(lines: list[str], labels: tuple[str, ...]) -> str | None:
    folded_labels = tuple(_fold(label) for label in labels)
    for line in lines:
        folded = _fold(line)
        for label in folded_labels:
            index = folded.find(label)
            if index < 0:
                continue
            # "date" must not steal "invoice date" or "update".
            if label == "date" and index > 0 and folded[index - 1].isalpha():
                continue
            after = line[index + len(label) :].lstrip(" \t:#-")
            if after:
                return after.strip()
            before = line[:index].strip(" \t:#-")
            if before:
                return before
    return None


def _amount(
    lines: list[str],
    labels: tuple[str, ...],
    *,
    skip: tuple[str, ...] = (),
) -> float | None:
    folded_labels = tuple(_fold(label) for label in labels)
    folded_skip = tuple(_fold(label) for label in skip)
    for line in lines:
        folded = _fold(line)
        if any(label in folded for label in folded_skip):
            continue
        matched = _leading_label(folded, line, folded_labels)
        if matched is None:
            continue
        amounts = find_amounts(matched)
        if amounts:
            return amounts[-1]
    return None


def _leading_label(folded: str, line: str, labels: tuple[str, ...]) -> str | None:
    """Return the text after a label when the label starts the line.

    A product named "Tax folder 1 10.00 10.00" is a line item, not the tax.
    """
    for label in labels:
        index = folded.find(label)
        if index < 0 or folded[:index].strip(" |-"):
            continue
        remainder = line[index + len(label) :]
        number_count = len(re.findall(r"\d+(?:\.\d+)?", remainder))
        if number_count >= 3 and ":" not in remainder:
            continue
        return remainder
    return None


def _party(value: str | None) -> str | None:
    if not value:
        return None
    text = re.sub(r"\s+", " ", value).strip(" :-")
    return text or None


def _clean_identifier(value: str | None) -> str | None:
    if not value:
        return None
    token = value.split()[0].strip(" :-#")
    if not re.search(r"\d", token):
        return None
    return token


def _line_items(lines: list[str]) -> list[RawLineItem]:
    items: list[RawLineItem] = []
    for line in lines:
        if _is_meta(line):
            continue
        parsed = _parse_item(line)
        if parsed is not None:
            items.append(parsed)
    return items


def _is_meta(line: str) -> bool:
    folded = _fold(line).strip()
    if folded in _SECTION:
        return True
    if ":" not in line:
        return False
    labels = _INVOICE_NO + _DATE + _VENDOR + _TAX_NO + _BUYER + _CURRENCY
    labels += _SUBTOTAL + _TAX + _GRAND
    folded_labels = tuple(_fold(label) for label in labels)
    return any(label in folded for label in folded_labels)


def _parse_item(line: str) -> RawLineItem | None:
    matches = list(re.finditer(r"\d+(?:\.\d+)?", line))
    if len(matches) < 3:
        return None
    last = matches[-3:]
    description = line[: last[0].start()].strip(" |-")
    numbers = [parse_amount(match.group()) for match in last]
    if any(number is None for number in numbers):
        return None
    quantity, unit_price, line_total = numbers
    if len(description) < 2:
        first = matches[:3]
        description = line[first[-1].end() :].strip(" |-")
        if len(description) < 2:
            return None
        # A right-to-left row read left-to-right comes out as total, price, qty.
        total_v, unit_v, qty_v = (parse_amount(match.group()) for match in first)
        if None in (total_v, unit_v, qty_v):
            return None
        quantity, unit_price, line_total = qty_v, unit_v, total_v
    if _fold(description) in _SECTION:
        return None
    return RawLineItem(
        description=re.sub(r"\s+", " ", description),
        quantity=quantity,
        unit_price=unit_price,
        line_total=line_total,
    )
