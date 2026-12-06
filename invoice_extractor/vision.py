"""Send the page image to a Groq vision model.

This is the only extraction path. Groq's vision docs (checked 2026-12-06,
https://console.groq.com/docs/vision): qwen/qwen3.8-27b accepts images, JSON
mode, at most 3 images, and a request that contains an image must be at most
20MB.
"""

import base64
import io
import os
from dataclasses import replace

from PIL import Image

from invoice_extractor.errors import AppError
from invoice_extractor.files import page_images
from invoice_extractor.llm import (
    _SYSTEM_PROMPT,
    AttemptClock,
    ProviderSettings,
    complete_chat,
    extract_json_object,
    raw_from_payload,
)
from invoice_extractor.postprocess import tidy
from invoice_extractor.schema import RawInvoice

# qwen/qwen3.8-27b is the vision model on Groq's vision page.
DEFAULT_VISION_MODEL = "qwen/qwen3.8-27b"
MAX_IMAGES = 3
# Documented request cap. Base64 adds about a third, so the JPEGs themselves
# stay under three quarters of this, minus a little room for the prompt.
MAX_REQUEST_BYTES = 20 * 1024 * 1024
_PROMPT_RESERVE = 64 * 1024
_LONG_EDGE = 2048

_USER = (
    "The attached image is one invoice or receipt. It may be Arabic, English, "
    "or both, and it may be a phone photo. Read only what is printed.\n"
    "invoice_number is the Check#, Invoice#, Order#, Serial#, Receipt#, "
    "رقم الفاتورة, or رقم الطلب. Never the commercial register (سجل تجاري, "
    "Commercial Register) and never the tax card. Do not add a leading #.\n"
    "invoice_date: copy the printed date. Do not rewrite it as ISO. Egyptian "
    "receipts are day-first, so 05/11/2021 is 5 November 2021. If the year is "
    "printed first (2022/11/16), keep that order.\n"
    "grand_total is the printed invoice total (Total, Total Due, الإجمالي, or "
    "الصافي when that is the sale total). It is not the balance left after a "
    "gift card or customer credit, not cash tendered, and not the change.\n"
    "vendor_name is the short brand on the first line, not the legal name, "
    "branch, or city. Example: Cold Stone, not Cold Stone - CFC Carrefour.\n"
    "vendor_tax_number is the 9-digit tax card (بطاقة ضريبية) only. Do not glue "
    "extra digits onto it, and do not use a phone number.\n"
    "currency is null unless a currency word or symbol is printed (EGP, LE, "
    "ج.م, جنيه, USD, $, SAR, ريال). Do not guess EGP because the receipt is "
    "Egyptian.\n"
    "Use null when a value is not printed. Do not calculate a missing total."
)


def vision_model() -> str:
    return os.getenv("VISION_MODEL", "").strip() or DEFAULT_VISION_MODEL


def extract_with_vision(
    data: bytes,
    settings: ProviderSettings,
    *,
    clock: AttemptClock | None = None,
) -> RawInvoice:
    """Read invoice fields from the page image. Returns a RawInvoice."""
    # Reject a bad file before the key check, so a missing key does not hide it.
    pages = page_images(data)[:MAX_IMAGES]
    if not pages:
        raise AppError("no_text", "This file has no pages to read.", 422)
    if settings.name != "groq":
        raise AppError(
            "vision_requires_groq",
            "Vision extraction requires LLM_PROVIDER=groq.",
            503,
        )
    if not settings.api_key:
        raise AppError(
            "llm_not_configured",
            "Set LLM_API_KEY or GROQ_API_KEY to use Groq vision.",
            503,
        )
    limit = _jpeg_budget(len(pages))
    urls = [_data_url(fit_jpeg(page, limit)) for page in pages]
    tuned = replace(settings, model=vision_model())
    content = complete_chat(
        tuned,
        _SYSTEM_PROMPT,
        _USER,
        clock=clock,
        images=urls,
    )
    try:
        return tidy(raw_from_payload(extract_json_object(content)))
    except AppError:
        raise
    except Exception as exc:
        raise AppError(
            "llm_invalid_json",
            "The model JSON did not match the invoice schema.",
            502,
        ) from exc


def fit_jpeg(image: Image.Image, limit: int) -> bytes:
    """JPEG small enough that the Groq request stays under 20MB."""
    working = image.convert("RGB")
    long_edge = max(working.size)
    if long_edge > _LONG_EDGE:
        scale = _LONG_EDGE / long_edge
        working = working.resize(
            (max(1, int(working.width * scale)), max(1, int(working.height * scale))),
            Image.Resampling.LANCZOS,
        )
    quality = 85
    encoded = _encode(working, quality)
    while len(encoded) > limit and max(working.size) > 48:
        if quality > 35:
            quality -= 15
        else:
            working = working.resize(
                (max(1, int(working.width * 0.7)), max(1, int(working.height * 0.7))),
                Image.Resampling.LANCZOS,
            )
            quality = 55
        encoded = _encode(working, quality)
    return encoded


def _jpeg_budget(count: int) -> int:
    room = max(1, MAX_REQUEST_BYTES - _PROMPT_RESERVE)
    # Base64 expansion is 4/3, so raw JPEG bytes are 3/4 of the request room.
    return max(50_000, (room * 3 // 4) // max(1, count))


def _encode(image: Image.Image, quality: int) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=quality, optimize=True)
    return buffer.getvalue()


def _data_url(jpeg: bytes) -> str:
    encoded = base64.b64encode(jpeg).decode("ascii")
    return f"data:image/jpeg;base64,{encoded}"
