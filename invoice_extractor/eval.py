"""Field-level accuracy against ground-truth JSON files.

Pair each invoice with a JSON file of the same stem:

    data/samples/en_clinic.png
    data/samples/en_clinic.json

Numbers match within 0.05. Text matches after case-folding, alef normalization,
and ignoring spaces and dashes in tax numbers. Line items are compared in order.
"""

import json
import re
import sys
from pathlib import Path

from invoice_extractor.errors import AppError
from invoice_extractor.llm import EVAL_RETRY, ProviderSettings, load_settings
from invoice_extractor.pipeline import extract_bytes, load_extract_mode
from invoice_extractor.schema import InvoiceExtraction

HEADER_FIELDS = (
    "invoice_number",
    "invoice_date",
    "vendor_name",
    "vendor_tax_number",
    "buyer_name",
    "currency",
    "subtotal",
    "tax",
    "grand_total",
)
LINE_FIELDS = ("description", "quantity", "unit_price", "line_total")
_NUMBER_FIELDS = {"subtotal", "tax", "grand_total", "quantity", "unit_price", "line_total"}
_TEXT_FOLD = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي", "ة": "ه"})
_AMOUNT_TOLERANCE = 0.05


def discover(root: Path) -> list[tuple[Path, Path]]:
    """Ground-truth JSON files and the invoice image or PDF beside them.

    A label whose image has not been downloaded yet is still returned. The
    image path then points at the missing `.jpg`, and the caller counts an error.
    """
    pairs: list[tuple[Path, Path]] = []
    if not root.exists():
        return pairs
    for truth in sorted(path for path in root.rglob("*.json") if path.is_file()):
        if not _looks_like_truth(truth):
            continue
        image = _image_for_truth(truth)
        pairs.append((image, truth))
    return pairs


def _looks_like_truth(path: Path) -> bool:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    return isinstance(data, dict) and ("invoice_number" in data or "grand_total" in data)


def _image_for_truth(truth: Path) -> Path:
    for suffix in (".png", ".jpg", ".jpeg", ".pdf"):
        candidate = truth.with_suffix(suffix)
        if candidate.is_file():
            return candidate
    return truth.with_suffix(".jpg")


def score_invoice(prediction: InvoiceExtraction, truth: dict) -> dict[str, bool]:
    """Map a field name to whether the prediction matches the truth.

    Every header field is scored, including ones listed in `_unlabeled_fields`.
    That is the original score. `labeled_scores` drops those fields.
    """
    scores: dict[str, bool] = {}
    for name in HEADER_FIELDS:
        predicted = getattr(prediction, name).value
        scores[name] = values_match(name, predicted, truth.get(name))
    expected_lines = truth.get("line_items") or []
    for index, expected in enumerate(expected_lines):
        prefix = f"line_{index + 1}"
        if index >= len(prediction.line_items):
            for part in LINE_FIELDS:
                scores[f"{prefix}_{part}"] = False
            continue
        item = prediction.line_items[index]
        for part in LINE_FIELDS:
            predicted = getattr(item, part).value
            scores[f"{prefix}_{part}"] = values_match(part, predicted, expected.get(part))
    if "needs_review" in truth:
        scores["needs_review"] = bool(prediction.needs_review) == bool(truth["needs_review"])
    return scores


def labeled_scores(scores: dict[str, bool], truth: dict) -> dict[str, bool]:
    """Drop fields the label file marks as unlabeled. Other fields stay."""
    skip = set(truth.get("_unlabeled_fields") or [])
    return {name: ok for name, ok in scores.items() if name not in skip}


def labeled_field_names(truth: dict) -> list[str]:
    """Fields strict scoring counts, including when the file fails to extract."""
    names = list(HEADER_FIELDS)
    for index, _item in enumerate(truth.get("line_items") or []):
        for part in LINE_FIELDS:
            names.append(f"line_{index + 1}_{part}")
    if "needs_review" in truth:
        names.append("needs_review")
    skip = set(truth.get("_unlabeled_fields") or [])
    return [name for name in names if name not in skip]


def strict_misses(truth: dict) -> dict[str, bool]:
    """Every labeled field on a file that errored counts as wrong."""
    return {name: False for name in labeled_field_names(truth)}


def values_match(field: str, predicted: object, expected: object) -> bool:
    if field in _NUMBER_FIELDS or field in {"quantity", "unit_price", "line_total"}:
        return _numbers_match(predicted, expected)
    if field == "invoice_date":
        return _date_match(predicted, expected)
    if field == "vendor_tax_number":
        return _digits_only(predicted) == _digits_only(expected)
    if field == "currency":
        return _fold(predicted).upper() == _fold(expected).upper()
    return _fold(predicted) == _fold(expected)


def run_header(settings: ProviderSettings, root: Path) -> list[str]:
    """Say which reader ran, and that data/samples is not a real-invoice score."""
    lines = [f"Provider: {settings.name}", f"Mode: {load_extract_mode()}"]
    if settings.name == "heuristic":
        lines.append("Heuristic baseline: the offline parser ran. No language model was called.")
        lines.append("This is not an OCR+LLM result.")
    else:
        lines.append(f"Model: {settings.model}")
    if (root / "SYNTHETIC.txt").is_file():
        lines.append("Synthetic samples from scripts/generate_samples.py. Not real invoices.")
    return lines


def run_footer(settings: ProviderSettings, root: Path) -> str:
    synthetic = (root / "SYNTHETIC.txt").is_file()
    if settings.name == "heuristic" and synthetic:
        return (
            "Overall is the heuristic baseline on synthetic samples, "
            "not an OCR+LLM result on real invoices."
        )
    if settings.name == "heuristic":
        return "Overall is the heuristic baseline. No language model was called."
    if synthetic:
        return f"Overall is the {settings.name} score on synthetic samples, not on real invoices."
    return f"Overall is the {settings.name} score on this folder."


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 1:
        print("Usage: python -m invoice_extractor.eval FOLDER", file=sys.stderr)
        return 2
    root = Path(args[0])
    pairs = discover(root)
    if not pairs:
        print(f"No invoice + JSON pairs in {root}", file=sys.stderr)
        print(
            "Each file needs a sibling with the same name and a .json extension.",
            file=sys.stderr,
        )
        return 1

    try:
        settings = load_settings()
    except AppError as exc:
        print(exc.message, file=sys.stderr)
        return 1

    for line in run_header(settings, root):
        print(line)
    print()

    all_totals: dict[str, list[int]] = {}
    labeled_totals: dict[str, list[int]] = {}
    strict_totals: dict[str, list[int]] = {}
    failures = 0
    print(f"{'file':<24} {'all_fields':>10} {'labeled':>10} review")
    for invoice_path, truth_path in pairs:
        truth = json.loads(truth_path.read_text(encoding="utf-8"))
        if not invoice_path.is_file():
            failures += 1
            print(f"{invoice_path.name:<24} ERROR missing_image: file is not in the folder")
            _accumulate(strict_totals, strict_misses(truth))
            continue
        try:
            prediction = extract_bytes(
                invoice_path.read_bytes(),
                invoice_path.name,
                settings=settings,
                retry=EVAL_RETRY,
            )
        except AppError as exc:
            failures += 1
            print(f"{invoice_path.name:<24} ERROR {exc.code}: {exc.message}")
            _accumulate(strict_totals, strict_misses(truth))
            continue
        except Exception as exc:
            failures += 1
            print(f"{invoice_path.name:<24} ERROR {type(exc).__name__}: {exc}")
            _accumulate(strict_totals, strict_misses(truth))
            continue
        scores = score_invoice(prediction, truth)
        kept = labeled_scores(scores, truth)
        review = "yes" if prediction.needs_review else "no"
        print(f"{invoice_path.name:<24} {_ratio(scores):>10} {_ratio(kept):>10} {review}")
        _accumulate(all_totals, scores)
        _accumulate(labeled_totals, kept)
        _accumulate(strict_totals, kept)

    _print_accuracy("Field accuracy (all fields)", all_totals)
    _print_accuracy("Field accuracy (labeled fields only)", labeled_totals)
    _print_accuracy("Field accuracy (strict)", strict_totals)
    print(f"Errors: {failures}")
    print("Errors are files that were not scored. They are not in the accuracy ratios.")
    print("Strict counts every labeled field on an error file as wrong.")
    print(run_footer(settings, root))
    return 1 if failures else 0


def _accumulate(totals: dict[str, list[int]], scores: dict[str, bool]) -> None:
    for name, ok in scores.items():
        bucket = totals.setdefault(_group(name), [0, 0])
        bucket[0] += int(ok)
        bucket[1] += 1


def _print_accuracy(title: str, totals: dict[str, list[int]]) -> None:
    print(f"\n{title}")
    overall_hit = 0
    overall_n = 0
    for name in list(HEADER_FIELDS) + list(LINE_FIELDS) + ["needs_review"]:
        if name not in totals:
            continue
        hit, count = totals[name]
        overall_hit += hit
        overall_n += count
        print(f"  {name:<20} {hit:>3}/{count:<3} {_pct(hit, count)}")
    print(f"  {'overall':<20} {overall_hit:>3}/{overall_n:<3} {_pct(overall_hit, overall_n)}")


def _ratio(scores: dict[str, bool]) -> str:
    correct = sum(1 for ok in scores.values() if ok)
    return f"{correct}/{len(scores)}"


def _group(name: str) -> str:
    for part in LINE_FIELDS:
        if name.endswith("_" + part):
            return part
    return name


def _numbers_match(predicted: object, expected: object) -> bool:
    if predicted is None and expected is None:
        return True
    if predicted is None or expected is None:
        return False
    try:
        return abs(float(predicted) - float(expected)) <= _AMOUNT_TOLERANCE
    except (TypeError, ValueError):
        return False


def _date_match(predicted: object, expected: object) -> bool:
    if predicted is None and expected in (None, ""):
        return True
    if predicted is None or expected in (None, ""):
        return False
    iso = predicted.isoformat() if hasattr(predicted, "isoformat") else str(predicted)
    return iso == str(expected)


def _digits_only(value: object) -> str:
    if value is None:
        return ""
    return re.sub(r"\D", "", str(value))


def _fold(value: object) -> str:
    if value is None:
        return ""
    text = str(value).strip().lower().translate(_TEXT_FOLD)
    return re.sub(r"\s+", " ", text)


def _pct(hit: int, count: int) -> str:
    if count == 0:
        return "n/a"
    return f"{hit / count:.1%}"


if __name__ == "__main__":
    raise SystemExit(main())
