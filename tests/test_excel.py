"""Excel export keeps one row per invoice and one row per line."""

from io import BytesIO

from invoice_extractor.excel import invoices_to_xlsx
from invoice_extractor.pipeline import extract_text
from openpyxl import load_workbook
from tests.conftest import ENGLISH_INVOICE, MISMATCH_INVOICE


def test_workbook_has_summary_and_line_sheets():
    english = extract_text(ENGLISH_INVOICE, source="ocr")
    mismatch = extract_text(MISMATCH_INVOICE, source="ocr")
    workbook = load_workbook(BytesIO(invoices_to_xlsx([english, mismatch])))
    assert workbook.sheetnames == ["Invoices", "Line items"]
    invoices = workbook["Invoices"]
    assert invoices["A1"].value == "invoice_number"
    assert invoices["A2"].value == "INV-1058"
    assert invoices["I2"].value == 1239.75
    assert invoices["A3"].value == "INV-3301"
    assert invoices["J3"].value is True

    lines = workbook["Line items"]
    assert lines["A2"].value == "INV-1058"
    assert lines["C2"].value == "Examination gloves"
    assert lines["F2"].value == 900
    assert lines["A4"].value == "INV-3301"
    assert lines["G4"].value is True
