"""Groq and Ollama share one chat-completions client. Heuristic is the offline fallback.

Groq has a free tier. Ollama runs locally and needs no key. Both speak the same
HTTP shape, so one function serves both. The offline parser is not a model.
"""

import json
import logging
import math
import os
import time
from dataclasses import dataclass
from email.utils import parsedate_to_datetime

import httpx

from invoice_extractor.errors import AppError
from invoice_extractor.numbers import parse_amount
from invoice_extractor.schema import RawInvoice, RawLineItem

_SYSTEM_PROMPT = """You extract one invoice from OCR text.
The invoice may be Arabic, English, or both.
Reply with one JSON object and no other text. Use null for anything that is not printed.
Do not calculate a missing total. Copy dates as printed. Numbers must be JSON numbers, not strings.
currency is an ISO 4217 code when you can tell: EGP, USD, SAR, AED, EUR, GBP. Otherwise null.
Schema:
{"invoice_number": null, "invoice_date": null, "vendor_name": null,
 "vendor_tax_number": null, "buyer_name": null, "currency": null,
 "line_items": [{"description": null, "quantity": null, "unit_price": null, "line_total": null}],
 "subtotal": null, "tax": null, "grand_total": null,
 "field_confidence": {}}
field_confidence maps field names to a number from 0 to 1. Omit it if you are unsure.
"""

_INVOICE_KEYS = ("line_items", "grand_total", "invoice_number", "vendor_name", "subtotal")
_MAX_429_RETRIES = 5
_MAX_RETRY_AFTER_SECONDS = 120.0
_API_RETRY_BUDGET_SECONDS = 30.0
logger = logging.getLogger("invoice_extractor.llm")


_API_DEADLINE_SECONDS = 45.0


@dataclass(frozen=True)
class RetryPolicy:
    """How long one request may wait on HTTP 429, and when the request dies.

    The API shares one sleep budget of about 30s across every Groq call in the
    request, including the json_validate_failed retry, and a 45s deadline from
    the start. The eval CLI has neither cap: five tries, each wait up to 120s.
    """

    max_retries: int = _MAX_429_RETRIES
    max_wait: float = _MAX_RETRY_AFTER_SECONDS
    budget: float | None = _API_RETRY_BUDGET_SECONDS
    deadline: float | None = None


@dataclass
class AttemptClock:
    """Mutable wait and deadline for a single extract call."""

    policy: RetryPolicy
    started: float
    waited: float = 0.0

    def remaining(self) -> float | None:
        if self.policy.deadline is None:
            return None
        return self.started + self.policy.deadline - time.monotonic()


def _env_seconds(name: str, default: float) -> float:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return max(0.0, float(raw))
    except ValueError:
        return default


def api_retry_policy() -> RetryPolicy:
    """API limits. The eval policy is EVAL_RETRY and ignores these variables."""
    return RetryPolicy(
        budget=_env_seconds("GROQ_API_RETRY_BUDGET_SECONDS", _API_RETRY_BUDGET_SECONDS),
        deadline=_env_seconds("GROQ_API_DEADLINE_SECONDS", _API_DEADLINE_SECONDS),
    )


def start_clock(policy: RetryPolicy | None = None) -> AttemptClock:
    """Start the request clock. Pass EVAL_RETRY to skip the API caps."""
    return AttemptClock(policy=policy or api_retry_policy(), started=time.monotonic())


# Five tries, each wait capped at 120s, no total cap and no deadline. Eval only.
EVAL_RETRY = RetryPolicy(budget=None, deadline=None)


@dataclass(frozen=True)
class ProviderSettings:
    name: str
    model: str | None = None
    base_url: str | None = None
    api_key: str | None = None
    timeout: float = 60.0


# Model ids move. LLM_MODEL overrides these. Groq's free chat models were checked
# against Groq's rate-limit table in December 2026.
_PRESETS: dict[str, ProviderSettings] = {
    "heuristic": ProviderSettings("heuristic"),
    "ollama": ProviderSettings(
        "ollama",
        model="llama3.2",
        base_url="http://127.0.0.1:11434/v1",
    ),
    "groq": ProviderSettings(
        "groq",
        model="openai/gpt-oss-20b",
        base_url="https://api.groq.com/openai/v1",
    ),
}

_KEY_ENV = {
    "groq": ("LLM_API_KEY", "GROQ_API_KEY"),
    "ollama": ("LLM_API_KEY",),
}


def load_settings() -> ProviderSettings:
    """Read LLM_PROVIDER and optional overrides. Empty provider means heuristic."""
    name = os.getenv("LLM_PROVIDER", "heuristic").strip().lower() or "heuristic"
    preset = _PRESETS.get(name)
    if preset is None:
        known = ", ".join(sorted(_PRESETS))
        raise AppError(
            "invalid_provider",
            f"Unknown LLM_PROVIDER '{name}'. Use one of: {known}.",
            503,
        )
    api_key = _first_env(_KEY_ENV.get(name, ()))
    timeout = _timeout()
    return ProviderSettings(
        name=name,
        model=os.getenv("LLM_MODEL", "").strip() or preset.model,
        base_url=os.getenv("LLM_BASE_URL", "").strip() or preset.base_url,
        api_key=api_key,
        timeout=timeout,
    )


def extract_with_llm(
    text: str,
    settings: ProviderSettings,
    *,
    retry: RetryPolicy | None = None,
    clock: AttemptClock | None = None,
) -> RawInvoice:
    """Send OCR text to the configured model and parse the JSON object it returns."""
    if settings.name != "ollama" and not settings.api_key:
        raise AppError(
            "llm_not_configured",
            f"Set LLM_API_KEY to use the {settings.name} provider, or set LLM_PROVIDER=heuristic.",
            503,
        )
    if not settings.base_url or not settings.model:
        raise AppError(
            "llm_not_configured",
            "Set LLM_BASE_URL and LLM_MODEL for this provider.",
            503,
        )
    clipped = text[:12000]
    content = complete_chat(
        settings,
        _SYSTEM_PROMPT,
        f"Invoice OCR text:\n{clipped}",
        clock=clock or start_clock(retry),
    )
    try:
        return raw_from_payload(extract_json_object(content))
    except AppError:
        raise
    except Exception as exc:
        raise AppError(
            "llm_invalid_json",
            "The model JSON did not match the invoice schema.",
            502,
        ) from exc


def complete_chat(
    settings: ProviderSettings,
    system: str,
    user: str,
    *,
    retry: RetryPolicy | None = None,
    clock: AttemptClock | None = None,
    images: list[str] | None = None,
) -> str:
    """POST /chat/completions. The API key stays in the header and out of errors.

    Groq 429s are retried with Retry-After, then exponential backoff. A 400
    json_validate_failed, which response_format can provoke, is retried once
    without that field. The tolerant parser still accepts extra text.
    """
    url = settings.base_url.rstrip("/") + "/chat/completions"
    headers = {"Content-Type": "application/json"}
    if settings.api_key:
        headers["Authorization"] = f"Bearer {settings.api_key}"
    # One clock for this request, shared with the json_validate_failed retry.
    clock = clock or start_clock(retry)
    json_mode = True
    dropped_json_mode = False
    while True:
        payload = _chat_payload(settings, system, user, json_mode=json_mode, images=images)
        response = _post(url, headers, payload, settings, clock)
        if _json_validate_failed(response) and json_mode and not dropped_json_mode:
            detail = _safe_detail(response.text, settings.api_key)
            logger.warning(
                "json_validate_failed from %s; retrying without response_format. %s",
                settings.name,
                detail,
            )
            json_mode = False
            dropped_json_mode = True
            continue
        break
    if response.status_code >= 400:
        detail = _safe_detail(response.text, settings.api_key)
        logger.error("model HTTP %s from %s: %s", response.status_code, settings.name, detail)
        raise AppError(
            "llm_error",
            f"The language model returned HTTP {response.status_code}. {detail}".strip(),
            502,
        )
    try:
        body = response.json()
        return str(body["choices"][0]["message"]["content"])
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise AppError(
            "llm_error",
            "The language model response did not include a message.",
            502,
        ) from exc


def _chat_payload(
    settings: ProviderSettings,
    system: str,
    user: str,
    *,
    json_mode: bool,
    images: list[str] | None = None,
) -> dict:
    content: str | list[dict] = user
    if images:
        content = [{"type": "text", "text": user}]
        content.extend(
            {"type": "image_url", "image_url": {"url": url}} for url in images
        )
    payload: dict = {
        "model": settings.model,
        "temperature": 0,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": content},
        ],
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    if settings.name == "ollama":
        payload["format"] = "json"
    return payload


def _post(
    url: str,
    headers: dict,
    payload: dict,
    settings: ProviderSettings,
    clock: AttemptClock,
) -> httpx.Response:
    """POST once, then retry HTTP 429. The clock is shared by every call in the request."""
    policy = clock.policy
    retries = 0
    while True:
        timeout = _timeout_for_attempt(settings.timeout, clock)
        try:
            response = httpx.post(url, json=payload, headers=headers, timeout=timeout)
        except httpx.TimeoutException as exc:
            if _deadline_passed(clock):
                raise _deadline_error() from exc
            raise AppError(
                "llm_unavailable",
                f"The language model could not be reached ({settings.name}).",
                502,
            ) from exc
        except httpx.HTTPError as exc:
            raise AppError(
                "llm_unavailable",
                f"The language model could not be reached ({settings.name}).",
                502,
            ) from exc
        if _deadline_passed(clock):
            raise _deadline_error()
        if response.status_code != 429 or retries >= policy.max_retries:
            return response
        retries += 1
        delay = _retry_delay(response, retries, policy.max_wait)
        _reserve_wait(clock, delay)
        logger.warning(
            "HTTP 429 from %s; retry %s/%s in %.1fs",
            settings.name,
            retries,
            policy.max_retries,
            delay,
        )
        time.sleep(delay)
        clock.waited += delay


def _timeout_for_attempt(configured: float, clock: AttemptClock) -> float:
    """Shorten the HTTP timeout so a call cannot run past the request deadline."""
    remaining = clock.remaining()
    if remaining is None:
        return configured
    if remaining <= 0:
        raise _deadline_error()
    return min(configured, remaining)


def _reserve_wait(clock: AttemptClock, delay: float) -> None:
    """Refuse a sleep that would pass the shared budget or the request deadline."""
    retry_after = max(1, math.ceil(delay))
    budget = clock.policy.budget
    if budget is not None and clock.waited + delay > budget:
        raise AppError(
            "rate_limited",
            "The model is rate limiting requests. Try again after the Retry-After delay.",
            503,
            retry_after=retry_after,
        )
    remaining = clock.remaining()
    if remaining is not None and delay > remaining:
        raise _deadline_error(retry_after)


def _deadline_passed(clock: AttemptClock) -> bool:
    remaining = clock.remaining()
    return remaining is not None and remaining <= 0


def _deadline_error(retry_after: int = 1) -> AppError:
    return AppError(
        "deadline_exceeded",
        "The request deadline passed before the model finished. "
        "Try again after the Retry-After delay.",
        503,
        retry_after=retry_after,
    )


def _json_validate_failed(response: httpx.Response) -> bool:
    return response.status_code == 400 and "json_validate_failed" in (response.text or "")


def _retry_delay(response: httpx.Response, attempt: int, max_wait: float) -> float:
    """Prefer Retry-After. Otherwise 1s, 2s, 4s, doubling each attempt."""
    header = response.headers.get("retry-after", "").strip()
    if header:
        try:
            return min(max(float(header), 0.0), max_wait)
        except ValueError:
            try:
                moment = parsedate_to_datetime(header)
                delay = moment.timestamp() - time.time()
                return min(max(delay, 0.0), max_wait)
            except (TypeError, ValueError, OSError):
                pass
    return min(2.0 ** (attempt - 1), min(60.0, max_wait))


def extract_json_object(text: str) -> dict:
    """Pull the invoice object out of a reply that may include a fence or commentary."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("\n", 1)[-1]
        if cleaned.endswith("```"):
            cleaned = cleaned[: cleaned.rfind("```")]
    decoder = json.JSONDecoder()
    found: list[dict] = []
    index = 0
    while index < len(cleaned):
        start = cleaned.find("{", index)
        if start < 0:
            break
        try:
            obj, end = decoder.raw_decode(cleaned[start:])
        except json.JSONDecodeError:
            index = start + 1
            continue
        if isinstance(obj, dict):
            found.append(obj)
        index = start + max(end, 1)
    for obj in reversed(found):
        if any(key in obj for key in _INVOICE_KEYS):
            return obj
    if found:
        return found[-1]
    raise AppError("llm_invalid_json", "The model response was not valid JSON.", 502)


def raw_from_payload(payload: dict) -> RawInvoice:
    """Coerce strings and Arabic-Indic digits before Pydantic sees the object."""
    items = []
    for entry in payload.get("line_items") or []:
        if not isinstance(entry, dict):
            continue
        items.append(
            RawLineItem(
                description=_text(entry.get("description")),
                quantity=parse_amount(entry.get("quantity")),
                unit_price=parse_amount(entry.get("unit_price")),
                line_total=parse_amount(entry.get("line_total")),
            )
        )
    confidence = payload.get("field_confidence") or {}
    if not isinstance(confidence, dict):
        confidence = {}
    clean_confidence: dict[str, float] = {}
    for key, value in confidence.items():
        amount = parse_amount(value)
        if amount is None:
            continue
        clean_confidence[str(key)] = max(0.0, min(1.0, amount))
    return RawInvoice(
        invoice_number=_text(payload.get("invoice_number")),
        invoice_date=_text(payload.get("invoice_date")),
        vendor_name=_text(payload.get("vendor_name")),
        vendor_tax_number=_text(payload.get("vendor_tax_number")),
        buyer_name=_text(payload.get("buyer_name")),
        currency=_text(payload.get("currency")),
        line_items=items,
        subtotal=parse_amount(payload.get("subtotal")),
        tax=parse_amount(payload.get("tax")),
        grand_total=parse_amount(payload.get("grand_total")),
        field_confidence=clean_confidence,
    )


def _text(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _first_env(names: tuple[str, ...]) -> str | None:
    for name in names:
        value = os.getenv(name, "").strip()
        if value:
            return value
    return None


def _timeout() -> float:
    raw = os.getenv("LLM_TIMEOUT_SECONDS", "60").strip() or "60"
    try:
        return max(1.0, float(raw))
    except ValueError:
        return 60.0


def _safe_detail(text: str, api_key: str | None) -> str:
    """Full response body, with the API key removed. Not truncated.

    Groq puts failed_generation on json_validate_failed. Cutting the body hides it.
    """
    if api_key:
        text = text.replace(api_key, "***")
    return text
