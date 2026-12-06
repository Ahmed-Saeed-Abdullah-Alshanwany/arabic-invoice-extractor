"""Download the 17 CORU receipt photos next to the committed labels.

The images stay out of git. checksums.txt pins the bytes from one dataset commit.

    python scripts/fetch_coru.py
"""

import hashlib
import sys
import zipfile
from pathlib import Path

REPO_ID = "abdoelsayed/CORU"
REPO_TYPE = "dataset"
ZIP_PATH = "QA/test.zip"
# Commit of the dataset repo. From the Hugging Face dataset API `sha` field
# on 2026-12-06 (lastModified 2026-11-12).
REVISION = "b032b74f26346da8c4c090d37079b51adbadcb6d"

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "real_coru"
SOURCES = OUT / "SOURCES.md"
CHECKSUMS = OUT / "checksums.txt"


class ChecksumError(Exception):
    """A downloaded image does not match checksums.txt."""


def image_map(sources: Path = SOURCES) -> dict[str, str]:
    """Map crs_<id>.jpg to the path inside QA/test.zip, from SOURCES.md."""
    mapping: dict[str, str] = {}
    for line in sources.read_text(encoding="utf-8").splitlines():
        if " -> " not in line or not line.startswith("crs_"):
            continue
        dest, member = line.split(" -> ", 1)
        mapping[dest.strip()] = member.strip()
    if len(mapping) != 17:
        raise ChecksumError(f"SOURCES.md lists {len(mapping)} images, expected 17.")
    return mapping


def load_checksums(path: Path = CHECKSUMS) -> dict[str, str]:
    found: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        digest, name = stripped.split()
        found[name] = digest
    return found


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def verify_files(root: Path, expected: dict[str, str]) -> None:
    """Raise ChecksumError if any image is missing or its SHA-256 differs."""
    problems: list[str] = []
    for name, digest in expected.items():
        path = root / name
        if not path.is_file():
            problems.append(f"missing {name}")
            continue
        actual = sha256_bytes(path.read_bytes())
        if actual != digest:
            problems.append(f"{name}: expected {digest}, got {actual}")
    extra = sorted(path.name for path in root.glob("crs_*.jpg") if path.name not in expected)
    for name in extra:
        problems.append(f"unexpected {name}")
    if problems:
        raise ChecksumError("CORU checksums failed:\n" + "\n".join(problems))


def fetch(root: Path = OUT) -> None:
    from huggingface_hub import hf_hub_download

    mapping = image_map()
    expected = load_checksums()
    if set(expected) != set(mapping):
        raise ChecksumError("checksums.txt and SOURCES.md do not list the same files.")
    archive = hf_hub_download(
        repo_id=REPO_ID,
        filename=ZIP_PATH,
        repo_type=REPO_TYPE,
        revision=REVISION,
    )
    root.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as bundle:
        names = set(bundle.namelist())
        for dest, member in mapping.items():
            if member not in names:
                raise ChecksumError(f"{member} is not in {ZIP_PATH} at {REVISION}")
            (root / dest).write_bytes(bundle.read(member))
    verify_files(root, expected)
    print(f"Verified {len(expected)} images in {root}")
    print(f"Revision {REVISION}")


def main() -> int:
    try:
        fetch()
    except ChecksumError as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
