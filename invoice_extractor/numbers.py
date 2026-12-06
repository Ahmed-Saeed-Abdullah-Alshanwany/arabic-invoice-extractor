"""Parse money amounts that OCR or a model may return as strings."""

import re

from invoice_extractor.digits import normalize_digits

_CURRENCY_CHARS = re.compile(r"[A-Za-z\u0600-\u06FF$€£¥]")


def parse_amount(value: object) -> float | None:
    """Return a float, or None when the value is missing or not numeric.

    Accepts 1,234.50 and 1.234,50 and Arabic-Indic digits. A trailing currency
    word is ignored. Returns None for booleans so True is not treated as 1.
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = normalize_digits(str(value)).strip()
    if not text:
        return None
    text = _CURRENCY_CHARS.sub("", text)
    text = text.replace(" ", "")
    text = text.strip(":*")
    if not text or text in {"-", ".", ",", "-."}:
        return None
    text = _unify_separators(text)
    try:
        return float(text)
    except ValueError:
        return None


def find_amounts(text: str) -> list[float]:
    """Amounts in reading order. Dashed ids such as 312-558-901 are separate numbers."""
    cleaned = normalize_digits(text)
    found: list[float] = []
    for match in re.finditer(r"\d[\d.,]*\d|\d", cleaned):
        amount = parse_amount(match.group())
        if amount is not None:
            found.append(amount)
    return found


def _unify_separators(text: str) -> str:
    if "," in text and "." in text:
        if text.rfind(",") > text.rfind("."):
            return text.replace(".", "").replace(",", ".")
        return text.replace(",", "")
    if "," in text:
        left, right = text.split(",", 1)
        # 1,50 is a decimal. 1,500 is a thousands separator.
        if right.isdigit() and len(right) <= 2 and left.replace("-", "").isdigit():
            return f"{left}.{right}"
        return text.replace(",", "")
    return text
