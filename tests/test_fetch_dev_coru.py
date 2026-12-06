"""The dev CORU fetch script is a different split from data/real_coru."""

import importlib.util
from pathlib import Path

import pytest
from invoice_extractor.eval import discover

_SPEC = importlib.util.spec_from_file_location(
    "fetch_dev_coru",
    Path("scripts/fetch_dev_coru.py"),
)
fetch_dev = importlib.util.module_from_spec(_SPEC)
assert _SPEC.loader is not None
_SPEC.loader.exec_module(fetch_dev)

_REAL = importlib.util.spec_from_file_location(
    "fetch_coru",
    Path("scripts/fetch_coru.py"),
)
fetch_real = importlib.util.module_from_spec(_REAL)
assert _REAL.loader is not None
_REAL.loader.exec_module(fetch_real)


def test_dev_sources_and_checksums_list_the_same_files():
    mapping = fetch_dev.image_map()
    checksums = fetch_dev.load_checksums()
    assert len(mapping) == 16
    assert set(mapping) == set(checksums)
    assert fetch_dev.REVISION == fetch_real.REVISION
    assert fetch_dev.REVISION == "b032b74f26346da8c4c090d37079b51adbadcb6d"
    assert fetch_dev.ZIP_PATH == "Receipt/val.zip"
    assert all(name.startswith("dev_") and name.endswith(".jpg") for name in mapping)
    members = list(mapping.values())
    assert all(member.startswith("val/images/") and member.endswith(".jpg") for member in members)


def test_dev_set_does_not_reuse_the_held_out_receipts():
    dev_members = set(fetch_dev.image_map().values())
    real_members = set(fetch_real.image_map().values())
    assert dev_members.isdisjoint(real_members)
    dev_ids = {path.split("/")[-1][:8] for path in dev_members}
    real_ids = {path.split("/")[-1][:8] for path in real_members}
    assert dev_ids.isdisjoint(real_ids)


def test_verify_rejects_a_changed_dev_image(tmp_path):
    name = "dev_0001d357.jpg"
    (tmp_path / name).write_bytes(b"not the receipt")
    (tmp_path / "checksums.txt").write_text(f"abc123  {name}\n", encoding="utf-8")
    with pytest.raises(fetch_dev.ChecksumError, match="expected abc123"):
        fetch_dev.verify_files(tmp_path, fetch_dev.load_checksums(tmp_path / "checksums.txt"))


def test_dev_labels_are_what_the_eval_discovers():
    pairs = discover(Path("data/dev_coru"))
    names = sorted(truth.name for _image, truth in pairs)
    assert len(names) == 16
    assert "dev_0001d357.json" in names
    assert all(not image.is_file() for image, _truth in pairs)
