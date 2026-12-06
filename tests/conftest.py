"""Shared invoice text and tiny files."""

import io

import pymupdf
import pytest
from fastapi.testclient import TestClient
from invoice_extractor.api import app
from invoice_extractor.pipeline import build_invoice
from invoice_extractor.schema import RawInvoice
from PIL import Image

ENGLISH_INVOICE = """
INVOICE
Invoice number: INV-1058
Date: 28/11/2025
Vendor: Nile Medical Supplies
VAT number: 312-558-901
Buyer: Hana Farouk Clinic
Currency: EGP
Items
Examination gloves    20    45.00    900.00
Sterile gauze    15    12.50    187.50
Subtotal: 1087.50
Tax: 152.25
Grand total: 1239.75
""".strip()

ARABIC_INDIC_INVOICE = """
فاتورة
رقم الفاتورة: ف-٢٠٢٦-٠٢١
التاريخ: ٢١/٠٩/٢٠٢٦
المورد: مؤسسة النيل للطباعة
الرقم الضريبي: ٦١٥-٤٤٠-٢١٨
العميل: عيادة الشفاء
العملة: جنيه مصري
الأصناف
دفاتر فواتير    ٣    ١٠٠.٠٠    ٣٠٠.٠٠
أظرف مكتبية    ٤    ٢٥.٥٠    ١٠٢.٠٠
المجموع الفرعي: ٤٠٢.٠٠
الضريبة: ٥٦.٢٨
الإجمالي: ٤٥٨.٢٨
""".strip()

MISMATCH_INVOICE = """
INVOICE
Invoice number: INV-3301
Date: 19/08/2025
Vendor: Misr Office Goods
VAT number: 556-120-448
Buyer: Youssef Adel
Currency: EGP
Items
Paper ream    2    100.00    250.00
Subtotal: 250.00
Tax: 35.00
Grand total: 285.00
""".strip()


def sample_invoice(**overrides):
    """A consistent English invoice built without calling a model."""
    data = {
        "invoice_number": "INV-1058",
        "invoice_date": "28/11/2025",
        "vendor_name": "Nile Medical Supplies",
        "vendor_tax_number": "312-558-901",
        "buyer_name": "Hana Farouk Clinic",
        "currency": "EGP",
        "line_items": [
            {
                "description": "Examination gloves",
                "quantity": 20,
                "unit_price": 45,
                "line_total": 900,
            },
            {
                "description": "Sterile gauze",
                "quantity": 15,
                "unit_price": 12.5,
                "line_total": 187.5,
            },
        ],
        "subtotal": 1087.5,
        "tax": 152.25,
        "grand_total": 1239.75,
    }
    data.update(overrides)
    return build_invoice(RawInvoice(**data), provider="groq", source="vision", source_text="")


def mismatch_invoice():
    """Printed line total disagrees with quantity times unit price."""
    return build_invoice(
        RawInvoice(
            invoice_number="INV-3301",
            invoice_date="19/08/2025",
            vendor_name="Misr Office Goods",
            vendor_tax_number="556-120-448",
            buyer_name="Youssef Adel",
            currency="EGP",
            line_items=[
                {"description": "Paper ream", "quantity": 2, "unit_price": 100, "line_total": 250}
            ],
            subtotal=250,
            tax=35,
            grand_total=285,
        ),
        provider="groq",
        source="vision",
        source_text="",
    )


def text_to_pdf(text: str) -> bytes:
    document = pymupdf.open()
    page = document.new_page()
    y = 72
    for line in text.splitlines():
        page.insert_text((72, y), line, fontsize=12, fontname="helv")
        y += 16
    data = document.tobytes()
    document.close()
    return data


def tiny_png() -> bytes:
    image = Image.new("RGB", (24, 24), "white")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


@pytest.fixture
def client() -> TestClient:
    return TestClient(app, raise_server_exceptions=False)
