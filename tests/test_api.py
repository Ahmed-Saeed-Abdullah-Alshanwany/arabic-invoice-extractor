"""HTTP errors stay JSON. A bad file never becomes an unhandled exception."""

import json

import pymupdf
from invoice_extractor.files import MAX_PAGES
from invoice_extractor.schema import InvoiceExtraction
from tests.conftest import ENGLISH_INVOICE, text_to_pdf, tiny_png
from tests.test_llm import _HTTPResponse

_VISION_BODY = json.dumps(
    {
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
)


def _mock_vision(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setattr(
        "httpx.post",
        lambda url, json=None, headers=None, timeout=None: _HTTPResponse(200, _VISION_BODY),
    )


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_unsupported_text_file(client):
    response = client.post(
        "/v1/extract",
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )
    assert response.status_code == 415
    assert response.json()["error"]["code"] == "unsupported_file"


def test_empty_file(client):
    response = client.post("/v1/extract", files={"file": ("blank.png", b"", "image/png")})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "empty_file"


def test_corrupt_png_and_jpeg_and_pdf(client):
    corrupt_png = client.post(
        "/v1/extract",
        files={"file": ("bad.png", b"\x89PNG\r\n\x1a\nnot-a-png", "image/png")},
    )
    assert corrupt_png.status_code == 422
    assert corrupt_png.json()["error"]["code"] == "corrupt_file"

    corrupt_jpeg = client.post(
        "/v1/extract",
        files={"file": ("bad.jpg", b"\xff\xd8\xffnot-a-jpeg", "image/jpeg")},
    )
    assert corrupt_jpeg.status_code == 422
    assert corrupt_jpeg.json()["error"]["code"] == "corrupt_file"

    corrupt_pdf = client.post(
        "/v1/extract",
        files={"file": ("bad.pdf", b"%PDF-1.4\nthis is not a pdf", "application/pdf")},
    )
    assert corrupt_pdf.status_code == 422
    assert corrupt_pdf.json()["error"]["code"] == "corrupt_file"
    assert "traceback" not in corrupt_pdf.text.lower()


def test_file_too_large(client, monkeypatch):
    monkeypatch.setattr("invoice_extractor.files.MAX_BYTES", 30)
    response = client.post(
        "/v1/extract",
        files={"file": ("big.png", b"\x89PNG\r\n\x1a\n" + b"x" * 40, "image/png")},
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "file_too_large"


def test_too_many_pages(client, monkeypatch):
    monkeypatch.setattr("invoice_extractor.files.MAX_PAGES", 1)
    document = pymupdf.open()
    document.new_page()
    document.new_page()
    data = document.tobytes()
    document.close()
    response = client.post("/v1/extract", files={"file": ("long.pdf", data, "application/pdf")})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "too_many_pages"
    assert MAX_PAGES == 10


def test_pdf_extract_and_export(client, monkeypatch):
    _mock_vision(monkeypatch)
    response = client.post(
        "/v1/extract",
        files={"file": ("invoice.pdf", text_to_pdf(ENGLISH_INVOICE), "application/pdf")},
    )
    assert response.status_code == 200
    invoice = InvoiceExtraction.model_validate(response.json())
    assert invoice.invoice_number.value == "INV-1058"
    assert invoice.grand_total.value == 1239.75

    exported = client.post("/v1/export", json={"invoices": [response.json()]})
    assert exported.status_code == 200
    assert exported.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert exported.content[:2] == b"PK"


def test_empty_export(client):
    response = client.post("/v1/export", json={"invoices": []})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "empty_export"


def test_invalid_export_body(client):
    response = client.post("/v1/export", json={"invoices": [{"invoice_number": "nope"}]})
    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "invalid_request"
    assert "traceback" not in response.text.lower()


def test_batch_keeps_going_after_a_bad_file(client, monkeypatch):
    _mock_vision(monkeypatch)
    response = client.post(
        "/v1/extract/batch",
        files=[
            ("files", ("invoice.pdf", text_to_pdf(ENGLISH_INVOICE), "application/pdf")),
            ("files", ("notes.txt", b"nope", "text/plain")),
        ],
    )
    assert response.status_code == 200
    results = response.json()["results"]
    assert results[0]["invoice"]["invoice_number"]["value"] == "INV-1058"
    assert results[1]["error"]["code"] == "unsupported_file"


def test_unexpected_exception_is_a_json_500(client, monkeypatch):
    def explode(*_args, **_kwargs):
        raise RuntimeError("disk fell over")

    monkeypatch.setattr("invoice_extractor.api.extract_bytes", explode)
    response = client.post("/v1/extract", files={"file": ("blank.png", tiny_png(), "image/png")})
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    assert "disk fell over" not in response.text
    assert "Traceback" not in response.text


def test_blank_image_does_not_crash(client):
    response = client.post("/v1/extract", files={"file": ("blank.png", tiny_png(), "image/png")})
    assert response.status_code in {200, 422, 503}
    body = response.json()
    if response.status_code == 200:
        InvoiceExtraction.model_validate(body)
    else:
        assert "code" in body["error"]
    assert "Traceback" not in response.text


def test_no_text_pdf(client):
    document = pymupdf.open()
    document.new_page()
    data = document.tobytes()
    document.close()
    response = client.post("/v1/extract", files={"file": ("empty.pdf", data, "application/pdf")})
    # A blank page is sent to vision. Without a key that is a configuration error.
    assert response.status_code in {200, 422, 503}
    json.loads(response.text)
    assert "Traceback" not in response.text
