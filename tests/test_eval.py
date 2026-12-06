"""The scorer compares fields. It does not call OCR."""

from invoice_extractor.eval import discover, run_footer, run_header, score_invoice, values_match
from invoice_extractor.llm import ProviderSettings, load_settings
from invoice_extractor.pipeline import extract_text
from tests.conftest import ENGLISH_INVOICE


def test_score_perfect_and_wrong_total():
    invoice = extract_text(ENGLISH_INVOICE, source="ocr")
    truth = {
        "invoice_number": "INV-1058",
        "invoice_date": "2025-11-28",
        "vendor_name": "nile medical supplies",
        "vendor_tax_number": "312558901",
        "buyer_name": "Hana Farouk Clinic",
        "currency": "egp",
        "subtotal": 1087.5,
        "tax": 152.25,
        "grand_total": 1239.75,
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
        "needs_review": False,
    }
    scores = score_invoice(invoice, truth)
    assert all(scores.values())

    truth["grand_total"] = 1
    scores = score_invoice(invoice, truth)
    assert scores["grand_total"] is False
    assert scores["invoice_number"] is True


def test_missing_line_counts_as_a_miss():
    invoice = extract_text(ENGLISH_INVOICE, source="ocr")
    truth = {
        "invoice_number": "INV-1058",
        "invoice_date": "2025-11-28",
        "vendor_name": "Nile Medical Supplies",
        "vendor_tax_number": "312-558-901",
        "buyer_name": "Hana Farouk Clinic",
        "currency": "EGP",
        "subtotal": 1087.5,
        "tax": 152.25,
        "grand_total": 1239.75,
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
            {"description": "Missing row", "quantity": 1, "unit_price": 1, "line_total": 1},
        ],
    }
    scores = score_invoice(invoice, truth)
    assert scores["line_3_description"] is False
    assert scores["line_1_description"] is True


def test_values_match_none_to_none():
    assert values_match("buyer_name", None, None) is True
    assert values_match("tax", None, 1) is False


def test_header_names_the_provider_and_the_synthetic_set(tmp_path, monkeypatch):
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    settings = load_settings()
    header = "\n".join(run_header(settings, tmp_path))
    assert "Provider: heuristic" in header
    assert "No language model was called" in header
    assert "not an OCR+LLM" in header
    (tmp_path / "SYNTHETIC.txt").write_text("synthetic\n", encoding="utf-8")
    header = "\n".join(run_header(settings, tmp_path))
    assert "scripts/generate_samples.py" in header
    assert "Not real invoices" in header
    footer = run_footer(settings, tmp_path)
    assert "heuristic baseline on synthetic samples" in footer
    assert "not an OCR+LLM result on real invoices" in footer
    groq = ProviderSettings(name="groq", model="openai/gpt-oss-20b")
    assert "Provider: groq" in "\n".join(run_header(groq, tmp_path))
    assert "openai/gpt-oss-20b" in "\n".join(run_header(groq, tmp_path))


def test_discover_pairs_sibling_json(tmp_path):
    (tmp_path / "a.png").write_bytes(b"png")
    (tmp_path / "a.json").write_text("{}", encoding="utf-8")
    (tmp_path / "orphan.jpg").write_bytes(b"jpg")
    pairs = discover(tmp_path)
    assert pairs == [(tmp_path / "a.png", tmp_path / "a.json")]
