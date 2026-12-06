"""Shared invoice text and tiny files."""

import io

import pymupdf
import pytest
from fastapi.testclient import TestClient
from invoice_extractor.api import app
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
