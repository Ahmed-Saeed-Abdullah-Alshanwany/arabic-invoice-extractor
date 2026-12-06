"""Vision extraction is mocked. It must not call Groq."""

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
    monkeypatch.delenv("VISION_MODEL", raising=False)

    def fake_post(url, json=None, headers=None, timeout=None):
        captured["json"] = json
        body = (
            '{"invoice_number": "#INV-9", "vendor_name": "Cold Stone - CFC Carrefour", '
            '"vendor_tax_number": "200-218-7279", "currency": "not printed", '
            '"grand_total": 12, "line_items": []}'
        )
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
    assert "Check#" in message[0]["text"]
    assert message[1]["type"] == "image_url"
    assert message[1]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert invoice.source == "vision"
    assert invoice.provider == "groq"
    assert invoice.invoice_number.value == "INV-9"
    assert invoice.vendor_name.value == "Cold Stone"
    assert invoice.vendor_tax_number.value == "200218727"
    assert invoice.currency.value is None
    assert invoice.grand_total.value == 12


def test_vision_model_override_is_what_gets_sent(monkeypatch):
    captured = {}
    monkeypatch.setenv("VISION_MODEL", "custom/vision-id")

    def fake_post(url, json=None, headers=None, timeout=None):
        captured["model"] = json["model"]
        return _HTTPResponse(200, '{"invoice_number": "1", "grand_total": 1, "line_items": []}')

    monkeypatch.setattr("httpx.post", fake_post)
    settings = ProviderSettings(
        name="groq",
        model="openai/gpt-oss-20b",
        base_url="https://api.groq.com/openai/v1",
        api_key="test-key",
    )
    extract_bytes(tiny_png(), "photo.png", settings=settings)
    assert captured["model"] == "custom/vision-id"


def test_vision_requires_groq():
    settings = ProviderSettings(
        name="ollama", model="llama3.2", base_url="http://127.0.0.1:11434/v1"
    )
    with pytest.raises(AppError) as caught:
        extract_bytes(tiny_png(), "photo.png", settings=settings)
    assert caught.value.code == "vision_requires_groq"


def test_vision_requires_an_api_key():
    settings = ProviderSettings(
        name="groq",
        model="openai/gpt-oss-20b",
        base_url="https://api.groq.com/openai/v1",
        api_key=None,
    )
    with pytest.raises(AppError) as caught:
        extract_bytes(tiny_png(), "photo.png", settings=settings)
    assert caught.value.code == "llm_not_configured"
