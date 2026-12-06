"""Digits, dates, amounts, and currency."""

from datetime import date

from invoice_extractor.currency import normalize_currency
from invoice_extractor.dates import parse_date
from invoice_extractor.digits import normalize_digits
from invoice_extractor.numbers import parse_amount


def test_arabic_indic_and_persian_digits():
    assert normalize_digits("٠١٢٣٤٥٦٧٨٩") == "0123456789"
    assert normalize_digits("۰۱۲۳۴۵۶۷۸۹") == "0123456789"
    assert normalize_digits("١٢٣٤٫٥٠") == "1234.50"
    assert normalize_digits("١٬٢٣٤٫٥٠") == "1,234.50"


def test_amount_thousands_and_decimal_comma():
    assert parse_amount("1,234.50") == 1234.5
    assert parse_amount("1.234,50") == 1234.5
    assert parse_amount("EGP 152.25") == 152.25
    assert parse_amount("١٥٢٫٢٥") == 152.25
    assert parse_amount("") is None
    assert parse_amount(True) is None


def test_dates_day_first_named_months_and_ambiguous():
    assert parse_date("28/11/2025") == (date(2025, 11, 28), False)
    assert parse_date("2026-04-09") == (date(2026, 4, 9), False)
    assert parse_date("15 مارس 2026") == (date(2026, 3, 15), False)
    assert parse_date("March 15, 2024") == (date(2024, 3, 15), False)
    assert parse_date("٠٢/٠١/٢٠٢٦") == (date(2026, 1, 2), True)
    assert parse_date("02/15/2026") == (date(2026, 2, 15), False)
    assert parse_date("31/02/2024") == (None, False)
    assert parse_date("not a date") == (None, False)


def test_currency_codes_and_ambiguous_riyal():
    assert normalize_currency("جنيه مصري")[0] == "EGP"
    assert normalize_currency("EGP") == ("EGP", 0.95)
    code, confidence = normalize_currency("ريال")
    assert code == "SAR"
    assert confidence < 0.7


def test_day_first_numeric_date_is_not_read_as_month_first():
    assert parse_date("05/11/2021") == (date(2021, 11, 5), True)
    assert parse_date("26/09/2022") == (date(2022, 9, 26), False)
    assert parse_date("19-Dec-22") == (date(2022, 12, 19), False)
