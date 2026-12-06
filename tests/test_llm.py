"""The model client is mocked. No test talks to a network."""

import json

import httpx
import pytest
from invoice_extractor.errors import AppError
from invoice_extractor.llm import (
    EVAL_RETRY,
    ProviderSettings,
    extract_json_object,
    extract_with_llm,
    load_settings,
)
from invoice_extractor.pipeline import extract_bytes
from tests.conftest import ENGLISH_INVOICE, text_to_pdf, tiny_png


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


def test_pipeline_uses_the_vision_payload(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("LLM_API_KEY", "sk-test")
    monkeypatch.delenv("VISION_MODEL", raising=False)

    def fake_complete(settings, system, user, **kwargs):
        assert settings.api_key == "sk-test"
        assert settings.model == "qwen/qwen3.8-27b"
        assert settings.base_url == "https://api.groq.com/openai/v1"
        assert kwargs.get("images")
        assert "JSON" in system
        assert "Check#" in user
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

    monkeypatch.setattr("invoice_extractor.vision.complete_chat", fake_complete)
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


class _HTTPResponse:
    def __init__(self, status_code: int, text: str, headers: dict | None = None) -> None:
        self.status_code = status_code
        self.text = text
        self.headers = headers or {}

    def json(self):
        if self.status_code >= 400:
            raise ValueError("not json")
        return {"choices": [{"message": {"content": self.text}}]}


def _fake_response(content: str):
    return _HTTPResponse(200, content)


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


def test_groq_retries_429_and_honors_retry_after(monkeypatch):
    sleeps: list[float] = []
    calls = {"n": 0}
    monkeypatch.setattr("invoice_extractor.llm.time.sleep", lambda delay: sleeps.append(delay))

    def fake_post(url, json=None, headers=None, timeout=None):
        calls["n"] += 1
        if calls["n"] < 3:
            return _HTTPResponse(429, "rate limit", headers={"retry-after": "2"})
        return _fake_response('{"invoice_number": "INV-3", "grand_total": 1, "line_items": []}')

    monkeypatch.setattr("httpx.post", fake_post)
    settings = ProviderSettings(
        name="groq",
        model="openai/gpt-oss-20b",
        base_url="https://api.groq.com/openai/v1",
        api_key="test-key",
    )
    raw = extract_with_llm("Vendor Example Co total 1", settings)
    assert raw.invoice_number == "INV-3"
    assert sleeps == [2.0, 2.0]
    assert calls["n"] == 3


def test_retry_budget_is_shared_across_the_json_fallback(monkeypatch):
    sleeps: list[float] = []
    payloads: list[dict] = []
    monkeypatch.setattr("invoice_extractor.llm.time.sleep", lambda delay: sleeps.append(delay))
    step = {"n": 0}

    def fake_post(url, json=None, headers=None, timeout=None):
        step["n"] += 1
        payloads.append(json)
        if step["n"] == 1:
            return _HTTPResponse(429, "slow", headers={"retry-after": "20"})
        if step["n"] == 2:
            return _HTTPResponse(400, '{"error":{"code":"json_validate_failed"}}')
        return _HTTPResponse(429, "slow", headers={"retry-after": "20"})

    monkeypatch.setattr("httpx.post", fake_post)
    settings = ProviderSettings(
        name="groq",
        model="openai/gpt-oss-20b",
        base_url="https://api.groq.com/openai/v1",
        api_key="test-key",
    )
    with pytest.raises(AppError) as caught:
        extract_with_llm("Vendor Example Co total 1", settings)
    assert sleeps == [20.0]
    assert "response_format" not in payloads[-1]
    assert caught.value.code == "rate_limited"
    assert caught.value.retry_after == 20


def test_api_deadline_shrinks_the_timeout_and_blocks_a_late_retry(monkeypatch):
    now = {"t": 1000.0}
    sleeps: list[float] = []
    timeouts: list[float] = []
    monkeypatch.setenv("GROQ_API_RETRY_BUDGET_SECONDS", "100")
    monkeypatch.setenv("GROQ_API_DEADLINE_SECONDS", "15")
    monkeypatch.setattr("invoice_extractor.llm.time.monotonic", lambda: now["t"])

    def sleep(delay: float) -> None:
        sleeps.append(delay)
        now["t"] += delay

    monkeypatch.setattr("invoice_extractor.llm.time.sleep", sleep)

    def fake_post(url, json=None, headers=None, timeout=None):
        timeouts.append(timeout)
        return _HTTPResponse(429, "slow", headers={"retry-after": "10"})

    monkeypatch.setattr("httpx.post", fake_post)
    settings = ProviderSettings(
        name="groq",
        model="openai/gpt-oss-20b",
        base_url="https://api.groq.com/openai/v1",
        api_key="test-key",
        timeout=60,
    )
    with pytest.raises(AppError) as caught:
        extract_with_llm("Vendor Example Co total 1", settings)
    assert timeouts == [15, 5]
    assert sleeps == [10.0]
    assert caught.value.code == "deadline_exceeded"
    assert caught.value.status_code == 503
    assert caught.value.retry_after == 10


def test_deadline_includes_work_before_the_model_call(monkeypatch):
    now = {"t": 0.0}
    posts = {"n": 0}
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("GROQ_API_DEADLINE_SECONDS", "45")
    monkeypatch.setattr("invoice_extractor.llm.time.monotonic", lambda: now["t"])

    def pages(_data):
        now["t"] += 50
        from PIL import Image

        return [Image.new("RGB", (8, 8), "white")]

    def fake_post(url, json=None, headers=None, timeout=None):
        posts["n"] += 1
        return _fake_response('{"invoice_number": "INV-1", "grand_total": 10, "line_items": []}')

    monkeypatch.setattr("invoice_extractor.vision.page_images", pages)
    monkeypatch.setattr("httpx.post", fake_post)
    with pytest.raises(AppError) as caught:
        extract_bytes(tiny_png(), "photo.png")
    assert caught.value.code == "deadline_exceeded"
    assert caught.value.retry_after == 1
    assert posts["n"] == 0


def test_eval_retry_ignores_the_api_deadline(monkeypatch):
    sleeps: list[float] = []
    calls = {"n": 0}
    monkeypatch.setenv("GROQ_API_DEADLINE_SECONDS", "1")
    monkeypatch.setenv("GROQ_API_RETRY_BUDGET_SECONDS", "1")
    monkeypatch.setattr("invoice_extractor.llm.time.sleep", lambda delay: sleeps.append(delay))

    def fake_post(url, json=None, headers=None, timeout=None):
        calls["n"] += 1
        if calls["n"] == 1:
            return _HTTPResponse(429, "slow", headers={"retry-after": "40"})
        return _fake_response('{"invoice_number": "INV-6", "grand_total": 1, "line_items": []}')

    monkeypatch.setattr("httpx.post", fake_post)
    settings = ProviderSettings(
        name="groq",
        model="openai/gpt-oss-20b",
        base_url="https://api.groq.com/openai/v1",
        api_key="test-key",
    )
    raw = extract_with_llm("Vendor Example Co total 1", settings, retry=EVAL_RETRY)
    assert raw.invoice_number == "INV-6"
    assert sleeps == [40.0]


def test_api_budget_stops_before_a_long_retry(monkeypatch):
    sleeps: list[float] = []
    monkeypatch.setattr("invoice_extractor.llm.time.sleep", lambda delay: sleeps.append(delay))
    calls = {"n": 0}

    def fake_post(url, json=None, headers=None, timeout=None):
        calls["n"] += 1
        return _HTTPResponse(429, "slow down", headers={"retry-after": "20"})

    monkeypatch.setattr("httpx.post", fake_post)
    settings = ProviderSettings(
        name="groq",
        model="openai/gpt-oss-20b",
        base_url="https://api.groq.com/openai/v1",
        api_key="test-key",
    )
    with pytest.raises(AppError) as caught:
        extract_with_llm("Vendor Example Co total 1", settings)
    assert caught.value.status_code == 503
    assert caught.value.code == "rate_limited"
    assert caught.value.retry_after == 20
    assert sleeps == [20.0]
    assert calls["n"] == 2


def test_eval_retry_waits_the_long_interval(monkeypatch):
    sleeps: list[float] = []
    calls = {"n": 0}
    monkeypatch.setattr("invoice_extractor.llm.time.sleep", lambda delay: sleeps.append(delay))

    def fake_post(url, json=None, headers=None, timeout=None):
        calls["n"] += 1
        if calls["n"] == 1:
            return _HTTPResponse(429, "slow down", headers={"retry-after": "500"})
        return _fake_response('{"invoice_number": "INV-6", "grand_total": 1, "line_items": []}')

    monkeypatch.setattr("httpx.post", fake_post)
    settings = ProviderSettings(
        name="groq",
        model="openai/gpt-oss-20b",
        base_url="https://api.groq.com/openai/v1",
        api_key="test-key",
    )
    raw = extract_with_llm("Vendor Example Co total 1", settings, retry=EVAL_RETRY)
    assert raw.invoice_number == "INV-6"
    assert sleeps == [120.0]


def test_api_returns_503_and_retry_after(client, monkeypatch):
    sleeps: list[float] = []
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("GROQ_API_RETRY_BUDGET_SECONDS", "30")
    monkeypatch.setattr("invoice_extractor.llm.time.sleep", lambda delay: sleeps.append(delay))
    monkeypatch.setattr(
        "httpx.post",
        lambda url, json=None, headers=None, timeout=None: _HTTPResponse(
            429, "slow down", headers={"retry-after": "60"}
        ),
    )
    response = client.post(
        "/v1/extract",
        files={"file": ("invoice.pdf", text_to_pdf(ENGLISH_INVOICE), "application/pdf")},
    )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "rate_limited"
    assert response.headers["retry-after"] == "60"
    assert sleeps == []


def test_groq_429_without_retry_after_backs_off(monkeypatch):
    sleeps: list[float] = []
    calls = {"n": 0}
    monkeypatch.setattr("invoice_extractor.llm.time.sleep", lambda delay: sleeps.append(delay))

    def fake_post(url, json=None, headers=None, timeout=None):
        calls["n"] += 1
        if calls["n"] < 3:
            return _HTTPResponse(429, "rate limit", headers={})
        return _fake_response('{"invoice_number": "INV-4", "grand_total": 1, "line_items": []}')

    monkeypatch.setattr("httpx.post", fake_post)
    settings = ProviderSettings(
        name="groq",
        model="openai/gpt-oss-20b",
        base_url="https://api.groq.com/openai/v1",
        api_key="test-key",
    )
    extract_with_llm("Vendor Example Co total 1", settings)
    assert sleeps == [1.0, 2.0]


def test_json_validate_failed_retries_without_response_format(monkeypatch):
    payloads: list[dict] = []
    failed = "x" * 400 + "failed_generation-marker-END"

    def fake_post(url, json=None, headers=None, timeout=None):
        payloads.append(json)
        if len(payloads) == 1:
            body = '{"error":{"code":"json_validate_failed","failed_generation":"' + failed + '"}}'
            return _HTTPResponse(400, body, headers={})
        return _fake_response(
            'Note {"invoice_number": "INV-5", "grand_total": 9, "line_items": []}'
        )

    monkeypatch.setattr("httpx.post", fake_post)
    settings = ProviderSettings(
        name="groq",
        model="openai/gpt-oss-20b",
        base_url="https://api.groq.com/openai/v1",
        api_key="test-key",
    )
    raw = extract_with_llm("Vendor Example Co total 9", settings)
    assert "response_format" in payloads[0]
    assert "response_format" not in payloads[1]
    assert raw.invoice_number == "INV-5"
    assert raw.grand_total == 9


def test_json_validate_failed_error_keeps_failed_generation(monkeypatch):
    marker = "FAILED_GENERATION_" + ("abc123" * 40)

    def fake_post(url, json=None, headers=None, timeout=None):
        body = '{"error":{"code":"json_validate_failed","failed_generation":"' + marker + '"}}'
        return _HTTPResponse(400, body, headers={})

    monkeypatch.setattr("httpx.post", fake_post)
    settings = ProviderSettings(
        name="groq",
        model="openai/gpt-oss-20b",
        base_url="https://api.groq.com/openai/v1",
        api_key="test-key",
    )
    with pytest.raises(AppError) as caught:
        extract_with_llm("Vendor Example Co total 9", settings)
    assert marker in caught.value.message
    assert "json_validate_failed" in caught.value.message


def test_invalid_model_json(monkeypatch):
    monkeypatch.setattr(
        "invoice_extractor.llm.complete_chat",
        lambda *_args, **_kwargs: "I could not read that.",
    )
    settings = ProviderSettings(name="ollama", model="llama3.2", base_url="http://127.0.0.1:9/v1")
    with pytest.raises(AppError) as caught:
        extract_with_llm("some invoice text here", settings)
    assert caught.value.code == "llm_invalid_json"
