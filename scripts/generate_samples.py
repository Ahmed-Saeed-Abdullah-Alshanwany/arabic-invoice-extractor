"""Draw the synthetic invoices committed under data/samples.

Regenerate them with:

    python scripts/generate_samples.py

Needs Pillow with libraqm (Arabic layout) and the Noto Arabic fonts.
ar_kufi, ar_table, ar_phone, and ar_zatca are drawn with Arabic-Indic digits.
They are synthetic. SYNTHETIC.txt in the output folder says so.
"""

import base64
import json
import random
import re
from pathlib import Path

import pymupdf
import qrcode
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "samples"
WIDTH = 1400
HEIGHT = 1960
MARGIN = 90
_INDIC = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")

FAMILIES = {
    "en": (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ),
    "naskh": (
        "/usr/share/fonts/truetype/noto/NotoNaskhArabic-Regular.ttf",
        "/usr/share/fonts/truetype/noto/NotoNaskhArabic-Bold.ttf",
    ),
    "kufi": (
        "/usr/share/fonts/truetype/noto/NotoKufiArabic-Regular.ttf",
        "/usr/share/fonts/truetype/noto/NotoKufiArabic-Bold.ttf",
    ),
    "sans": (
        "/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansArabic-Bold.ttf",
    ),
}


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
    family = "naskh" if rtl else "en"
    title_font = _font(family, bold=True, size=56)
    body_size = 40
    y = 80
    for index, line in enumerate(lines):
        font = title_font if index == 0 else _font(family, bold=False, size=body_size)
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
    footer_font = _font("en", bold=False, size=22)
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


def _font(family: str, *, bold: bool, size: int) -> ImageFont.FreeTypeFont:
    regular, heavy = FAMILIES[family]
    return ImageFont.truetype(heavy if bold else regular, size=size)


def indic(text: str) -> str:
    """Arabic-Indic digits. The ASCII dot is not in every Arabic font, so use ٫."""
    return text.translate(_INDIC).replace(".", "\u066b")


def indic_lines(invoice: dict) -> list[str]:
    return [indic(line) for line in arabic_lines(invoice)]


def _rtl(draw: ImageDraw.ImageDraw, xy: tuple[int, int], text: str, font, fill: str) -> None:
    draw.text(xy, text, font=font, fill=fill, anchor="rt", direction="rtl", language="ar")


def _stamp(draw: ImageDraw.ImageDraw, width: int, height: int) -> None:
    font = _font("en", bold=False, size=22)
    draw.text(
        (40, height - 52),
        "Synthetic sample. Not a real invoice.",
        font=font,
        fill="#6B7280",
    )


def _banner(image: Image.Image) -> Image.Image:
    """Keep the synthetic label horizontal even after a rotation."""
    banner_h = 64
    canvas = Image.new("RGB", (image.width, image.height + banner_h), "white")
    canvas.paste(image, (0, 0))
    draw = ImageDraw.Draw(canvas)
    draw.text(
        (40, image.height + 16),
        "Synthetic sample. Not a real invoice.",
        font=_font("en", bold=True, size=28),
        fill="#1F2937",
    )
    return canvas


def _speckle(image: Image.Image, count: int, seed: int) -> Image.Image:
    image = image.copy()
    pixels = image.load()
    rng = random.Random(seed)
    width, height = image.size
    for _ in range(count):
        x = rng.randrange(width)
        y = rng.randrange(height)
        delta = rng.randint(-45, 45)
        red, green, blue = pixels[x, y][:3]
        pixels[x, y] = tuple(max(0, min(255, channel + delta)) for channel in (red, green, blue))
    return image


def _zatca_qr(seller: str, vat: str, when: str, total: str, tax: str) -> Image.Image:
    """Phase-1 ZATCA QR: base64 TLV tags 1–5, not a live e-invoice."""

    def field(tag: int, text: str) -> bytes:
        raw = text.encode("utf-8")
        return bytes([tag, len(raw)]) + raw

    payload = base64.b64encode(
        b"".join(
            [
                field(1, seller),
                field(2, vat),
                field(3, when),
                field(4, total),
                field(5, tax),
            ]
        )
    ).decode("ascii")
    code = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=6, border=2)
    code.add_data(payload)
    code.make(fit=True)
    return code.make_image(fill_color="black", back_color="white").convert("RGB")


def draw_kufi(invoice: dict, path: Path) -> None:
    """Two-column form in Noto Kufi. Values use Arabic-Indic digits."""
    image = Image.new("RGB", (WIDTH, HEIGHT), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, WIDTH, 120), fill="#14532D")
    _rtl(draw, (WIDTH - 80, 28), "فاتورة ضريبية", _font("kufi", bold=True, size=48), "white")
    _rtl(
        draw,
        (WIDTH - 80, 150),
        "نموذج تجريبي بخط الكوفي",
        _font("kufi", bold=False, size=28),
        "#166534",
    )
    rows = [
        ("رقم الفاتورة", indic(invoice["invoice_number"])),
        ("التاريخ", indic(invoice["printed_date"])),
        ("المورد", invoice["vendor_name"]),
        ("الرقم الضريبي", indic(invoice["vendor_tax_number"])),
        ("العميل", invoice["buyer_name"]),
        ("العملة", invoice["currency_printed"]),
    ]
    y = 220
    label_font = _font("kufi", bold=False, size=32)
    value_font = _font("kufi", bold=True, size=32)
    for label, value in rows:
        draw.rectangle((80, y, WIDTH - 80, y + 78), outline="#D1D5DB")
        _rtl(draw, (WIDTH - 100, y + 16), label, label_font, "#374151")
        _rtl(draw, (760, y + 16), value, value_font, "#111827")
        y += 86
    y += 20
    _rtl(draw, (WIDTH - 80, y), "الأصناف", _font("kufi", bold=True, size=36), "#111827")
    y += 64
    for item in invoice["line_items"]:
        quantity = indic(str(int(item["quantity"])))
        unit = indic(f"{item['unit_price']:.2f}")
        total = indic(f"{item['line_total']:.2f}")
        line = f"{item['description']}    {quantity}    {unit}    {total}"
        _rtl(draw, (WIDTH - 80, y), line, _font("kufi", bold=False, size=32), "#111827")
        y += 70
    y += 16
    totals = (("المجموع الفرعي", "subtotal"), ("الضريبة", "tax"), ("الإجمالي", "grand_total"))
    for label, key in totals:
        text = f"{label}: {indic(f'{invoice[key]:.2f}')}"
        _rtl(draw, (WIDTH - 80, y), text, _font("kufi", bold=True, size=34), "#111827")
        y += 64
    _stamp(draw, WIDTH, HEIGHT)
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, format="PNG")


def draw_table(invoice: dict, path: Path) -> None:
    """Ruled item table in Noto Sans Arabic. Amounts are Arabic-Indic."""
    image = Image.new("RGB", (WIDTH, HEIGHT), "#FAFAF9")
    draw = ImageDraw.Draw(image)
    _rtl(draw, (WIDTH - 80, 50), "فاتورة", _font("sans", bold=True, size=56), "#1E3A8A")
    y = 150
    meta = indic_lines(invoice)[1:7]
    for line in meta:
        _rtl(draw, (WIDTH - 80, y), line, _font("sans", bold=False, size=34), "#111827")
        y += 62
    y += 20
    columns = (WIDTH - 80, 900, 680, 420)
    headers = ("البيان", "الكمية", "سعر الوحدة", "الإجمالي")
    draw.rectangle((80, y, WIDTH - 80, y + 64), fill="#1E3A8A")
    for edge, header in zip(columns, headers, strict=True):
        _rtl(draw, (edge - 16, y + 12), header, _font("sans", bold=True, size=28), "white")
    y += 64
    for index, item in enumerate(invoice["line_items"]):
        if index % 2 == 0:
            draw.rectangle((80, y, WIDTH - 80, y + 72), fill="#EFF6FF")
        values = (
            item["description"],
            indic(str(int(item["quantity"]))),
            indic(f"{item['unit_price']:.2f}"),
            indic(f"{item['line_total']:.2f}"),
        )
        for edge, value in zip(columns, values, strict=True):
            _rtl(draw, (edge - 16, y + 16), value, _font("sans", bold=False, size=30), "#111827")
        draw.line((80, y + 72, WIDTH - 80, y + 72), fill="#BFDBFE")
        y += 72
    y += 28
    draw.rectangle((80, y, 620, y + 210), outline="#1E3A8A", width=2)
    inner = y + 16
    total_rows = (("المجموع الفرعي", "subtotal"), ("الضريبة", "tax"), ("الإجمالي", "grand_total"))
    for label, key in total_rows:
        _rtl(
            draw,
            (600, inner),
            f"{label}: {indic(f'{invoice[key]:.2f}')}",
            _font("sans", bold=True, size=30),
            "#111827",
        )
        inner += 60
    _stamp(draw, WIDTH, HEIGHT)
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, format="PNG")


def draw_phone(invoice: dict, path: Path) -> None:
    """Rotated, noisy JPEG. Arabic-Indic digits, Noto Naskh."""
    image = Image.new("RGB", (WIDTH, HEIGHT), "#F3EDE2")
    draw = ImageDraw.Draw(image)
    _rtl(draw, (WIDTH - 70, 60), "فاتورة", _font("naskh", bold=True, size=60), "#111827")
    y = 170
    for line in indic_lines(invoice)[1:]:
        _rtl(draw, (WIDTH - 70, y), line, _font("naskh", bold=False, size=40), "#1F2937")
        y += 72
    _rtl(
        draw,
        (WIDTH - 70, y + 10),
        "صورة هاتف تجريبية",
        _font("naskh", bold=False, size=28),
        "#6B7280",
    )
    turned = image.rotate(6, expand=True, fillcolor="#E7E0D4", resample=Image.Resampling.BICUBIC)
    turned = _speckle(turned, 45000, seed=11)
    turned = turned.filter(ImageFilter.GaussianBlur(radius=0.9))
    turned = _banner(turned)
    path.parent.mkdir(parents=True, exist_ok=True)
    turned.save(path, format="JPEG", quality=48)


def draw_zatca(invoice: dict, path: Path) -> None:
    """Saudi-looking layout with a phase-1 QR. Synthetic, not a ZATCA submission."""
    image = Image.new("RGB", (WIDTH, HEIGHT), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, WIDTH, 16), fill="#0F766E")
    title_font = _font("naskh", bold=True, size=46)
    _rtl(draw, (WIDTH - 70, 40), "فاتورة ضريبية مبسطة", title_font, "#0F766E")
    _rtl(
        draw,
        (WIDTH - 70, 120),
        "تجريبية — ليست فاتورة هيئة الزكاة",
        _font("naskh", bold=False, size=28),
        "#6B7280",
    )
    y = 190
    for line in indic_lines(invoice)[1:7]:
        _rtl(draw, (WIDTH - 70, y), line, _font("naskh", bold=False, size=34), "#111827")
        y += 58
    y += 16
    for line in indic_lines(invoice)[7:]:
        _rtl(draw, (WIDTH - 70, y), line, _font("naskh", bold=False, size=34), "#111827")
        y += 60
    qr = _zatca_qr(
        invoice["vendor_name"],
        invoice["vendor_tax_number"],
        invoice["zatca_time"],
        f"{invoice['grand_total']:.2f}",
        f"{invoice['tax']:.2f}",
    )
    qr = qr.resize((280, 280), Image.Resampling.NEAREST)
    image.paste(qr, (80, 200))
    draw = ImageDraw.Draw(image)
    draw.text((80, 490), "ZATCA-style QR", font=_font("en", bold=False, size=22), fill="#0F766E")
    draw.text((80, 520), "synthetic", font=_font("en", bold=False, size=22), fill="#6B7280")
    _stamp(draw, WIDTH, HEIGHT)
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, format="PNG")


def build() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.iterdir():
        if old.suffix.lower() in {".png", ".jpg", ".jpeg", ".pdf", ".json"}:
            old.unlink()
    (OUT / "SYNTHETIC.txt").write_text(
        "Synthetic invoices drawn by scripts/generate_samples.py.\n"
        "Not real client invoices.\n"
        "A score on this folder is not an OCR+LLM result on real invoices.\n"
        "Ground truth uses Western digits and ISO dates.\n"
        "ar_kufi, ar_table, ar_phone, and ar_zatca are drawn with Arabic-Indic digits.\n",
        encoding="utf-8",
    )
    for invoice, filename, style in CASES:
        path = OUT / filename
        if style == "pdf":
            draw_pdf(english_lines(invoice), path)
        elif style == "stack-en":
            draw_png(english_lines(invoice), path, rtl=False, blur=0)
        elif style == "stack-en-phone":
            draw_png(english_lines(invoice), path, rtl=False, blur=1.1)
        elif style == "stack-ar":
            draw_png(arabic_lines(invoice), path, rtl=True, blur=0)
        elif style == "kufi":
            draw_kufi(invoice, path)
        elif style == "table":
            draw_table(invoice, path)
        elif style == "phone":
            draw_phone(invoice, path)
        elif style == "zatca":
            draw_zatca(invoice, path)
        else:
            raise ValueError(style)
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

KUFI = {
    "invoice_number": "2026022",
    "printed_date": "3 أبريل 2026",
    "invoice_date": "2026-04-03",
    "vendor_name": "شركة السدرة للتصميم",
    "vendor_tax_number": "456789123",
    "buyer_name": "استوديو لمى",
    "currency": "EGP",
    "currency_printed": "جنيه مصري",
    "line_items": [
        {"description": "هوية بصرية", "quantity": 1, "unit_price": 1800.0, "line_total": 1800.0},
        {"description": "بطاقات عمل", "quantity": 3, "unit_price": 150.0, "line_total": 450.0},
    ],
    "subtotal": 2250.0,
    "tax": 315.0,
    "grand_total": 2565.0,
    "needs_review": False,
}

TABLE = {
    "invoice_number": "2026044",
    "printed_date": "9 يناير 2026",
    "invoice_date": "2026-01-09",
    "vendor_name": "مكتبة الياسمين",
    "vendor_tax_number": "778120334",
    "buyer_name": "مدرسة الأمل",
    "currency": "EGP",
    "currency_printed": "جنيه مصري",
    "line_items": [
        {"description": "كتب تمارين", "quantity": 4, "unit_price": 35.0, "line_total": 140.0},
        {"description": "أقلام رصاص", "quantity": 10, "unit_price": 3.5, "line_total": 35.0},
    ],
    "subtotal": 175.0,
    "tax": 24.5,
    "grand_total": 199.5,
    "needs_review": False,
}

BAKERY = {
    "invoice_number": "2026112",
    "printed_date": "28 فبراير 2026",
    "invoice_date": "2026-02-28",
    "vendor_name": "مخبز السنابل",
    "vendor_tax_number": "159753468",
    "buyer_name": "عائلة حسن",
    "currency": "EGP",
    "currency_printed": "جنيه مصري",
    "line_items": [
        {"description": "خبز بلدي", "quantity": 5, "unit_price": 8.0, "line_total": 40.0},
        {"description": "كعك", "quantity": 2, "unit_price": 22.5, "line_total": 45.0},
    ],
    "subtotal": 85.0,
    "tax": 11.9,
    "grand_total": 96.9,
    "needs_review": False,
}

ZATCA = {
    "invoice_number": "20260315",
    "printed_date": "15 مارس 2026",
    "invoice_date": "2026-03-15",
    "vendor_name": "شركة النور للتجارة",
    "vendor_tax_number": "300000000000003",
    "buyer_name": "أسواق الرياض",
    "currency": "SAR",
    "currency_printed": "ريال سعودي",
    "zatca_time": "2026-03-15T14:30:00Z",
    "line_items": [
        {"description": "أرز بسمتي", "quantity": 2, "unit_price": 25.0, "line_total": 50.0},
        {"description": "زيت زيتون", "quantity": 1, "unit_price": 40.0, "line_total": 40.0},
    ],
    "subtotal": 90.0,
    "tax": 13.5,
    "grand_total": 103.5,
    "needs_review": False,
}

# invoice, filename, style
CASES = [
    (CLINIC, "en_clinic.png", "stack-en"),
    (PHONE, "en_phone.jpg", "stack-en-phone"),
    (MISMATCH, "en_mismatch.png", "stack-en"),
    (DIGITAL, "en_digital.pdf", "pdf"),
    (HORIZON, "ar_horizon.png", "stack-ar"),
    (KUFI, "ar_kufi.png", "kufi"),
    (TABLE, "ar_table.png", "table"),
    (BAKERY, "ar_phone.jpg", "phone"),
    (ZATCA, "ar_zatca.png", "zatca"),
]


if __name__ == "__main__":
    build()
