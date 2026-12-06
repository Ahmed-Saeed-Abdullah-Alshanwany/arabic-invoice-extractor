"""The public schema rejects impossible confidence and keeps ISO dates."""

from datetime import date

import pytest
from invoice_extractor.schema import Extracted, InvoiceExtraction, pack
from pydantic import ValidationError


def test_confidence_must_be_between_zero_and_one():
    with pytest.raises(ValidationError):
        Extracted[str](value="INV-1", confidence=1.4)


def test_date_serializes_as_iso():
    invoice = InvoiceExtraction(invoice_date=pack(date(2026, 3, 15), 0.9))
    payload = invoice.model_dump(mode="json")
    assert payload["invoice_date"]["value"] == "2026-03-15"
    restored = InvoiceExtraction.model_validate(payload)
    assert restored.invoice_date.value == date(2026, 3, 15)


def test_missing_value_is_flagged_unless_the_caller_says_it_is_optional():
    missing = pack(None, 0.9)
    assert missing.value is None
    assert missing.confidence == 0
    assert missing.needs_review is True
    optional = pack(None, 0.9, review=False)
    assert optional.needs_review is False
