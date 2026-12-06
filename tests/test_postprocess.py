"""Normalizers for vision output. They do not call Groq."""

from invoice_extractor.postprocess import (
    tidy,
    tidy_currency,
    tidy_invoice_number,
    tidy_tax_number,
    tidy_vendor_name,
)
from invoice_extractor.schema import RawInvoice


def test_invoice_number_drops_a_hash_and_a_copied_label():
    assert tidy_invoice_number("#108504") == "108504"
    assert tidy_invoice_number("  # 108504") == "108504"
    assert tidy_invoice_number("Invoice# 54358") == "54358"
    assert tidy_invoice_number("Check# 109391") == "109391"
    assert tidy_invoice_number("رقم الفاتورة 3929") == "3929"
    # The prefix is part of the id, not a field label.
    assert tidy_invoice_number("INV-1058") == "INV-1058"
    assert tidy_invoice_number("2519\\2022") == "2519\\2022"


def test_commercial_register_is_not_kept_as_the_invoice_number():
    assert tidy_invoice_number("Commercial Register 61947") is None
    assert tidy_invoice_number("سجل تجاري ٦١٩٤٧") is None
    assert tidy_invoice_number("بطاقة ضريبية 374-090-744") is None
    # A bare register number has no label to reject. The prompt has to skip it.
    assert tidy_invoice_number("61947") == "61947"


def test_vendor_keeps_the_short_brand():
    assert tidy_vendor_name("Cold Stone - CFC Carrefour") == "Cold Stone"
    assert tidy_vendor_name("فاتورة بيع أولاد حسان ماركت") == "أولاد حسان ماركت"
    assert tidy_vendor_name("Lobster\nفرع الرحاب") == "Lobster"
    assert tidy_vendor_name("PIXI") == "PIXI"
    assert tidy_vendor_name("النادي الأهلي - فرع الجزيرة") == "النادي الأهلي"


def test_tax_id_strips_punctuation_and_glued_digits():
    assert tidy_tax_number("200-218-727") == "200218727"
    assert tidy_tax_number("٣٧٤-٠٩٠-٧٤٤") == "374090744"
    assert tidy_tax_number("2002187279") == "200218727"
    assert tidy_tax_number("20021872799") == "200218727"
    # Longer than a glued extra, so it is not silently cut to 9.
    assert tidy_tax_number("2002187279912") == "2002187279912"
    assert tidy_tax_number("374090744") == "374090744"
    assert tidy_tax_number(None) is None
    assert tidy_tax_number("not a number") is None


def test_currency_stays_null_when_it_was_not_printed():
    assert tidy_currency(None) is None
    assert tidy_currency("") is None
    assert tidy_currency("n/a") is None
    assert tidy_currency("not printed") is None
    assert tidy_currency("EGP") == "EGP"
    assert tidy_currency("ج.م") == "ج.م"
    assert tidy_currency("$") == "$"


def test_tidy_leaves_an_iso_date_alone():
    raw = RawInvoice(
        invoice_number="#108504",
        invoice_date="2021-05-11",
        vendor_name="Cold Stone - CFC Carrefour",
        vendor_tax_number="200-218-7279",
        currency="not printed",
        grand_total=785,
    )
    cleaned = tidy(raw)
    assert cleaned.invoice_number == "108504"
    assert cleaned.invoice_date == "2021-05-11"
    assert cleaned.vendor_name == "Cold Stone"
    assert cleaned.vendor_tax_number == "200218727"
    assert cleaned.currency is None
    assert cleaned.grand_total == 785
