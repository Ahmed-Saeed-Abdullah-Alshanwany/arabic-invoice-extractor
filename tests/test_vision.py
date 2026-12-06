"""Vision mode is mocked. It must not call Groq or Tesseract."""

import io

import pytest
from invoice_extractor.errors import AppError
from invoice_extractor.llm import ProviderSettings
from invoice_extractor.pipeline import extract_bytes
from invoice_extractor.vision import fit_jpeg
from PIL import Image
from tests.conftest import tiny_png
from tests.test_llm import _HTTPResponse


def test_fit_jpeg_shrinks_to_the_byte_budget():
    width, height = 900, 900
    pixel = bytes((17, 90, 200))
    image = Image.frombytes("RGB", (width, height), pixel * (width * height))
    # A flat color compresses too well, so draw a grid that stays large as JPEG.
    for y in range(0, height, 3):
        for x in range(width):
            image.putpixel((x, y), ((x * 13) % 256, (y * 7) % 256, (x + y) % 256))
    encoded = fit_jpeg(image, limit=12_000)
    assert len(encoded) <= 12_000
    assert encoded.startswith(b"\xff\xd8")


def test_vision_sends_the_image_to_the_groq_vision_model(monkeypatch):
    captured = {}
    monkeypatch.setenv("EXTRACT_MODE", "vision")
    monkeypatch.delenv("VISION_MODEL", raising=False)

    def fake_post(url, json=None, headers=None, timeout=None):
        captured["json"] = json
        body = '{"invoice_number": "INV-9", "grand_total": 12, "line_items": []}'
        return _HTTPResponse(200, body)

    monkeypatch.setattr("httpx.post", fake_post)
    settings = ProviderSettings(
        name="groq",
        model="openai/gpt-oss-20b",
        base_url="https://api.groq.com/openai/v1",
        api_key="test-key",
    )
    invoice = extract_bytes(tiny_png(), "photo.png", settings=settings)
    message = captured["json"]["messages"][1]["content"]
    assert captured["json"]["model"] == "qwen/qwen3.8-27b"
    assert captured["json"]["response_format"] == {"type": "json_object"}
    assert message[0]["type"] == "text"
    assert message[1]["type"] == "image_url"
    assert message[1]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert invoice.source == "vision"
    assert invoice.invoice_number.value == "INV-9"
    assert invoice.grand_total.value == 12


def test_vision_requires_groq(monkeypatch):
    monkeypatch.setenv("EXTRACT_MODE", "vision")
    settings = ProviderSettings(name="heuristic")
    with pytest.raises(AppError) as caught:
        extract_bytes(tiny_png(), "photo.png", settings=settings)
    assert caught.value.code == "vision_requires_groq"


def test_ocr_mode_does_not_send_an_image(monkeypatch):
    monkeypatch.setenv("EXTRACT_MODE", "ocr")
    monkeypatch.setattr(
        "invoice_extractor.pipeline.read_image",
        lambda _image: "Invoice number: INV-1\nGrand total: 4\nVendor: Example Co",
    )
    called = {"post": False}

    def fake_post(*_args, **_kwargs):
        called["post"] = True
        raise AssertionError("ocr mode must not call Groq for this text")

    monkeypatch.setattr("httpx.post", fake_post)
    settings = ProviderSettings(name="heuristic")
    image = Image.new("RGB", (40, 40), "white")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    invoice = extract_bytes(buffer.getvalue(), "page.png", settings=settings)
    assert called["post"] is False
    assert invoice.source == "ocr"
    assert invoice.invoice_number.value == "INV-1"
