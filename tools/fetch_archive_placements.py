#!/usr/bin/env python3
"""Verify BasePaint placement counts from historical Base state."""

from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import re

from fetch_archive import ASSETS, CONTRACT, RPC, RPC_WORKERS, basepaint_epoch, call, fetch_placements, rpc


LEDGER = ASSETS / "archive" / "placements.json"
SEED = ASSETS / "canvas_sources.json"
TODAY = "0xb74e452b"
CANVASES = "0xd9d197a6"
METHOD = (
    "Read BasePaint canvases(day).totalContributions at the last finalized Base block "
    "strictly before the day closed. Verify both adjacent block timestamps and today() "
    "at the earlier block. Historical reads use state before artists could withdraw."
)


def block(tag):
    result, = rpc(("eth_getBlockByNumber", [tag, False]))
    if not result:
        raise ValueError(f"Base did not return block {tag}")
    height = int(result["number"], 16)
    if tag.startswith("0x") and height != int(tag, 16):
        raise ValueError(f"Base returned a different height for block {tag}")
    return height, int(result["timestamp"], 16)


def preclose_block(end, head, genesis, estimate):
    """Find the boundary without assuming fixed block intervals."""
    lower = (0, genesis)
    upper = head
    if not lower[1] < end <= upper[1]:
        raise ValueError("Day close is outside the finalized Base history")

    if lower[0] < estimate < upper[0]:
        sample = block(hex(estimate))
        if sample[1] < end:
            lower = sample
        else:
            upper = sample

    while upper[0] - lower[0] > 1:
        width = upper[0] - lower[0]
        guess = lower[0] + width * (end - lower[1]) // (upper[1] - lower[1])
        margin = max(1, width // 8)
        if not lower[0] + margin <= guess <= upper[0] - margin:
            guess = lower[0] + width // 2
        sample = block(hex(guess))
        if not lower[1] <= sample[1] <= upper[1]:
            raise ValueError("Base block timestamps were not monotone in the search interval")
        if sample[1] < end:
            lower = sample
        else:
            upper = sample
    return lower, upper


def verify_day(day, epoch, head):
    genesis, start, duration = epoch
    end = start + day * duration
    estimate = (end - genesis - 1) // 2

    if 0 <= estimate < head[0]:
        try:
            return fetch_placements(day, epoch)
        except ValueError as error:
            if str(error) != "Historical block does not match the end of this BasePaint day":
                raise

    earlier, later = preclose_block(end, head, genesis, estimate)
    if later[0] != earlier[0] + 1 or not earlier[1] < end <= later[1]:
        raise ValueError("Unable to verify the close with adjacent Base blocks")

    tag = hex(earlier[0])
    current_day, canvas = rpc(call(TODAY, tag), call(f"{CANVASES}{day:064x}", tag))
    if int(current_day, 16) != day or not re.fullmatch(r"0x[0-9a-fA-F]{128}", canvas):
        raise ValueError("Unexpected BasePaint day or canvas state at the verified close")
    placements = int(canvas[2:66], 16)
    if not placements:
        raise ValueError("Published artwork has zero placements at the verified close")
    return {"placements": placements, "placements_base_block": earlier[0]}


def load_ledger(through, epoch):
    if LEDGER.exists():
        ledger = json.loads(LEDGER.read_text())
        if ledger["schema_version"] != 1 or ledger["contract"] != CONTRACT:
            raise ValueError("Existing placements ledger has an unexpected schema or contract")
    else:
        ledger = {
            "schema_version": 1, "source": RPC, "contract": CONTRACT, "method": METHOD,
            "from_day": 1, "through_day": through, "by_day": {}, "unavailable": {},
        }
    ledger["through_day"] = max(through, ledger["through_day"])
    ledger["method"] = METHOD

    genesis, start, duration = epoch
    seed = json.loads(SEED.read_text())
    if seed.get("placement_count_rpc") == RPC:
        for entry in seed["canvases"]:
            day = entry["day"]
            expected = (start + day * duration - genesis - 1) // 2
            placements = entry.get("placements")
            if (1 <= day <= min(through, 100) and type(placements) is int and placements > 0
                    and entry.get("placements_base_block") == expected):
                ledger["by_day"].setdefault(str(day), {
                    "placements": placements, "placements_base_block": expected,
                })
                ledger["unavailable"].pop(str(day), None)
    return ledger


def checkpoint(ledger):
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    for key in ("by_day", "unavailable"):
        ledger[key] = dict(sorted(ledger[key].items(), key=lambda item: int(item[0])))
    temporary = LEDGER.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(ledger, indent=2) + "\n")
    temporary.replace(LEDGER)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--through-day", type=int, required=True, help="latest closed canvas to verify")
    args = parser.parse_args()
    epoch = basepaint_epoch()
    head = block("finalized")
    last_closed = int(rpc(call(TODAY, hex(head[0])))[0], 16) - 1
    if not 1 <= args.through_day <= last_closed:
        parser.error(f"--through-day must be between 1 and finalized Day {last_closed}")

    ledger = load_ledger(args.through_day, epoch)
    ledger["finalized_base_block"] = head[0]
    days = range(1, args.through_day + 1)
    missing = [day for day in days if str(day) not in ledger["by_day"]]
    checkpoint(ledger)
    print(f"{len(days) - len(missing)}/{len(days)} verified; checking {len(missing)} remaining", flush=True)
    executor = ThreadPoolExecutor(max_workers=RPC_WORKERS)
    try:
        tasks = {executor.submit(verify_day, day, epoch, head): day for day in missing}
        for count, future in enumerate(as_completed(tasks), 1):
            day = str(tasks[future])
            try:
                ledger["by_day"][day] = future.result()
                ledger["unavailable"].pop(day, None)
            except (KeyError, OSError, TypeError, ValueError) as error:
                ledger["unavailable"][day] = str(error)[:300]
                print(f"Day {day} unavailable: {error}", flush=True)
            if count % 20 == 0:
                checkpoint(ledger)
                print(f"{count}/{len(missing)} queries completed", flush=True)
    finally:
        executor.shutdown(cancel_futures=True)
        checkpoint(ledger)

    count = sum(str(day) in ledger["by_day"] for day in days)
    print(f"{count}/{len(days)} exact placement totals saved to {LEDGER}", flush=True)
    raise SystemExit(count != len(days))


if __name__ == "__main__":
    main()
