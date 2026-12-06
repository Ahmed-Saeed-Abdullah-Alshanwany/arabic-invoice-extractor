"""The model client is mocked. No test talks to a network."""

import json

import httpx
import pytest
from invoice_extractor.errors import AppError
from invoice_extractor.llm import (
    ProviderSettings,
    extract_json_object,
    extract_with_llm,
    load_settings,
)
from invoice_extractor.pipeline import extract_bytes
from tests.conftest import ENGLISH_INVOICE, text_to_pdf


def test_fenced_json_with_commentary():
    text = """Here is the invoice:
```json
{"invoice_number": "INV-9", "grand_total": 10, "line_items": []}
```
"""
    assert extract_json_object(text)["invoice_number"] == "INV-9"


def test_prefers_the_object_that_looks_like_an_invoice():
    text = 'Note {"status": "thinking"} then {"invoice_number": "INV-2", "grand_total": 3}'
    assert extract_json_object(text)["invoice_number"] == "INV-2"


def test_unknown_provider(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "made-up")
    with pytest.raises(AppError) as caught:
        load_settings()
    assert caught.value.code == "invalid_provider"


def test_groq_requires_a_key(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    settings = load_settings()
    with pytest.raises(AppError) as caught:
        extract_with_llm("Invoice number: INV-1", settings)
    assert caught.value.code == "llm_not_configured"


def test_openai_is_not_a_named_provider(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    with pytest.raises(AppError) as caught:
        load_settings()
    assert caught.value.code == "invalid_provider"


def test_pipeline_uses_the_model_payload_not_the_heuristic(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("LLM_API_KEY", "sk-test")

    def fake_complete(settings, system, user):
        assert settings.api_key == "sk-test"
        assert settings.model == "openai/gpt-oss-20b"
        assert settings.base_url == "https://api.groq.com/openai/v1"
        assert "INV-1058" in user
        assert "JSON" in system
        return json.dumps(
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
                        "quantity": "٢٠",
                        "unit_price": "45.00",
                        "line_total": 900,
                    }
                ],
                "subtotal": 900,
                "tax": 0,
                "grand_total": 900,
                "field_confidence": {"invoice_number": 0.42},
            }
        )

    monkeypatch.setattr("invoice_extractor.llm.complete_chat", fake_complete)
    invoice = extract_bytes(text_to_pdf(ENGLISH_INVOICE), "invoice.pdf")
    assert invoice.provider == "groq"
    assert invoice.line_items[0].quantity.value == 20
    assert invoice.invoice_number.confidence == 0.42
    assert invoice.invoice_number.needs_review is True
    assert invoice.grand_total.value == 900


def test_model_http_failure_is_an_app_error(monkeypatch):
    def explode(*_args, **_kwargs):
        raise httpx.ConnectError("connection refused")

    monkeypatch.setattr("httpx.post", explode)
    settings = ProviderSettings(
        name="ollama",
        model="llama3.2",
        base_url="http://127.0.0.1:11434/v1",
    )
    with pytest.raises(AppError) as caught:
        extract_with_llm("Invoice total 10 and vendor Example Co", settings)
    assert caught.value.code == "llm_unavailable"


def _fake_response(content: str):
    class Response:
        status_code = 200
        text = content

        def json(self):
            return {"choices": [{"message": {"content": content}}]}

    return Response()


def test_groq_asks_for_json_and_still_parses_a_messy_reply(monkeypatch):
    captured = {}

    def fake_post(url, json=None, headers=None, timeout=None):
        captured["url"] = url
        captured["json"] = json
        messy = (
            "Here is the invoice I found:\n"
            '{"invoice_number": "INV-7", "grand_total": 3, "line_items": []}\n'
            "Let me know if you need more."
        )
        return _fake_response(messy)

    monkeypatch.setattr("httpx.post", fake_post)
    settings = ProviderSettings(
        name="groq",
        model="openai/gpt-oss-20b",
        base_url="https://api.groq.com/openai/v1",
        api_key="test-key",
    )
    raw = extract_with_llm("Vendor Example Co invoice total 3", settings)
    assert captured["json"]["response_format"] == {"type": "json_object"}
    assert "format" not in captured["json"]
    assert raw.invoice_number == "INV-7"
    assert raw.grand_total == 3


def test_ollama_asks_for_json_format(monkeypatch):
    captured = {}

    def fake_post(url, json=None, headers=None, timeout=None):
        captured["json"] = json
        return _fake_response('{"invoice_number": "INV-8", "grand_total": 4, "line_items": []}')

    monkeypatch.setattr("httpx.post", fake_post)
    settings = ProviderSettings(
        name="ollama",
        model="llama3.2",
        base_url="http://127.0.0.1:11434/v1",
    )
    raw = extract_with_llm("Vendor Example Co invoice total 4", settings)
    assert captured["json"]["format"] == "json"
    assert captured["json"]["response_format"] == {"type": "json_object"}
    assert raw.invoice_number == "INV-8"


def test_invalid_model_json(monkeypatch):
    monkeypatch.setattr(
        "invoice_extractor.llm.complete_chat",
        lambda *_args, **_kwargs: "I could not read that.",
    )
    settings = ProviderSettings(name="ollama", model="llama3.2", base_url="http://127.0.0.1:9/v1")
    with pytest.raises(AppError) as caught:
        extract_with_llm("some invoice text here", settings)
    assert caught.value.code == "llm_invalid_json"
