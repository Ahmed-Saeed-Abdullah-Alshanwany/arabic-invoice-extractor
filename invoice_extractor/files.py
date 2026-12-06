"""Accept a JPG, PNG, or PDF and refuse everything else without raising a raw error."""

import io
import re
from dataclasses import dataclass

from PIL import Image, ImageOps, UnidentifiedImageError

from invoice_extractor.errors import AppError

MAX_BYTES = 15 * 1024 * 1024
MAX_PAGES = 10
_MIN_EMBEDDED_CHARS = 40

try:
    import pymupdf
except ImportError:  # pragma: no cover - pymupdf is a required dependency
    pymupdf = None


@dataclass
class LoadedDocument:
    kind: str
    images: list[Image.Image]
    embedded_text: str | None


def detect_kind(data: bytes) -> str:
    """Return jpeg, png, or pdf from the file header. Ignore the filename."""
    if not data or not data.strip(b"\x00 \t\r\n"):
        raise AppError("empty_file", "The uploaded file is empty.", 422)
    if len(data) > MAX_BYTES:
        raise AppError(
            "file_too_large",
            "Files must be 15 MB or smaller.",
            413,
        )
    header = data[:16].lstrip()
    if header.startswith(b"%PDF"):
        return "pdf"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    raise AppError(
        "unsupported_file",
        "Upload a JPG, PNG, or PDF invoice.",
        415,
    )


def page_images(data: bytes) -> list[Image.Image]:
    """Raster pages. PDFs are rendered even when they also have a text layer."""
    kind = detect_kind(data)
    if kind != "pdf":
        return [_load_image(data)]
    document = _open_pdf(data)
    return [_render_page(page, zoom=2.0) for page in document]


def load_document(data: bytes) -> LoadedDocument:
    """Open the file. A digital PDF keeps its text layer for callers that want it."""
    kind = detect_kind(data)
    if kind == "pdf":
        return _load_pdf(data)
    return LoadedDocument(kind=kind, images=[_load_image(data)], embedded_text=None)


def preview_png(data: bytes) -> bytes:
    """First page as PNG for the review UI."""
    kind = detect_kind(data)
    if kind == "pdf":
        document = _open_pdf(data)
        image = _render_page(document[0], zoom=1.4)
    else:
        image = _load_image(data)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _load_image(data: bytes) -> Image.Image:
    try:
        with Image.open(io.BytesIO(data)) as image:
            image.load()
            turned = ImageOps.exif_transpose(image)
            if turned is None:
                turned = image
            return turned.convert("RGB")
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise AppError(
            "corrupt_file",
            "This image could not be opened. It may be truncated or corrupt.",
            422,
        ) from exc


def _load_pdf(data: bytes) -> LoadedDocument:
    document = _open_pdf(data)
    text = "\n".join(page.get_text("text") or "" for page in document).strip()
    embedded = text if _usable(text) else None
    images: list[Image.Image] = []
    if embedded is None:
        images = [_render_page(page, zoom=2.0) for page in document]
    return LoadedDocument(kind="pdf", images=images, embedded_text=embedded)


def _open_pdf(data: bytes):
    if pymupdf is None:
        raise AppError("corrupt_file", "PDF support is not installed.", 500)
    try:
        document = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise AppError(
            "corrupt_file",
            "This PDF could not be opened. It may be corrupt or password-protected.",
            422,
        ) from exc
    # needs_pass is true only when a password is required to read the pages.
    # Some PDFs set an owner password and still open; those are accepted.
    if getattr(document, "needs_pass", False):
        raise AppError(
            "encrypted_pdf",
            "This PDF is password-protected. Export it without a password and upload again.",
            422,
        )
    if document.page_count <= 0:
        raise AppError("corrupt_file", "This PDF has no pages.", 422)
    if document.page_count > MAX_PAGES:
        raise AppError(
            "too_many_pages",
            f"This PDF has {document.page_count} pages. The limit is {MAX_PAGES}.",
            422,
        )
    return document


def _render_page(page, *, zoom: float) -> Image.Image:
    if pymupdf is None:
        raise AppError("corrupt_file", "PDF support is not installed.", 500)
    pixmap = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
    return Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)


def _usable(text: str) -> bool:
    return len(re.findall(r"[A-Za-z0-9\u0600-\u06FF]", text)) >= _MIN_EMBEDDED_CHARS
