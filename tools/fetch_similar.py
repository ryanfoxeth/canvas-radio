#!/usr/bin/env python3
"""Snapshot BasePaint's published Similar Canvases for the local archive."""

from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from fetch_archive import MANIFEST, SITE, WORKERS, fetch


SOURCE = f"{SITE}/canvas/{{day}}"


class CanvasPage(HTMLParser):
    def __init__(self):
        super().__init__()
        self.section_depth = 0
        self.next_script = False
        self.next_data = []
        self.links = []

    def handle_starttag(self, tag, attributes):
        attributes = dict(attributes)
        if tag == "script" and attributes.get("id") == "__NEXT_DATA__":
            self.next_script = True
        elif tag == "section":
            if self.section_depth or attributes.get("aria-labelledby") == "similar-canvases-heading":
                self.section_depth += 1
        elif tag == "a" and self.section_depth:
            self.links.append(attributes.get("href", ""))

    def handle_data(self, data):
        if self.next_script:
            self.next_data.append(data)

    def handle_endtag(self, tag):
        if tag == "script":
            self.next_script = False
        elif tag == "section" and self.section_depth:
            self.section_depth -= 1


def linked_day(href):
    url = urlsplit(href)
    matched = re.fullmatch(r"/canvas/([1-9]\d*)", url.path)
    if not matched or url.netloc not in ("", "basepaint.xyz"):
        raise ValueError(f"Unexpected Similar Canvases link {href!r}")
    return int(matched[1])


def fetch_similar(entry):
    day = entry["day"]
    page = CanvasPage()
    page.feed(fetch(SOURCE.format(day=day)).decode("utf-8"))
    page.close()
    props = json.loads("".join(page.next_data))["props"]["pageProps"]
    data = props["data"]
    if props["day"] != day or data["theme"] != entry["title"]:
        raise ValueError("The official canvas page does not match the local day and title")

    # An explicit empty array is a published result. A missing list, page, or
    # hydration payload fails the refresh and preserves the existing snapshot.
    ranked = data["similarCanvases"]
    if not isinstance(ranked, list):
        raise ValueError("Missing the published Similar Canvases list")
    similar = [canvas["day"] for canvas in ranked]
    if any(type(related) is not int or not 1 <= related <= 65535 for related in similar):
        raise ValueError("The recommendation list has an invalid day number")
    if similar != [linked_day(href) for href in page.links]:
        raise ValueError("The rendered Similar Canvases order differs from the page data")
    return similar


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--source-manifest", type=Path, default=MANIFEST,
                        help="full source archive manifest (defaults to assets/canvas_sources.json)")
    parser.add_argument("--output", type=Path,
                        help="snapshot destination (defaults to similar_sources.json alongside the source manifest)")
    args = parser.parse_args()
    snapshot_path = args.output or args.source_manifest.with_name("similar_sources.json")
    if snapshot_path.resolve() == args.source_manifest.resolve():
        parser.error("the snapshot destination must differ from the source manifest")

    entries = json.loads(args.source_manifest.read_text())["canvases"]
    days = [entry["day"] for entry in entries]
    if not days or any(type(day) is not int or not 1 <= day <= 65535 for day in days) or len(days) != len(set(days)):
        parser.error("source canvas days must be unique integers from 1 to 65535")
    entries.sort(key=lambda entry: entry["day"])
    by_day = {}
    failures = []
    with ThreadPoolExecutor(max_workers=WORKERS) as executor:
        tasks = [executor.submit(fetch_similar, entry) for entry in entries]
        for entry, task in zip(entries, tasks):
            day = entry["day"]
            try:
                by_day[str(day)] = task.result()
            except (KeyError, TypeError, ValueError) as error:
                failures.append(f"Day {day}: {error}")
    if failures:
        raise SystemExit("\n".join(failures))

    snapshot = {
        "source": SOURCE,
        "verified_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "method": "Read the published Similar Canvases list from each canvas page and verify it matches the visible link order.",
        "by_day": by_day,
    }
    snapshot_path.parent.mkdir(parents=True, exist_ok=True)
    staged = snapshot_path.with_suffix(f"{snapshot_path.suffix}.tmp")
    staged.write_text(json.dumps(snapshot, indent=2) + "\n")
    staged.replace(snapshot_path)
    print(f"Verified Similar Canvases for {len(by_day)} days and saved {snapshot_path}")


if __name__ == "__main__":
    main()
