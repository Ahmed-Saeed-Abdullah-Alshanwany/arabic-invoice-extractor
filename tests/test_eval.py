"""The scorer compares fields. It does not call OCR."""

from invoice_extractor.eval import (
    discover,
    labeled_field_names,
    labeled_scores,
    main,
    run_footer,
    run_header,
    score_invoice,
    strict_misses,
    values_match,
)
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


def test_unlabeled_null_counts_in_the_old_score_and_not_the_new_one():
    invoice = extract_text(ENGLISH_INVOICE, source="ocr")
    invoice.buyer_name.value = None
    truth = {
        "invoice_number": "INV-1058",
        "invoice_date": "2025-11-28",
        "vendor_name": "Nile Medical Supplies",
        "vendor_tax_number": "312-558-901",
        "buyer_name": None,
        "currency": "EGP",
        "subtotal": 1087.5,
        "tax": 152.25,
        "grand_total": 1239.75,
        "line_items": [],
        "_unlabeled_fields": ["buyer_name"],
    }
    scores = score_invoice(invoice, truth)
    kept = labeled_scores(scores, truth)
    assert scores["buyer_name"] is True
    assert "buyer_name" not in kept
    assert kept["invoice_number"] is True
    assert len(kept) == len(scores) - 1


def test_missing_image_is_counted_as_an_error(tmp_path, capsys):
    (tmp_path / "only.json").write_text(
        '{"invoice_number": "1", "grand_total": 1, "_unlabeled_fields": ["buyer_name"]}\n',
        encoding="utf-8",
    )
    code = main([str(tmp_path)])
    output = capsys.readouterr().out
    assert code == 1
    assert "ERROR missing_image" in output
    assert "Errors: 1" in output
    assert "Field accuracy (all fields)" in output
    assert "Field accuracy (labeled fields only)" in output
    assert "not in the accuracy ratios" in output
    assert "Field accuracy (strict)" in output
    # Nine header fields, buyer_name unlabeled, so eight labeled fields are wrong.
    strict = output.split("Field accuracy (strict)", 1)[1]
    assert "0/8" in strict
    misses = strict_misses({"invoice_number": "1", "_unlabeled_fields": ["buyer_name"]})
    assert set(misses.values()) == {False}
    assert "buyer_name" not in misses
    assert "buyer_name" not in labeled_field_names({"_unlabeled_fields": ["buyer_name"]})


def test_discover_pairs_sibling_json(tmp_path):
    (tmp_path / "a.png").write_bytes(b"png")
    (tmp_path / "a.json").write_text('{"invoice_number": "1"}\n', encoding="utf-8")
    (tmp_path / "orphan.jpg").write_bytes(b"jpg")
    (tmp_path / "only.json").write_text('{"grand_total": 1}\n', encoding="utf-8")
    pairs = discover(tmp_path)
    assert (tmp_path / "a.png", tmp_path / "a.json") in pairs
    assert (tmp_path / "only.jpg", tmp_path / "only.json") in pairs
    assert all(path.suffix != ".jpg" or path.name != "orphan.jpg" for path, _ in pairs)
