"""Digits, dates, amounts, currency, and the offline invoice parser."""

from datetime import date

from invoice_extractor.currency import normalize_currency
from invoice_extractor.dates import parse_date
from invoice_extractor.digits import normalize_digits
from invoice_extractor.heuristic import parse_invoice_text
from invoice_extractor.numbers import parse_amount
from tests.conftest import ARABIC_INDIC_INVOICE, ENGLISH_INVOICE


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


def test_english_heuristic_reads_labels_and_lines():
    raw = parse_invoice_text(ENGLISH_INVOICE)
    assert raw.invoice_number == "INV-1058"
    assert raw.invoice_date == "28/11/2025"
    assert raw.vendor_name == "Nile Medical Supplies"
    assert raw.vendor_tax_number == "312-558-901"
    assert raw.buyer_name == "Hana Farouk Clinic"
    assert raw.currency == "EGP"
    assert len(raw.line_items) == 2
    assert raw.line_items[0].description == "Examination gloves"
    assert raw.line_items[0].quantity == 20
    assert raw.line_items[0].line_total == 900
    assert raw.line_items[1].unit_price == 12.5
    assert raw.subtotal == 1087.5
    assert raw.tax == 152.25
    assert raw.grand_total == 1239.75


def test_arabic_indic_heuristic_normalizes_digits():
    raw = parse_invoice_text(ARABIC_INDIC_INVOICE)
    assert raw.invoice_number == "ف-2026-021"
    assert raw.vendor_name == "مؤسسة النيل للطباعة"
    assert raw.vendor_tax_number == "615-440-218"
    assert raw.buyer_name == "عيادة الشفاء"
    assert raw.currency == "جنيه مصري"
    assert raw.line_items[0].description == "دفاتر فواتير"
    assert raw.line_items[0].quantity == 3
    assert raw.line_items[1].line_total == 102
    assert raw.grand_total == 458.28


def test_product_named_tax_is_not_the_tax_total():
    text = ENGLISH_INVOICE.replace(
        "Examination gloves    20    45.00    900.00",
        "Tax folder    2    10.00    20.00",
    )
    # The real tax line is still present, and the product must stay a line item.
    raw = parse_invoice_text(text)
    assert raw.tax == 152.25
    assert raw.line_items[0].description == "Tax folder"
    assert raw.line_items[0].line_total == 20
