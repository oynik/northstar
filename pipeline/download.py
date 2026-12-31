"""Streaming downloader and MD5 verifier for the three allowed YouNiverse tables."""

from __future__ import annotations

import argparse
import hashlib
import urllib.request
from pathlib import Path

from pipeline.config import ALLOWED_YOUNIVERSE_FILES, ZENODO_BASE_URL

_CHUNK_BYTES = 1024 * 1024


def md5_file(path: Path) -> str:
    """Compute the lowercase hex MD5 digest of a local file without loading it into memory."""
    digest = hashlib.md5(usedforsecurity=False)
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK_BYTES):
            digest.update(chunk)
    return digest.hexdigest()


def verify_raw_files(
    raw_dir: Path, filenames: list[str] | None = None
) -> dict[str, dict[str, str]]:
    """Verify MD5 checksums of downloaded YouNiverse files against the official manifest."""
    targets = filenames or list(ALLOWED_YOUNIVERSE_FILES)
    results: dict[str, dict[str, str]] = {}

    for name in targets:
        if name not in ALLOWED_YOUNIVERSE_FILES:
            raise ValueError(f"Refusing unexpected dataset file: {name!r}")
        expected = str(ALLOWED_YOUNIVERSE_FILES[name]["md5"])
        file_path = raw_dir / name
        if not file_path.is_file():
            results[name] = {"status": "missing", "expected_md5": expected, "actual_md5": ""}
            continue
        actual = md5_file(file_path)
        status = "ok" if actual == expected else "mismatch"
        results[name] = {"status": status, "expected_md5": expected, "actual_md5": actual}

    return results


def download_youniverse(
    raw_dir: Path,
    filenames: list[str] | None = None,
    verify_only: bool = False,
) -> dict[str, dict[str, str]]:
    """Download the allowed YouNiverse tables (resuming disabled if mismatched) and check MD5."""
    targets = filenames or list(ALLOWED_YOUNIVERSE_FILES)
    for name in targets:
        if name not in ALLOWED_YOUNIVERSE_FILES:
            raise ValueError(
                f"Only the 3 allowed YouNiverse tables may be downloaded, got {name!r}."
            )

    if not verify_only:
        raw_dir.mkdir(parents=True, exist_ok=True)
        for name in targets:
            dest = raw_dir / name
            expected = str(ALLOWED_YOUNIVERSE_FILES[name]["md5"])
            if dest.is_file() and md5_file(dest) == expected:
                print(f"[skip] {name} already verified ({expected})")
                continue
            url = f"{ZENODO_BASE_URL}/{name}?download=1"
            print(f"[download] {name} from {url}")
            with urllib.request.urlopen(url, timeout=60) as resp, dest.open("wb") as out:
                while chunk := resp.read(_CHUNK_BYTES):
                    out.write(chunk)

    results = verify_raw_files(raw_dir, targets)
    failures = {k: v for k, v in results.items() if v["status"] != "ok"}
    if failures:
        details = ", ".join(f"{k}:{v['status']}" for k, v in failures.items())
        raise RuntimeError(f"YouNiverse checksum verification failed: {details}")
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Download and verify YouNiverse raw files.")
    parser.add_argument("--raw-dir", type=Path, required=True, help="Scratch folder outside Git.")
    parser.add_argument("--verify-only", action="store_true", help="Only check MD5 digests.")
    args = parser.parse_args(argv)

    results = download_youniverse(args.raw_dir, verify_only=args.verify_only)
    for name, info in results.items():
        print(f"[ok] {name} md5={info['actual_md5']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
