"""Tesseract with Arabic and English together. One engine, mixed invoices."""

from PIL import Image

from invoice_extractor.errors import AppError
from invoice_extractor.preprocess import preprocess

try:
    import pytesseract
except ImportError:  # pragma: no cover - pytesseract is a required dependency
    pytesseract = None


def read_image(image: Image.Image) -> str:
    """OCR one page. Raises AppError when Tesseract or the Arabic data is missing."""
    if pytesseract is None:
        raise AppError(
            "ocr_unavailable",
            "pytesseract is not installed.",
            503,
        )
    prepared = preprocess(image)
    try:
        return pytesseract.image_to_string(
            prepared,
            lang="ara+eng",
            config="--oem 1 --psm 6",
        )
    except pytesseract.TesseractNotFoundError as exc:
        raise AppError(
            "ocr_unavailable",
            "Tesseract is not installed. Install tesseract-ocr, tesseract-ocr-eng, "
            "and tesseract-ocr-ara.",
            503,
        ) from exc
    except pytesseract.TesseractError as exc:
        message = str(exc)
        if "ara" in message.lower() or "failed loading language" in message.lower():
            raise AppError(
                "ocr_unavailable",
                "Arabic Tesseract data is missing. Install the tesseract-ocr-ara package.",
                503,
            ) from exc
        raise AppError("ocr_failed", "OCR could not read this image.", 422) from exc
