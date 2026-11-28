#!/usr/bin/env python3
"""Fetch the exact artwork and optional replays for a Canvas Radio edition."""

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
        records.append((target, url, digest, 2 * 1024 * 1024))
    if not records:
        raise ValueError("The collection has no images")
    return records


def replay_records(snapshot):
    root = snapshot.resolve().parent
    paths = set()
    records = []
    for clip in json.loads(snapshot.read_text(encoding="utf-8"))["clips"]:
        local = Path(clip["file"])
        target = (root / local).resolve()
        day = clip["day"]
        url = clip["source_url"]
        digest = clip["source_sha256"]
        if local.is_absolute() or root not in target.parents or target in paths or local.suffix != ".mp4":
            raise ValueError(f"Invalid or repeated replay path: {local}")
        if (type(day) is not int or not 1 <= day <= 65535
                or url != f"https://basepaint.net/animations/{day:04d}.mp4"
                or not re.fullmatch(r"[a-f0-9]{64}", digest)):
            raise ValueError(f"Invalid BasePaint replay URL or SHA-256 for {local}")
        paths.add(target)
        records.append((target, url, digest, 16 * 1024 * 1024))
    if not records:
        raise ValueError("The replay snapshot has no clips")
    return records


def fetch_asset(record):
    target, url, expected, size_limit = record
    if target.is_file() and sha256(target.read_bytes()).hexdigest() == expected:
        return False

    result = run([
        "curl", "--fail", "--silent", "--show-error", "--location", "--http1.1",
        "--proto", "=https", "--proto-redir", "=https", "--connect-timeout", "8",
        "--max-time", "20", "--max-filesize", str(size_limit), "--retry", "2", url,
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
        return fetch_asset(record), None
    except (OSError, ValueError) as error:
        return False, f"{record[0].name}: {error}"


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path, help="pinned source manifest listing HTTPS URLs and SHA-256 hashes")
    parser.add_argument("--attract-snapshot", type=Path, help="also fetch the pinned BasePaint replay clips")
    args = parser.parse_args()
    try:
        records = image_records(args.manifest)
        if args.attract_snapshot:
            records.extend(replay_records(args.attract_snapshot))
    except (OSError, ValueError, AttributeError, KeyError, TypeError) as error:
        parser.error(str(error))

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(checked_fetch, records))
    failures = [error for _, error in results if error is not None]
    if failures:
        parser.exit(1, "\n".join(failures) + "\n")
    downloaded = sum(fetched for fetched, _ in results)
    print(f"Verified {len(records)} assets ({downloaded} downloaded).")


if __name__ == "__main__":
    main()
