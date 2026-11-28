#!/usr/bin/env python3
"""Archive verified BasePaint canvases with their public metadata and links."""

from argparse import ArgumentParser
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from hashlib import sha256
from html import unescape
from pathlib import Path
from subprocess import run
from threading import Lock
from time import monotonic, sleep
from urllib.parse import urlsplit
import json
import re
import zlib

from fetch_archive import ASSETS, SITE, load_source_manifest, png_dimensions
from fetch_similar import CanvasPage, SOURCE, linked_day


DEFAULT_DESTINATION = ASSETS / "archive"
ARCHIVE_CDN = "https://basepaint.net"
PNG_ENDPOINT = SITE + "/api/art/image?day={day}&scale=1&v=3&format=png"
ART_ENDPOINT = SITE + "/api/art/{day}"
THEME_ENDPOINT = SITE + "/api/theme/{day}"
TOKEN_URLS = {"token": ART_ENDPOINT, "theme": THEME_ENDPOINT, "gallery": SOURCE}
COMPONENTS = ("png", "token", "theme", "gallery")
RETRY_STATUSES = {408, 429, 500, 502, 503, 504}


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class RequestError(ValueError):
    def __init__(self, url, status, detail):
        self.status = status
        super().__init__(f"{url}: {detail}")


class Client:
    """Space requests to each public host, including retries."""

    def __init__(self, rate):
        self.interval = 1 / rate
        self.next_request = {}
        self.lock = Lock()

    def fetch(self, url):
        host = urlsplit(url).netloc
        for attempt in range(4):
            with self.lock:
                current = monotonic()
                start = max(current, self.next_request.get(host, current))
                self.next_request[host] = start + self.interval
            sleep(max(0, start - monotonic()))
            result = run([
                "curl", "--silent", "--show-error", "--http1.1", "--location",
                "--connect-timeout", "6", "--max-time", "16", "--max-filesize", "2097152",
                "--write-out", "\n%{http_code}", url,
            ], capture_output=True)
            body, _, suffix = result.stdout.rpartition(b"\n")
            status = int(suffix) if suffix.isdigit() else 0
            if not result.returncode and 200 <= status < 300:
                return body
            detail = result.stderr.decode(errors="replace").strip() or f"HTTP {status}"
            error = RequestError(url, status, detail)
            if status and status not in RETRY_STATUSES:
                raise error
            if attempt < 3:
                sleep(0.4 * (2 ** attempt))
        raise error


def write_bytes(path, contents):
    staging = path.with_name(f".{path.name}.tmp")
    staging.write_bytes(contents)
    staging.replace(path)


def write_json(path, data):
    write_bytes(path, (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode())


def validate_png(data):
    dimensions = png_dimensions(data)
    offset = 8
    found_pixels = False
    while offset + 12 <= len(data):
        length = int.from_bytes(data[offset:offset + 4], "big")
        chunk_end = offset + 8 + length
        if chunk_end + 4 > len(data):
            break
        kind = data[offset + 4:offset + 8]
        checksum = int.from_bytes(data[chunk_end:chunk_end + 4], "big")
        if zlib.crc32(data[offset + 4:chunk_end]) != checksum:
            raise ValueError("PNG chunk checksum mismatch")
        found_pixels |= kind == b"IDAT"
        offset = chunk_end + 4
        if kind == b"IEND" and found_pixels and offset == len(data):
            return dimensions
    raise ValueError("PNG does not have a complete chunk structure")


def token_metadata(day, contents):
    data = json.loads(contents)
    traits = {item["trait_type"]: item["value"] for item in data["attributes"]}
    if int(data["tokenId"]) != day or int(traits["Day"]) != day:
        raise ValueError("Official token metadata identifies a different canvas")
    return traits


def theme_metadata(contents):
    data = json.loads(contents)
    if not data["theme"] or not isinstance(data["palette"], list):
        raise ValueError("Invalid official theme or palette")
    return data


def gallery_metadata(day, raw):
    html = raw.decode("utf-8")
    page = CanvasPage()
    page.feed(html)
    page.close()
    props = json.loads("".join(page.next_data))["props"]["pageProps"]
    data = props["data"]
    if int(props["day"]) != day or not data["theme"]:
        raise ValueError("Official gallery page identifies a different canvas")

    ranked = data.get("similarCanvases")
    similar_days = None
    visible_links = [linked_day(href) for href in page.links]
    if ranked is not None:
        if not isinstance(ranked, list):
            raise ValueError("The gallery recommendations do not have the expected list format")
        similar_days = [item["day"] for item in ranked]
        if any(type(related) is not int or not 1 <= related <= 65535 for related in similar_days):
            raise ValueError("The gallery has an invalid recommendation identifier")
        if similar_days != visible_links:
            raise ValueError("Rendered gallery recommendations differ from the published page data")
    elif visible_links:
        raise ValueError("Rendered gallery recommendations are absent from the published page data")

    text = unescape(re.sub(r"<!--.*?-->", "", html))
    match = re.search(rf"Day\s+{day}\s*·\s*([A-Za-z]{{3}}\s+\d{{1,2}},\s+\d{{4}})", text)
    calendar_date = datetime.strptime(match[1], "%b %d, %Y").date().isoformat() if match else None
    return {
        "day": day,
        "source": SOURCE.format(day=day),
        "fetched_at": utc_now(),
        "generated_at_ms": props.get("generatedAt"),
        "source_html_sha256": sha256(raw).hexdigest(),
        "visible_archive_date": calendar_date,
        "verified_similar_days": similar_days,
        "data": data,
    }


def read_or_fetch(path, requested, validate, verify_only):
    if path.exists():
        contents = path.read_bytes()
        try:
            return validate(contents)
        except (ValueError, KeyError, TypeError, UnicodeError):
            if verify_only:
                raise
            # An invalid cache record is kept separately so a retry can recover.
            quarantine = path.with_name(f"{path.name}.invalid-{sha256(contents).hexdigest()[:12]}")
            path.replace(quarantine)
    if verify_only:
        raise ValueError("No cached file")
    contents = requested()
    result = validate(contents)
    write_bytes(path, contents)
    return result


def local_gallery(day, contents):
    record = json.loads(contents)
    if record["day"] != day or not record["data"]["theme"]:
        raise ValueError("Cached gallery data identifies a different canvas")
    return record


def latest_completed(client):
    page = CanvasPage()
    page.feed(client.fetch(SITE + "/").decode("utf-8"))
    page.close()
    props = json.loads("".join(page.next_data))["props"]["pageProps"]
    candidates = sorted(map(int, props["themeNames"]), reverse=True)
    checked = []
    for day in candidates:
        url = ART_ENDPOINT.format(day=day)
        try:
            token_metadata(day, client.fetch(url))
            checked.append({"day": day, "token_source": url, "http_status": 200})
            return {
                "latest_completed_day": day,
                "homepage": SITE + "/",
                "homepage_generated_at_ms": props.get("generatedAt"),
                "checked_at": utc_now(),
                "candidate_tokens": checked,
            }
        except RequestError as error:
            if error.status not in (400, 404):
                raise
            checked.append({"day": day, "token_source": url, "http_status": error.status})
    raise ValueError("The homepage did not identify a completed canvas with official token metadata")


def acquire_day(day, destination, prior, client, verify_only):
    cdn = f"{ARCHIVE_CDN}/v3/{day:04}.png"
    scaled_api = PNG_ENDPOINT.format(day=day)
    image_path = destination / "basepaint" / f"{day}.png"
    sidecar = destination / "basepaint" / f"{day}.source.json"

    def fetch_png():
        original = ASSETS / prior.get("local_image", "missing")
        if original.is_file():
            cached = original.read_bytes()
            if sha256(cached).hexdigest() == prior.get("source_sha256"):
                validate_png(cached)
                write_json(sidecar, {"url": prior.get("image_url", scaled_api)})
                return cached
        for url in (cdn, scaled_api):
            try:
                data = client.fetch(url)
                validate_png(data)
                write_json(sidecar, {"url": url})
                return data
            except ValueError:
                if url == scaled_api:
                    raise

    def fetch_gallery():
        raw = client.fetch(SOURCE.format(day=day))
        return (json.dumps(gallery_metadata(day, raw), ensure_ascii=False, indent=2) + "\n").encode()

    tasks = {
        "png": (image_path, fetch_png, validate_png),
        "token": (
            destination / "token" / f"{day}.json",
            lambda: client.fetch(ART_ENDPOINT.format(day=day)),
            lambda raw: token_metadata(day, raw),
        ),
        "theme": (
            destination / "theme" / f"{day}.json",
            lambda: client.fetch(THEME_ENDPOINT.format(day=day)),
            theme_metadata,
        ),
        "gallery": (destination / "gallery" / f"{day}.json", fetch_gallery, lambda raw: local_gallery(day, raw)),
    }
    found, errors = {}, {}
    for kind, (path, fetcher, validate) in tasks.items():
        try:
            found[kind] = read_or_fetch(path, fetcher, validate, verify_only)
        except (OSError, ValueError, KeyError, TypeError, UnicodeError) as error:
            errors[kind] = str(error)
    if errors:
        return day, found, errors, None

    dimensions, traits, theme, gallery = (found[kind] for kind in COMPONENTS)
    data, stats = gallery["data"], gallery["data"].get("canvas") or {}
    differences = []
    for name, stated_size in (("token", traits.get("Canvas Size")), ("theme", theme.get("size"))):
        if stated_size is not None and dimensions != [int(stated_size)] * 2:
            differences.append(f"{name} dimensions differ from the native image")
    if any(other != theme["theme"] for other in (data["theme"], traits.get("Theme"))):
        differences.append("official title fields differ")
    token_palette = traits.get("Palette")
    if token_palette is not None and token_palette.split() != theme["palette"]:
        differences.append("official palette fields differ")
    token_date = None
    if traits.get("Mint Date") is not None:
        token_date = datetime.fromtimestamp(int(traits["Mint Date"]), timezone.utc).date().isoformat()
    archive_date = gallery.get("visible_archive_date")
    for name, token_value, gallery_value in (
        ("artist totals", traits.get("Contributor Count"), stats.get("totalArtists")),
        ("mint totals", traits.get("Print Run"), stats.get("totalMints")),
        ("subjects", traits.get("Subject"), data.get("subject")),
        ("calendar dates", token_date, archive_date),
    ):
        if token_value is not None and gallery_value is not None and token_value != gallery_value:
            differences.append(f"token and gallery {name} differ")
    date_source = gallery["source"] if archive_date else None
    if archive_date is None and token_date is not None:
        archive_date = token_date
        date_source = ART_ENDPOINT.format(day=day)
    has_final_mints = traits.get("Print Run") is not None
    image_url = json.loads(sidecar.read_text())["url"] if sidecar.exists() else cdn
    entry = {
        "day": day,
        "title": theme["theme"],
        "theme_proposer": theme.get("proposer") or data.get("proposer") or traits.get("Proposer"),
        "subject": data.get("subject") or traits.get("Subject"),
        "description": data.get("description"),
        "trivia": data.get("story"),
        "archive_date": archive_date,
        "archive_date_source": date_source,
        "artists": stats.get("totalArtists", traits.get("Contributor Count")),
        "artists_source": gallery["source"] if "totalArtists" in stats else ART_ENDPOINT.format(day=day),
        "placements": prior.get("placements"),
        "minted": traits["Print Run"] if has_final_mints else stats.get("totalMints"),
        "minted_final": has_final_mints,
        "minted_source": ART_ENDPOINT.format(day=day) if has_final_mints else gallery["source"],
        "gallery_retrieved_at": gallery["fetched_at"],
        "artists_earned_wei": stats.get("totalEarned"),
        "palette_hex": theme["palette"],
        "palette_source": THEME_ENDPOINT.format(day=day),
        "page": gallery["source"],
        "image_url": image_url,
        "local_image": f"basepaint/{day}.png",
        "dimensions": dimensions,
        "source_sha256": sha256(image_path.read_bytes()).hexdigest(),
        "token_record": f"token/{day}.json",
        "theme_record": f"theme/{day}.json",
        "gallery_record": f"gallery/{day}.json",
    }
    if prior.get("placements_base_block") is not None:
        entry["placements_base_block"] = prior["placements_base_block"]
    if differences:
        entry["source_disagreements"] = differences
    return day, found, {}, entry


def merge_placements(destination, entries):
    path = destination / "placements.json"
    if not path.is_file():
        return None
    snapshot = json.loads(path.read_text())
    by_day = snapshot["by_day"]
    for entry in entries:
        day = str(entry["day"])
        record = by_day.get(day)
        if record is None:
            continue
        placements, block = (record[key] for key in ("placements", "placements_base_block"))
        if any(type(value) is not int or value <= 0 for value in (placements, block)):
            raise ValueError(f"Invalid historical placement data for day {day}")
        original = (entry["placements"], entry.get("placements_base_block"))
        if original[0] is not None and original != (placements, block):
            entry.setdefault("source_disagreements", []).append("historical placements differ from the curated archive")
            continue
        entry.update(placements=placements, placements_base_block=block, placements_source="placements.json")
    return {key: snapshot.get(key) for key in ("source", "contract", "method")}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path, default=DEFAULT_DESTINATION)
    parser.add_argument("--through", type=int, help="inclusive completed day; default reads today's publisher homepage")
    parser.add_argument("--workers", type=int, default=10)
    parser.add_argument("--rate", type=float, default=15, help="maximum request starts per second, per official host")
    parser.add_argument("--index-only", "--verify-only", dest="verify_only", action="store_true",
                        help="validate local files and regenerate indexes without network")
    args = parser.parse_args()
    destination = args.destination.resolve()
    if destination == ASSETS.resolve():
        parser.error("the archival destination must differ from the existing first-100 assets directory")
    if not 1 <= args.workers <= 24 or not 0.1 <= args.rate <= 20:
        parser.error("workers must be 1–24 and request starts per second per host must be 0.1–20")

    client = Client(args.rate)
    last_day = args.through
    boundary_path = destination / "boundary.json"
    boundary = None
    if args.verify_only:
        if last_day is None:
            try:
                last_day = json.loads((destination / "coverage.json").read_text())["range"]["through"]
            except (OSError, ValueError, TypeError, KeyError):
                parser.error("--index-only needs --through when the archive has no usable coverage report")
        if boundary_path.exists():
            boundary = json.loads(boundary_path.read_text())
    else:
        boundary = latest_completed(client)
        if last_day is None:
            last_day = boundary["latest_completed_day"]
        elif last_day > boundary["latest_completed_day"]:
            parser.error(f"official token metadata is published through Day {boundary['latest_completed_day']}")
    if type(last_day) is not int or not 1 <= last_day <= 65535:
        parser.error("the inclusive last day must be an integer from 1 to 65535")
    for name in ("basepaint", "token", "theme", "gallery"):
        (destination / name).mkdir(parents=True, exist_ok=True)
    if boundary is not None and not args.verify_only:
        write_json(boundary_path, boundary)
    original = load_source_manifest()
    prior = {item["day"]: item for item in original["canvases"]}
    print(f"Archiving Days 1–{last_day} in {destination}", flush=True)

    coverage = Counter()
    by_day = {}
    entries = []
    failures = {}
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        tasks = {
            pool.submit(acquire_day, day, destination, prior.get(day, {}), client, args.verify_only): day
            for day in range(1, last_day + 1)
        }
        for completed, task in enumerate(as_completed(tasks), 1):
            day = tasks[task]
            try:
                _, records, errors, entry = task.result()
            except (OSError, ValueError, KeyError, TypeError) as error:
                records, errors, entry = {}, {"assembly": str(error)}, None
            coverage.update(records.keys())
            if errors:
                failures[str(day)] = errors
            if entry is not None:
                entries.append(entry)
                related = records["gallery"]["verified_similar_days"]
                if related is not None:
                    by_day[str(day)] = related
            if completed % 50 == 0 or completed == last_day:
                print(f"{completed}/{last_day} checked, {len(entries)} complete, {len(failures)} with gaps", flush=True)

    retrieved_at = utc_now()
    entries.sort(key=lambda entry: entry["day"])
    placement_source = merge_placements(destination, entries)
    verified_immediately = 0
    for entry in entries:
        if entry["day"] != verified_immediately + 1:
            break
        verified_immediately = entry["day"]
    report = {
        "range": {"from": 1, "through": last_day},
        "publisher_boundary": boundary,
        "verified_at": retrieved_at,
        "complete_records": len(entries),
        "last_contiguous_complete_day": verified_immediately,
        "components": {key: coverage[key] for key in COMPONENTS},
        "verified_similar_days": len(by_day),
        "descriptions": sum(bool(entry["description"]) for entry in entries),
        "trivia": sum(bool(entry["trivia"]) for entry in entries),
        "subjects": sum(bool(entry["subject"]) for entry in entries),
        "dated": sum(bool(entry["archive_date"]) for entry in entries),
        "artist_totals": sum(entry["artists"] is not None for entry in entries),
        "mint_totals": sum(entry["minted"] is not None for entry in entries),
        "placement_counts": sum(entry["placements"] is not None for entry in entries),
        "official_source_differences": sum("source_disagreements" in entry for entry in entries),
        "nonfinal_mint_counts": [entry["day"] for entry in entries if not entry["minted_final"]],
        "failures": {str(day): failures[str(day)] for day in sorted(map(int, failures))},
    }
    write_json(destination / "canvas_sources.json", {
        "art_credit": "BasePaint and the contributing artists of each canvas",
        "art_license": original["art_license"],
        "license_source": original["license_source"],
        "metadata_verified_at": retrieved_at,
        "placement_count_method": (placement_source or {}).get("method") or original["placement_count_method"],
        "placement_count_contract": original["placement_count_contract"],
        **({"placement_count_snapshot": {"file": "placements.json", **placement_source}}
           if placement_source is not None else {}),
        "archive_coverage": "coverage.json",
        "canvases": entries,
    })
    write_json(destination / "similar_sources.json", {
        "source": SOURCE,
        "verified_at": retrieved_at,
        "method": "Published Similar Canvases data verified against the visible link order on each gallery page.",
        "by_day": {str(day): by_day[str(day)] for day in sorted(map(int, by_day))},
    })
    write_json(destination / "coverage.json", report)
    if failures:
        raise SystemExit(f"{len(failures)} incomplete archive days; see {destination / 'coverage.json'} and rerun to resume")


if __name__ == "__main__":
    main()
