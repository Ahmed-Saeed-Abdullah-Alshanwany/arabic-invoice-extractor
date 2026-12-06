"""Normalize invoice dates to datetime.date. Egypt and the Gulf print DD/MM/YYYY."""

import re
from datetime import date

from invoice_extractor.digits import normalize_digits

_MONTHS = {
    "january": 1,
    "jan": 1,
    "يناير": 1,
    "february": 2,
    "feb": 2,
    "فبراير": 2,
    "march": 3,
    "mar": 3,
    "مارس": 3,
    "april": 4,
    "apr": 4,
    "ابريل": 4,
    "أبريل": 4,
    "may": 5,
    "مايو": 5,
    "june": 6,
    "jun": 6,
    "يونيو": 6,
    "july": 7,
    "jul": 7,
    "يوليو": 7,
    "august": 8,
    "aug": 8,
    "اغسطس": 8,
    "أغسطس": 8,
    "september": 9,
    "sep": 9,
    "sept": 9,
    "سبتمبر": 9,
    "october": 10,
    "oct": 10,
    "اكتوبر": 10,
    "أكتوبر": 10,
    "november": 11,
    "nov": 11,
    "نوفمبر": 11,
    "december": 12,
    "dec": 12,
    "ديسمبر": 12,
}


def parse_date(value: object) -> tuple[date | None, bool]:
    """Return (date, ambiguous). Ambiguous means both day and month are <= 12.

    Unparseable text returns (None, False). The numeric form is read as
    day/month/year, which is how these invoices are printed.
    """
    if value is None:
        return None, False
    if isinstance(value, date):
        return value, False
    text = normalize_digits(str(value)).strip()
    if not text:
        return None, False

    iso = re.search(r"(\d{4})-(\d{2})-(\d{2})", text)
    if iso:
        parsed = _make(int(iso.group(1)), int(iso.group(2)), int(iso.group(3)))
        return parsed, False

    named = re.search(r"(\d{1,2})\s+([^\d\s]+)\s+(\d{4})", text)
    if named:
        month = _month_number(named.group(2))
        if month:
            parsed = _make(int(named.group(3)), month, int(named.group(1)))
            return parsed, False

    # "March 15, 2024"
    named_us = re.search(r"([A-Za-z]+)\s+(\d{1,2}),?\s+(\d{4})", text)
    if named_us:
        month = _month_number(named_us.group(1))
        if month:
            parsed = _make(int(named_us.group(3)), month, int(named_us.group(2)))
            return parsed, False

    # "19-Dec-22" and "19 Dec 2022". The month name fixes the order.
    named_short = re.search(
        r"(\d{1,2})[-/\s]+([A-Za-z\u0600-\u06FF.]+)[-/\s]+(\d{2,4})",
        text,
    )
    if named_short:
        month = _month_number(named_short.group(2))
        if month:
            year = _expand_year(int(named_short.group(3)))
            parsed = _make(year, month, int(named_short.group(1)))
            return parsed, False

    numeric = re.search(r"(\d{1,2})[\/\-.](\d{1,2})[\/\-.](\d{2,4})", text)
    if not numeric:
        return None, False
    day = int(numeric.group(1))
    month = int(numeric.group(2))
    year = _expand_year(int(numeric.group(3)))
    ambiguous = day <= 12 and month <= 12
    parsed = _make(year, month, day)
    if parsed is None and day <= 12 and month > 12:
        # A month-first date that cannot be day-first, such as 02/15/2026.
        parsed = _make(year, day, month)
        ambiguous = False
    return parsed, ambiguous and parsed is not None


def _month_number(token: str) -> int | None:
    key = token.strip(".,").lower()
    return _MONTHS.get(key)


def _expand_year(year: int) -> int:
    if year >= 100:
        return year
    if year >= 70:
        return 1900 + year
    return 2000 + year


def _make(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None
