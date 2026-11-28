#!/usr/bin/env python3
"""Fetch the exact artwork listed in a Canvas Radio collection manifest."""

from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from subprocess import run
from tempfile import NamedTemporaryFile
import json
import re


def image_records(manifest):
    root = manifest.resolve().parent
    paths = set()
    records = []
    for canvas in json.loads(manifest.read_text(encoding="utf-8"))["canvases"]:
        local = Path(canvas["local_image"])
        target = (root / local).resolve()
        url = canvas["image_url"]
        digest = canvas["source_sha256"]
        if local.is_absolute() or root not in target.parents or target in paths:
            raise ValueError(f"Invalid or repeated image path: {local}")
        if not url.startswith("https://") or not re.fullmatch(r"[a-f0-9]{64}", digest):
            raise ValueError(f"Invalid download URL or SHA-256 for {local}")
        paths.add(target)
        records.append((target, url, digest))
    if not records:
        raise ValueError("The collection has no images")
    return records


def fetch_image(record):
    target, url, expected = record
    if target.is_file() and sha256(target.read_bytes()).hexdigest() == expected:
        return False

    result = run([
        "curl", "--fail", "--silent", "--show-error", "--location", "--http1.1",
        "--proto", "=https", "--proto-redir", "=https", "--connect-timeout", "8",
        "--max-time", "20", "--max-filesize", "2097152", "--retry", "2", url,
    ], capture_output=True, check=False)
    if result.returncode:
        raise ValueError(result.stderr.decode(errors="replace").strip() or f"curl exited {result.returncode}")
    actual = sha256(result.stdout).hexdigest()
    if actual != expected:
        raise ValueError(f"SHA-256 mismatch (expected {expected}, received {actual})")

    target.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=target.parent, prefix=".canvas-radio-", delete=False) as staging:
        staged_path = Path(staging.name)
        try:
            staging.write(result.stdout)
            staging.close()
            staged_path.replace(target)
        finally:
            staged_path.unlink(missing_ok=True)
    return True


def checked_fetch(record):
    try:
        return fetch_image(record), None
    except (OSError, ValueError) as error:
        return False, f"{record[0].name}: {error}"


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path, help="pinned source manifest listing HTTPS URLs and SHA-256 hashes")
    args = parser.parse_args()
    try:
        records = image_records(args.manifest)
    except (OSError, ValueError, AttributeError, KeyError, TypeError) as error:
        parser.error(str(error))

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(checked_fetch, records))
    failures = [error for _, error in results if error is not None]
    if failures:
        parser.exit(1, "\n".join(failures) + "\n")
    downloaded = sum(fetched for fetched, _ in results)
    print(f"Verified {len(records)} images ({downloaded} downloaded).")


if __name__ == "__main__":
    main()
