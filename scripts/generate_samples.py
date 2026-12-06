"""Draw the synthetic invoices committed under data/samples.

Regenerate them with:

    python scripts/generate_samples.py

Arabic lines are drawn with Pillow's RTL layout (libraqm), which Tesseract can read.
Arabic-Indic digits are covered by the parser tests. This Tesseract build returns
Western digits for Arabic pages, so the photo samples use Western digits too.
"""

import json
import re
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "samples"
WIDTH = 1400
HEIGHT = 1960
MARGIN = 90

FONT_EN = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONT_EN_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT_AR = "/usr/share/fonts/truetype/noto/NotoNaskhArabic-Regular.ttf"
FONT_AR_BOLD = "/usr/share/fonts/truetype/noto/NotoNaskhArabic-Bold.ttf"


def english_lines(invoice: dict) -> list[str]:
    lines = [
        "INVOICE",
        f"Invoice number: {invoice['invoice_number']}",
        f"Date: {invoice['printed_date']}",
        f"Vendor: {invoice['vendor_name']}",
        f"VAT number: {invoice['vendor_tax_number']}",
        f"Buyer: {invoice['buyer_name']}",
        f"Currency: {invoice['currency']}",
        "Items",
    ]
    for item in invoice["line_items"]:
        lines.append(
            f"{item['description']}    {item['quantity']:g}    "
            f"{item['unit_price']:.2f}    {item['line_total']:.2f}"
        )
    lines.append(f"Subtotal: {invoice['subtotal']:.2f}")
    lines.append(f"Tax: {invoice['tax']:.2f}")
    lines.append(f"Grand total: {invoice['grand_total']:.2f}")
    return lines


def arabic_lines(invoice: dict) -> list[str]:
    lines = [
        "فاتورة",
        f"رقم الفاتورة: {invoice['invoice_number']}",
        f"التاريخ: {invoice['printed_date']}",
        f"المورد: {invoice['vendor_name']}",
        f"الرقم الضريبي: {invoice['vendor_tax_number']}",
        f"العميل: {invoice['buyer_name']}",
        f"العملة: {invoice['currency_printed']}",
        "الأصناف",
    ]
    for item in invoice["line_items"]:
        lines.append(
            f"{item['description']}    {item['quantity']:g}    "
            f"{item['unit_price']:.2f}    {item['line_total']:.2f}"
        )
    lines.append(f"المجموع الفرعي: {invoice['subtotal']:.2f}")
    lines.append(f"الضريبة: {invoice['tax']:.2f}")
    lines.append(f"الإجمالي: {invoice['grand_total']:.2f}")
    return lines


def draw_png(lines: list[str], path: Path, *, rtl: bool, blur: float) -> None:
    image = Image.new("RGB", (WIDTH, HEIGHT), "white")
    draw = ImageDraw.Draw(image)
    title_font = _font(bold=True, arabic=_has_arabic(lines[0]) or rtl, size=56)
    body_size = 40
    y = 80
    for index, line in enumerate(lines):
        font = title_font if index == 0 else _font(bold=False, arabic=rtl, size=body_size)
        if rtl:
            draw.text(
                (WIDTH - MARGIN, y),
                line,
                font=font,
                fill="#1A1A1A",
                anchor="rt",
                direction="rtl",
                language="ar",
            )
        else:
            draw.text((MARGIN, y), line, font=font, fill="#1A1A1A")
        y += 90 if index == 0 else 74
    footer_font = _font(bold=False, arabic=False, size=22)
    draw.text(
        (MARGIN, HEIGHT - 70),
        "Synthetic sample. Not a real invoice.",
        font=footer_font,
        fill="#6B7280",
    )
    if blur:
        image = image.filter(ImageFilter.GaussianBlur(radius=blur))
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix.lower() in {".jpg", ".jpeg"}:
        image.save(path, format="JPEG", quality=58)
    else:
        image.save(path, format="PNG")


def draw_pdf(lines: list[str], path: Path) -> None:
    document = pymupdf.open()
    page = document.new_page()
    y = 72
    for line in lines:
        page.insert_text((72, y), line, fontsize=14, fontname="helv")
        y += 22
    path.parent.mkdir(parents=True, exist_ok=True)
    document.save(path)
    document.close()


def write_truth(path: Path, invoice: dict) -> None:
    body = {
        "invoice_number": invoice["invoice_number"],
        "invoice_date": invoice["invoice_date"],
        "vendor_name": invoice["vendor_name"],
        "vendor_tax_number": invoice["vendor_tax_number"],
        "buyer_name": invoice["buyer_name"],
        "currency": invoice["currency"],
        "line_items": invoice["line_items"],
        "subtotal": invoice["subtotal"],
        "tax": invoice["tax"],
        "grand_total": invoice["grand_total"],
        "needs_review": invoice["needs_review"],
    }
    path.write_text(json.dumps(body, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _has_arabic(text: str) -> bool:
    return re.search(r"[\u0600-\u06FF]", text) is not None


def _font(*, bold: bool, arabic: bool, size: int) -> ImageFont.FreeTypeFont:
    if arabic:
        path = FONT_AR_BOLD if bold else FONT_AR
    else:
        path = FONT_EN_BOLD if bold else FONT_EN
    return ImageFont.truetype(path, size=size)


def build() -> None:
    if OUT.exists():
        for old in OUT.iterdir():
            if old.suffix.lower() in {".png", ".jpg", ".jpeg", ".pdf", ".json"}:
                old.unlink()
    for invoice, filename, kind, rtl, blur in CASES:
        lines = arabic_lines(invoice) if rtl else english_lines(invoice)
        path = OUT / filename
        if kind == "pdf":
            draw_pdf(lines, path)
        else:
            draw_png(lines, path, rtl=rtl, blur=blur)
        write_truth(path.with_suffix(".json"), invoice)
        print(path.relative_to(ROOT))


CLINIC = {
    "invoice_number": "INV-1058",
    "printed_date": "28/11/2025",
    "invoice_date": "2025-11-28",
    "vendor_name": "Nile Medical Supplies",
    "vendor_tax_number": "312-558-901",
    "buyer_name": "Hana Farouk Clinic",
    "currency": "EGP",
    "line_items": [
        {
            "description": "Examination gloves",
            "quantity": 20,
            "unit_price": 45.0,
            "line_total": 900.0,
        },
        {"description": "Sterile gauze", "quantity": 15, "unit_price": 12.5, "line_total": 187.5},
    ],
    "subtotal": 1087.5,
    "tax": 152.25,
    "grand_total": 1239.75,
    "needs_review": False,
}

HORIZON = {
    "invoice_number": "2026014",
    "printed_date": "15 مارس 2026",
    "invoice_date": "2026-03-15",
    "vendor_name": "شركة الأفق للتجارة",
    "vendor_tax_number": "204893321",
    "buyer_name": "مكتب النور للاستشارات",
    "currency": "EGP",
    "currency_printed": "جنيه مصري",
    "line_items": [
        {"description": "تصميم شعار", "quantity": 1, "unit_price": 2500.0, "line_total": 2500.0},
        {"description": "طباعة كروت", "quantity": 2, "unit_price": 350.0, "line_total": 700.0},
    ],
    "subtotal": 3200.0,
    "tax": 448.0,
    "grand_total": 3648.0,
    "needs_review": False,
}

PHONE = {
    "invoice_number": "INV-2044",
    "printed_date": "19/01/2026",
    "invoice_date": "2026-01-19",
    "vendor_name": "Delta Print House",
    "vendor_tax_number": "883-120-447",
    "buyer_name": "Mariam Nabil Studio",
    "currency": "EGP",
    "line_items": [
        {"description": "Business cards", "quantity": 5, "unit_price": 80.0, "line_total": 400.0},
        {"description": "Flyers", "quantity": 10, "unit_price": 15.75, "line_total": 157.5},
    ],
    "subtotal": 557.5,
    "tax": 78.05,
    "grand_total": 635.55,
    "needs_review": False,
}

MISMATCH = {
    "invoice_number": "INV-3301",
    "printed_date": "19/08/2025",
    "invoice_date": "2025-08-19",
    "vendor_name": "Misr Office Goods",
    "vendor_tax_number": "556-120-448",
    "buyer_name": "Youssef Adel",
    "currency": "EGP",
    "line_items": [
        {"description": "Notebooks", "quantity": 2, "unit_price": 100.0, "line_total": 250.0},
    ],
    "subtotal": 250.0,
    "tax": 35.0,
    "grand_total": 285.0,
    "needs_review": True,
}

DIGITAL = {
    "invoice_number": "INV-4410",
    "printed_date": "2026-04-09",
    "invoice_date": "2026-04-09",
    "vendor_name": "Red Sea Consulting",
    "vendor_tax_number": "778-221-903",
    "buyer_name": "Luxor Hotels",
    "currency": "USD",
    "line_items": [
        {"description": "Workshop day", "quantity": 2, "unit_price": 400.0, "line_total": 800.0},
        {"description": "Travel expenses", "quantity": 1, "unit_price": 120.0, "line_total": 120.0},
    ],
    "subtotal": 920.0,
    "tax": 0.0,
    "grand_total": 920.0,
    "needs_review": False,
}

# filename, kind, rtl, blur
CASES = [
    (CLINIC, "en_clinic.png", "png", False, 0),
    (HORIZON, "ar_horizon.png", "png", True, 0),
    (PHONE, "en_phone.jpg", "jpg", False, 1.1),
    (MISMATCH, "en_mismatch.png", "png", False, 0),
    (DIGITAL, "en_digital.pdf", "pdf", False, 0),
]


if __name__ == "__main__":
    build()
