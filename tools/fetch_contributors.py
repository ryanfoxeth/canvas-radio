#!/usr/bin/env python3
"""Collect ranked painting totals and public names for a selected BasePaint collection."""

from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from subprocess import run
from tempfile import NamedTemporaryFile
from time import sleep
import json
import re

from fetch_full_archive import Client, RequestError
from fetch_similar import CanvasPage


SOURCE = "https://graphql.basepaint.xyz/"
PROFILE_SOURCE = "https://basepaint.xyz/@{address}"
METRIC = "Total pixels placed by each painting wallet, including later-overwritten pixels."
ADDRESS = re.compile(r"0x[0-9a-f]{40}")
DAY_BATCH = 8
PAGE_SIZE = 500
PROFILE_CHECKPOINT = 64


def manifest_days(path, requested):
    manifest = json.loads(path.read_text(encoding="utf-8"))
    result = {}
    for entry in manifest["canvases"]:
        day = entry["day"]
        if type(day) is not int or not 1 <= day <= 65535 or day in result:
            raise ValueError(f"Invalid or repeated day: {day!r}")
        result[day] = (entry.get("artists"), entry.get("placements"))
    if not result or set(requested) - result.keys():
        raise ValueError("Select one or more days in the collection manifest")
    selected = {day: result[day] for day in sorted(set(requested) or result.keys())}
    for day, totals in selected.items():
        if any(type(total) is not int or total <= 0 for total in totals):
            raise ValueError(f"Day {day} needs verified artist and placement totals in the manifest")
    return selected


def request_graphql(query):
    command = [
        "curl", "--fail-with-body", "--silent", "--show-error", "--http1.1",
        "--proto", "=https", "--connect-timeout", "8", "--max-time", "25",
        "--max-filesize", "2097152", "--retry", "2", "--retry-max-time", "45",
        "--header", "Content-Type: application/json", "--data-binary", "@-", SOURCE,
    ]
    result = run(command, input=json.dumps({"query": query}).encode(), capture_output=True)
    if result.returncode:
        raise ValueError(result.stderr.decode(errors="replace").strip() or f"curl exited {result.returncode}")
    payload = json.loads(result.stdout)
    if payload.get("errors") or not isinstance(payload.get("data"), dict):
        raise ValueError(f"BasePaint GraphQL could not return contributor data: {payload.get('errors')!r}")
    return payload["data"]


def validate_contributions(day, contributions, expected):
    if not isinstance(contributions, dict) or any(
        not ADDRESS.fullmatch(address) or type(placements) is not int or placements <= 0
        for address, placements in contributions.items()
    ):
        raise ValueError(f"Day {day} contains invalid contributor rows")
    found = len(contributions), sum(contributions.values())
    if found != expected:
        raise ValueError(f"Day {day} has {found[0]} artists and {found[1]} placements, expected {expected}")


def fetch_contributions(days):
    counts = {day: {} for day in days}
    pages = {day: None for day in days}
    while pages:
        batch = []
        for day, cursor in pages.items():
            page = f"limit: {PAGE_SIZE}, orderBy: \"accountId\", orderDirection: \"asc\""
            if cursor is not None:
                page += f", after: {json.dumps(cursor)}"
            batch.append(f"day{day}: canvas(id: {day}) {{ id totalArtists pixelsCount contributions({page}) "
                         "{ totalCount items { accountId pixelsCount } pageInfo { hasNextPage endCursor } } }")
        response = request_graphql("query { " + " ".join(batch) + " }")
        for day, cursor in tuple(pages.items()):
            canvas = response.get(f"day{day}")
            if not canvas or canvas["id"] != day:
                raise ValueError(f"BasePaint GraphQL did not return Day {day}")
            page = canvas["contributions"]
            artists, placements = days[day]
            if (canvas["totalArtists"], canvas["pixelsCount"], page["totalCount"]) != (
                artists, placements, artists
            ):
                raise ValueError(f"Day {day} totals from BasePaint GraphQL differ from the collection manifest")
            for row in page["items"]:
                address = row["accountId"].lower()
                pixels = row["pixelsCount"]
                if address in counts[day] or not ADDRESS.fullmatch(address) or type(pixels) is not int or pixels <= 0:
                    raise ValueError(f"Invalid or repeated contributor on Day {day}: {address!r}")
                counts[day][address] = pixels
            next_page = page["pageInfo"]
            if next_page["hasNextPage"]:
                after = next_page["endCursor"]
                if not page["items"] or not isinstance(after, str) or not after or after == cursor:
                    raise ValueError(f"BasePaint GraphQL pagination stalled on Day {day}")
                pages[day] = after
            else:
                validate_contributions(day, counts[day], days[day])
                counts[day] = dict(sorted(counts[day].items(), key=lambda row: (-row[1], row[0])))
                del pages[day]
        if pages:
            sleep(0.2)
    return {str(day): rows for day, rows in counts.items()}


def profile_name(client, address):
    try:
        raw = client.fetch(PROFILE_SOURCE.format(address=address))
    except RequestError as error:
        if error.status == 404:
            return None
        raise
    parser = CanvasPage()
    parser.feed(raw.decode("utf-8"))
    parser.close()
    page = json.loads("".join(parser.next_data))["props"]["pageProps"]
    if page.get("address", "").lower() != address:
        raise ValueError(f"BasePaint profile address did not match {address}")
    name = page.get("name")
    return name.strip() if isinstance(name, str) and name.strip() else None


def write_snapshot(path, days, profiles, checked):
    snapshot = {
        "source": SOURCE,
        "metric": METRIC,
        "profile_source": PROFILE_SOURCE,
        "verified_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "by_day": dict(sorted(days.items(), key=lambda row: int(row[0]))),
        "profiles": dict(sorted(profiles.items())),
        "profiles_checked": sorted(checked),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, encoding="utf-8", mode="w", delete=False) as staging:
        staging_path = Path(staging.name)
        try:
            json.dump(snapshot, staging, ensure_ascii=False, indent=2)
            staging.write("\n")
            staging.close()
            staging_path.replace(path)
        finally:
            staging_path.unlink(missing_ok=True)


def add_profiles(output, days, profiles, checked, limit):
    client = Client(rate=5)
    totals = {}
    best_rank = {}
    for entries in days.values():
        ranked = sorted(entries.items(), key=lambda row: (-row[1], row[0]))
        for rank, (address, pixels) in enumerate(ranked):
            totals[address] = totals.get(address, 0) + pixels
            best_rank[address] = min(best_rank.get(address, rank), rank)
    pending = sorted(totals.keys() - checked, key=lambda address: (best_rank[address], -totals[address], address))
    if limit is not None:
        pending = pending[:limit]
    errors = []
    with ThreadPoolExecutor(max_workers=6) as pool:
        for offset in range(0, len(pending), PROFILE_CHECKPOINT):
            batch = pending[offset:offset + PROFILE_CHECKPOINT]
            tasks = {pool.submit(profile_name, client, address): address for address in batch}
            for task in as_completed(tasks):
                address = tasks[task]
                try:
                    name = task.result()
                except (OSError, ValueError, KeyError, AttributeError) as error:
                    errors.append(f"{address}: {error}")
                    continue
                checked.add(address)
                if name:
                    profiles[address] = name
            write_snapshot(output, days, profiles, checked)
            print(f"Checked {len(checked)}/{len(totals)} public contributor profiles ({len(profiles)} names).",
                  flush=True)
    if errors:
        raise ValueError(f"{len(errors)} profile lookups remain. Rerun to retry. First error: {errors[0]}")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path, help="canvas source manifest with verified artist and placement counts")
    parser.add_argument("--output", type=Path, required=True, help="write or resume the contributors JSON snapshot")
    parser.add_argument("--days", type=int, nargs="+", default=[], help="fetch only these days from the manifest")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--without-profiles", action="store_true", help="verify placements first, then rerun for names")
    modes.add_argument("--profile-limit", type=int, help="check up to this many new public profiles, highest ranks first")
    args = parser.parse_args()
    if args.output.resolve() == args.manifest.resolve():
        parser.error("the snapshot must differ from the collection manifest")
    if args.profile_limit is not None and args.profile_limit <= 0:
        parser.error("--profile-limit must be positive")
    try:
        selected = manifest_days(args.manifest, args.days)
        previous = json.loads(args.output.read_text(encoding="utf-8")) if args.output.is_file() else {}
        if previous and (previous.get("source") != SOURCE or previous.get("metric") != METRIC):
            raise ValueError("The existing snapshot uses a different contribution source or metric")
        days = {day: values for day, values in previous.get("by_day", {}).items() if int(day) in selected}
        for day, contributions in days.items():
            validate_contributions(day, contributions, selected[int(day)])
        remaining = {day: totals for day, totals in selected.items() if str(day) not in days}
        profiles = previous.get("profiles", {})
        checked = set(previous.get("profiles_checked", profiles))
        groups = tuple(remaining)
        for offset in range(0, len(groups), DAY_BATCH):
            days.update(fetch_contributions({day: remaining[day] for day in groups[offset:offset + DAY_BATCH]}))
            write_snapshot(args.output, days, profiles, checked)
            print(f"Verified artist and placement totals for {len(days)}/{len(selected)} canvases.", flush=True)
            if offset + DAY_BATCH < len(groups):
                sleep(0.25)
        addresses = set().union(*(entries.keys() for entries in days.values()))
        profiles = {address: name for address, name in profiles.items() if address in addresses}
        checked.intersection_update(addresses)
        write_snapshot(args.output, days, profiles, checked)
        print(f"Verified {len(days)} canvases and {len(addresses)} unique painting wallets.", flush=True)
        if not args.without_profiles:
            add_profiles(args.output, days, profiles, checked, args.profile_limit)
    except KeyboardInterrupt:
        parser.exit(130, "Stopped. Rerun to resume from the last saved checkpoint.\n")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        parser.exit(1, str(error) + "\n")


if __name__ == "__main__":
    main()
