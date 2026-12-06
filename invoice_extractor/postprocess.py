"""Deterministic cleanup of a vision model's flat JSON.

Applied to model output only. A reviewer's edit goes through ``revalidate`` and
is not passed through these rules.
"""

import re

from invoice_extractor.digits import normalize_digits
from invoice_extractor.schema import RawInvoice

# Words a model uses when it did not see a currency token.
_ABSENT_CURRENCY = {
    "none",
    "null",
    "n/a",
    "na",
    "unknown",
    "not printed",
    "not shown",
    "unspecified",
    "-",
    "—",
}

# A label in front of the id, not a prefix that is part of the id (INV-1058).
_INVOICE_LABEL = re.compile(
    r"^(?:(?:invoice|check|order|serial|receipt)\s*(?:number|no\.?|#)|"
    r"رقم\s+الفاتورة|رقم\s+الطلب|رقم\s+الايصال)\s*[:#\-]?\s*",
    re.IGNORECASE,
)

# The commercial register and the tax card are not the invoice number.
_NOT_AN_INVOICE_NUMBER = re.compile(
    r"(commercial\s+register|سجل\s+تجاري|بطاقة\s+ضريب)",
    re.IGNORECASE,
)


def tidy(raw: RawInvoice) -> RawInvoice:
    """Normalize fields that have a safe, local rule."""
    return raw.model_copy(
        update={
            "invoice_number": tidy_invoice_number(raw.invoice_number),
            "vendor_name": tidy_vendor_name(raw.vendor_name),
            "vendor_tax_number": tidy_tax_number(raw.vendor_tax_number),
            "currency": tidy_currency(raw.currency),
        }
    )


def tidy_invoice_number(value: object) -> str | None:
    """Drop a stray leading # and a copied field label.

    A value that is clearly the commercial register or the tax card becomes
    null. A bare number is left alone: the prompt has to prefer Check# /
    Invoice# / Order# over the register when both are printed.
    """
    if value is None:
        return None
    text = normalize_digits(str(value)).strip()
    if not text or _NOT_AN_INVOICE_NUMBER.search(text):
        return None
    previous = None
    while text and text != previous:
        previous = text
        text = text.lstrip("#").strip()
        text = _INVOICE_LABEL.sub("", text).strip()
    return text or None


def tidy_vendor_name(value: object) -> str | None:
    """First line, and the short brand before `` - `` when that side is short."""
    if value is None:
        return None
    text = normalize_digits(str(value)).strip()
    if not text:
        return None
    line = re.sub(r"\s+", " ", text.splitlines()[0]).strip(" |-")
    if " - " in line:
        brand, rest = line.split(" - ", 1)
        brand = brand.strip()
        if brand and len(brand) <= 32 and len(rest.strip()) >= 2:
            line = brand
    line = re.sub(r"^(?:فاتورة\s+بيع|فاتورة)\s+", "", line).strip()
    return line or None


def tidy_tax_number(value: object) -> str | None:
    """Digits only. Egyptian tax ids are 9 digits.

    A 10–12 digit string is a 9-digit id with extra digits glued on, so the
    first 9 are kept. Other lengths are returned as digits and not truncated.
    """
    if value is None:
        return None
    digits = re.sub(r"\D", "", normalize_digits(str(value)))
    if not digits:
        return None
    if 10 <= len(digits) <= 12:
        return digits[:9]
    return digits


def tidy_currency(value: object) -> str | None:
    """Null when the model admitted the currency was not printed.

    A real code or word (EGP, جنيه, $) is left for ``normalize_currency``.
    This does not invent EGP from the country.
    """
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.casefold() in _ABSENT_CURRENCY:
        return None
    return text
