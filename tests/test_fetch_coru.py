"""The CORU fetch script checks hashes and does not trust a changed zip."""

import importlib.util
from pathlib import Path

import pytest
from invoice_extractor.eval import discover

_SPEC = importlib.util.spec_from_file_location(
    "fetch_coru",
    Path("scripts/fetch_coru.py"),
)
fetch_coru = importlib.util.module_from_spec(_SPEC)
assert _SPEC.loader is not None
_SPEC.loader.exec_module(fetch_coru)


def test_sources_and_checksums_list_the_same_17_files():
    mapping = fetch_coru.image_map()
    checksums = fetch_coru.load_checksums()
    assert len(mapping) == 17
    assert set(mapping) == set(checksums)
    assert fetch_coru.REVISION == "b032b74f26346da8c4c090d37079b51adbadcb6d"
    assert all(name.startswith("crs_") and name.endswith(".jpg") for name in mapping)
    members = list(mapping.values())
    assert all(member.startswith("test/") and member.endswith(".jpg") for member in members)


def test_verify_rejects_a_changed_image(tmp_path):
    name = "crs_0002998f.jpg"
    (tmp_path / name).write_bytes(b"not the receipt")
    (tmp_path / "checksums.txt").write_text(
        f"abc123  {name}\n",
        encoding="utf-8",
    )
    with pytest.raises(fetch_coru.ChecksumError, match="expected abc123"):
        fetch_coru.verify_files(tmp_path, fetch_coru.load_checksums(tmp_path / "checksums.txt"))


def test_real_coru_labels_are_what_the_eval_discovers():
    pairs = discover(Path("data/real_coru"))
    names = sorted(truth.name for _image, truth in pairs)
    assert len(names) == 17
    assert "crs_0002998f.json" in names
    assert all(not image.is_file() or image.suffix == ".jpg" for image, _truth in pairs)
