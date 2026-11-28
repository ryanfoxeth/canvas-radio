#!/usr/bin/env python3
"""Fetch the first 100 published BasePaint canvases and their metadata."""

from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor, as_completed
from hashlib import sha256
import json
from pathlib import Path
import re
from struct import unpack
from subprocess import run
from threading import Lock
from time import monotonic, sleep


ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
MANIFEST = ASSETS / "canvas_sources.json"
SITE = "https://basepaint.xyz"
RPC = "https://mainnet.base.org"
CONTRACT = "0xba5e05cb26b78eda3a2f8e3b3814726305dcac83"
FIRST_DAY = 1
LAST_DAY = 100
WORKERS = 6
RPC_WORKERS = 4
RPC_QUERIES_PER_SECOND = 16
rpc_lock = Lock()
next_rpc_start = 0.0


def load_source_manifest():
    if MANIFEST.exists():
        return json.loads(MANIFEST.read_text())
    return {
        "art_credit": "BasePaint and the contributing artists of each canvas",
        "art_license": "CC0-1.0",
        "license_source": f"{SITE}/about",
        "placement_count_method": "Read BasePaint's canvases(day) totalContributions from historical Base Mainnet state.",
        "placement_count_contract": f"https://basescan.org/address/{CONTRACT}#readContract",
        "canvases": [],
    }


def fetch(url, request=None):
    arguments = [
        "curl", "--fail", "--silent", "--show-error", "--location", "--http1.1", "--max-time", "12",
        "--retry", "2", "--retry-all-errors", "--retry-max-time", "25", "--max-filesize", "1048576",
    ]
    if request is not None:
        arguments.extend(["--header", "Content-Type: application/json", "--data", json.dumps(request)])
    result = run(
        [*arguments, url],
        capture_output=True,
    )
    if result.returncode:
        raise ValueError(f"{url}: {result.stderr.decode(errors='replace').strip()}")
    return result.stdout


def rpc(*queries):
    global next_rpc_start
    request = [
        {"jsonrpc": "2.0", "id": i, "method": method, "params": params}
        for i, (method, params) in enumerate(queries)
    ]
    for attempt in range(4):
        with rpc_lock:
            delay = next_rpc_start - monotonic()
            if delay > 0:
                sleep(delay)
            next_rpc_start = monotonic() + len(request) / RPC_QUERIES_PER_SECOND

        responses = json.loads(fetch(RPC, request))
        if not isinstance(responses, list):
            raise ValueError(f"Unexpected RPC result: {responses}")
        if not any(response.get("error", {}).get("code") == -32007 for response in responses):
            break
        sleep(1 + attempt)

    indexed = {response["id"]: response for response in responses}
    for query in request:
        response = indexed.get(query["id"], {})
        if "result" not in response:
            raise ValueError(f"{query['method']}: {response.get('error', 'missing RPC response')}")
    return [indexed[item["id"]]["result"] for item in request]


def call(data, block="latest"):
    return "eth_call", [{"to": CONTRACT, "data": data}, block]


def basepaint_epoch():
    chain, genesis, start, duration = rpc(
        ("eth_chainId", []),
        ("eth_getBlockByNumber", ["0x0", False]),
        call("0xf21f537d"),  # startedAt()
        call("0x4ff0876a"),  # epochDuration()
    )
    if int(chain, 16) != 8453 or int(duration, 16) != 86400:
        raise ValueError("Unexpected chain or BasePaint epoch duration")
    return int(genesis["timestamp"], 16), int(start, 16), int(duration, 16)


def fetch_placements(day, epoch):
    genesis_time, archived_start, window = epoch
    end = archived_start + day * window
    # Locate the pre-close block in the original two-second block era.
    # Read both boundaries and today() to verify the candidate before using it.
    before = (end - genesis_time - 1) // 2
    after = before + 1
    last, next_block, current_day, canvas = rpc(
        ("eth_getBlockByNumber", [hex(before), False]),
        ("eth_getBlockByNumber", [hex(after), False]),
        call("0xb74e452b", hex(before)),  # today()
        call(f"0xd9d197a6{day:064x}", hex(before)),  # canvases(uint256)
    )
    last_timestamp = int(last["timestamp"], 16)
    next_timestamp = int(next_block["timestamp"], 16)
    if not last_timestamp < end <= next_timestamp or int(current_day, 16) != day:
        raise ValueError("Historical block does not match the end of this BasePaint day")
    if not re.fullmatch(r"0x[0-9a-fA-F]{128}", canvas):
        raise ValueError("Unexpected BasePaint canvas state shape")
    placements = int(canvas[2:66], 16)
    if placements == 0:
        raise ValueError("Published artwork has zero placements in the retrieved state")
    return {"placements": placements, "placements_base_block": before}


def png_dimensions(data):
    if len(data) < 33 or data[:16] != b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR":
        raise ValueError("Expected a PNG with an IHDR header")
    if data[-12:] != b"\0\0\0\0IEND\xaeB`\x82":
        raise ValueError("PNG is missing its complete IEND marker")
    return list(unpack(">II", data[16:24]))


def fetch_day(day):
    metadata_url = f"{SITE}/api/art/{day}"
    theme_url = f"{SITE}/api/theme/{day}"
    image_url = f"{SITE}/api/art/image?day={day}&scale=1&v=3&format=png"
    metadata = json.loads(fetch(metadata_url))
    theme = json.loads(fetch(theme_url))
    traits = {item["trait_type"]: item["value"] for item in metadata["attributes"]}
    if int(metadata["tokenId"]) != day or int(traits["Day"]) != day:
        raise ValueError("The returned token does not match the requested day")
    if theme["theme"] != traits["Theme"]:
        raise ValueError("The official theme and token titles disagree")
    if theme["palette"] != traits["Palette"].split():
        raise ValueError("The official theme and token palettes disagree")
    if not all(re.fullmatch(r"#[0-9a-fA-F]{6}", color) for color in theme["palette"]):
        raise ValueError("Unrecognized official palette encoding")

    data = fetch(image_url)
    dimensions = png_dimensions(data)
    if dimensions != [int(theme["size"])] * 2 or dimensions != [int(traits["Canvas Size"])] * 2:
        raise ValueError("The official image dimensions disagree with the metadata")
    checksum = sha256(data).hexdigest()
    local_image = f"basepaint/{day}.png"
    path = ASSETS / local_image
    if path.exists():
        if sha256(path.read_bytes()).hexdigest() != checksum:
            raise ValueError(f"Preserved differing existing file at {path}")
    else:
        with path.open("xb") as target:
            target.write(data)

    return {
        "day": day,
        "title": theme["theme"],
        "theme_proposer": theme.get("proposer"),
        "subject": traits.get("Subject"),
        "artists": traits.get("Contributor Count"),
        "artists_source": metadata_url,
        "placements": None,
        "minted": traits.get("Print Run"),
        "minted_source": metadata_url,
        "palette_hex": theme["palette"],
        "palette_source": theme_url,
        "page": f"{SITE}/canvas/{day}",
        "image_url": image_url,
        "local_image": local_image,
        "dimensions": dimensions,
        "source_sha256": checksum,
    }


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--placements-only", action="store_true", help="verify missing placement counts in the current catalog")
    parser.add_argument("--art-only", action="store_true", help="retrieve the archive without querying placement counts")
    options = parser.parse_args()
    if options.placements_only and options.art_only:
        parser.error("Choose either --placements-only or --art-only")

    source = load_source_manifest()
    (ASSETS / "basepaint").mkdir(exist_ok=True)
    original_entries = source.get("prototype_canvases")
    if original_entries is None:
        original_entries = [entry for entry in source["canvases"] if entry["day"] > LAST_DAY]

    days = range(FIRST_DAY, LAST_DAY + 1)
    records = {entry["day"]: entry for entry in source["canvases"]}
    if options.placements_only:
        if records.keys() != set(days):
            raise SystemExit("The full archive must exist before --placements-only")
    else:
        downloaded = {}
        failures = []
        with ThreadPoolExecutor(max_workers=WORKERS) as executor:
            tasks = {executor.submit(fetch_day, day): day for day in days}
            for future in as_completed(tasks):
                day = tasks[future]
                try:
                    entry = future.result()
                    existing = records.get(day, {})
                    if existing.get("placements_base_block") is not None:
                        entry["placements_base_block"] = existing["placements_base_block"]
                        entry["placements"] = existing["placements"]
                    downloaded[day] = entry
                except (ValueError, KeyError) as error:
                    failures.append(f"Day {day}: {error}")
                if (len(downloaded) + len(failures)) % 10 == 0:
                    print(f"{len(downloaded)} canvases verified, {len(failures)} issues", flush=True)
        if failures:
            raise SystemExit("\n".join(failures))
        records = downloaded

    if not options.art_only:
        missing = [day for day in days if records[day]["placements"] is None]
        if missing:
            epoch = basepaint_epoch()
            with ThreadPoolExecutor(max_workers=RPC_WORKERS) as executor:
                tasks = {executor.submit(fetch_placements, day, epoch): day for day in missing}
                for done, future in enumerate(as_completed(tasks), 1):
                    day = tasks[future]
                    try:
                        records[day].update(future.result())
                    except (ValueError, KeyError, TypeError) as error:
                        print(f"Day {day} placements unavailable: {error}", flush=True)
                    if done % 10 == 0 or done == len(tasks):
                        print(f"{done}/{len(tasks)} placement queries completed", flush=True)

    source["placement_count_method"] = (
        "Read BasePaint's canvases(day) totalContributions from historical Base Mainnet state at the listed "
        "block. For days 1–100, both adjacent block timestamps and today() verify the last pre-close block, "
        "before artists could withdraw. A null value indicates an unavailable count."
    )
    source["placement_count_rpc"] = RPC
    source["archive_selection"] = {
        "first_day": FIRST_DAY,
        "last_day": LAST_DAY,
        "first_published_canvas": f"{SITE}/canvas/1",
        "first_newsletter": "https://buttondown.com/basepaint/archive/basepaint-day-1-on-chain-summer/",
    }
    source["prototype_canvases"] = original_entries
    source["canvases"] = [records[day] for day in days]
    staged_manifest = MANIFEST.with_suffix(".json.tmp")
    staged_manifest.write_text(json.dumps(source, indent=2, ensure_ascii=False) + "\n")
    staged_manifest.replace(MANIFEST)


if __name__ == "__main__":
    main()
