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


def test_formula_like_text_is_stored_as_a_string_not_a_formula():
    invoice = extract_text(ENGLISH_INVOICE, source="ocr")
    invoice.vendor_name.value = '=HYPERLINK("http://evil")'
    invoice.buyer_name.value = "+cmd|' /C calc'!A0"
    invoice.vendor_tax_number.value = "@SUM(A1:A2)"
    invoice.invoice_number.value = "\t=1+1"
    invoice.warnings = ["\r=1+1"]
    invoice.line_items[0].description.value = "-2+3"
    invoice.line_items[1].description.value = " =1+1"
    workbook = load_workbook(BytesIO(invoices_to_xlsx([invoice])))
    sheet = workbook["Invoices"]
    lines = workbook["Line items"]

    assert sheet["A2"].value == "\t=1+1"
    assert sheet["A2"].data_type == "s"
    assert sheet["C2"].value == '=HYPERLINK("http://evil")'
    assert sheet["C2"].data_type == "s"
    assert sheet["D2"].value == "@SUM(A1:A2)"
    assert sheet["D2"].data_type == "s"
    assert sheet["E2"].data_type == "s"
    # openpyxl rewrites a carriage return as a newline. It must stay text.
    assert sheet["K2"].value in {"\r=1+1", "\n=1+1"}
    assert sheet["K2"].data_type == "s"
    assert sheet["I2"].value == 1239.75
    assert sheet["I2"].data_type == "n"
    assert lines["C2"].value == "-2+3"
    assert lines["C2"].data_type == "s"
    assert lines["C3"].value == " =1+1"
    assert lines["C3"].data_type == "s"

    # A normal name is unchanged, and no cell in the sheet is a formula.
    plain = extract_text(ENGLISH_INVOICE, source="ocr")
    plain_book = load_workbook(BytesIO(invoices_to_xlsx([plain])))
    assert plain_book["Invoices"]["C2"].value == "Nile Medical Supplies"
    assert all(cell.data_type != "f" for row in plain_book["Invoices"] for cell in row)
    assert all(cell.data_type != "f" for row in workbook["Invoices"] for cell in row)
    assert all(cell.data_type != "f" for row in workbook["Line items"] for cell in row)
