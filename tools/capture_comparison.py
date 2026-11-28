#!/usr/bin/env python3
"""Playtest the gallery and record its live Game Boy APU output using PyBoy."""

import argparse
from datetime import date, timedelta
import hashlib
import io
import json
import math
from pathlib import Path
import re
import wave

import numpy as np
from PIL import Image, ImageDraw
from pyboy import PyBoy


MANIFEST = Path(__file__).resolve().parents[1] / "assets" / "manifest.json"
MAX_AUDIO_SAMPLES = 3
CANVAS_VIEWPORT = (5, 8, 133, 136)
TITLE_ART_ORIGIN = (5, 24)
FULL_VIEWPORT = (8, 0, 152, 144)
LEFT_GUTTER = (0, 8, 5, 136)
DAY_VIEWPORT = (133, 17, 160, 23)
DAY_GLYPHS = (
    (6, 9, 9, 9, 9, 6), (2, 6, 2, 2, 2, 7), (6, 9, 1, 2, 4, 15),
    (14, 1, 6, 1, 9, 6), (2, 6, 10, 15, 2, 2), (15, 8, 14, 1, 9, 6),
    (6, 8, 14, 9, 9, 6), (15, 1, 2, 4, 4, 4), (6, 9, 6, 9, 9, 6),
    (6, 9, 9, 7, 1, 6),
)
INFO_TILE_MAP = 0x9C00
INFO_GLYPHS = {0: " ", **dict(enumerate("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ", 5)),
               41: "#", 42: ":", 43: "/", 44: "<", 45: ">", 46: "-", 47: ".", 48: "'", 49: ",", 196: "&"}
GALLERY_TITLE_GLYPHS = {**INFO_GLYPHS, 90: "(", 91: ")", 92: "@", 93: "=", 193: "%", 194: "?",
                        195: "!", 197: '"', 198: "+"}
MODE_SYMBOL = "slideshow_active"
GALLERY_MODE_SYMBOL = "gallery_mode"
INDEX_SYMBOL = "gallery_index"
INFO_SYMBOL = "info_active"
PAGE_SYMBOL = "info_page"
OVERLAY_SYMBOL = "overlay"
PLAYLIST_SYMBOL = "playlist_mode"
QUEUE_SYMBOL = "queued_canvas"
QUEUE_BARS_SYMBOL = "queued_bars"
DAY_VALUE_SYMBOL = "day_value"
DAY_CHOICE_SYMBOL = "day_choice"
SCOPE_SUBJECT_SYMBOL = "gallery_subject"
SCOPE_COUNT_SYMBOL = "gallery_scope_count"
DETAIL_SYMBOL = "detail_active"
DETAIL_X_SYMBOL = "detail_x"
DETAIL_Y_SYMBOL = "detail_y"
DETAIL_SCALE_SYMBOL = "detail_scale"
TITLE_SYMBOL = "title_active"
TITLE_SCREEN_SYMBOL = "title_screen"
TITLE_SELECTION_SYMBOL = "title_selection"
TITLE_COVER_COUNT_SYMBOL = "title_cover_count"
MUSIC_ENABLED_SYMBOL = "music_enabled"
PLAYLIST_LENGTH_SYMBOL = "playlist_length"
WIDE_SYMBOL_BYTES = {INDEX_SYMBOL: 2, QUEUE_SYMBOL: 2, QUEUE_BARS_SYMBOL: 2, DAY_VALUE_SYMBOL: 4,
                     DAY_CHOICE_SYMBOL: 2, SCOPE_COUNT_SYMBOL: 2}
MAX_DAY = 65535
FIRST_PAINT_DATE = date(2023, 8, 9)
PAINT_MONTHS = "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split()
PAGE_NAMES = ("Art", "Tune", "Data")
ART_PAGE, TUNE_PAGE, DATA_PAGE = range(len(PAGE_NAMES))
NO_OVERLAY, INFO_OVERLAY, DAY_OVERLAY, PLAYLIST_OVERLAY, BROWSER_OVERLAY, SUBJECT_OVERLAY = range(6)
GALLERY_DEFAULT, GALLERY_TITLE, GALLERY_FULL = range(3)
TITLE_DROP, TITLE_MENU, TITLE_OPTIONS = range(3)
TITLE_MAP = 0x9800
TITLE_FONT_FIRST = 104
TITLE_LABEL_FIRST = TITLE_FONT_FIRST + 51 + 50
TITLE_COVER_ROWS_BY_LABEL = {12: 7, 17: 11}
GALLERY_BROWSE_CHOICES = ("JUMP TO DAY", "BROWSE BY SUBJECT", "ALL CANVASES")
ALL_SUBJECTS = 255
BASEPAINT_GENRES = (
    "Animals", "Art & Masterpieces", "Cities & Travel", "Crypto Culture", "Everyday Life",
    "Fantasy & Myth", "Food & Drink", "Games", "History", "Memes & Pepe", "Nature", "Pop Culture",
    "Retro & Vintage", "Space & Sci-Fi", "Spooky",
)
SUBJECT_LIST_ROWS = 8
SUBJECT_CURSOR = 192
ACTIVE_SUBJECT_DOT = 3
PLAYLIST_CHOICES = ("ORDERED", "SHUFFLE", "SAME SUBJECT", "SIMILAR CANVASES")
ORDERED, SHUFFLE, SAME_SUBJECT, SIMILAR = range(len(PLAYLIST_CHOICES))
PLAYLIST_LENGTHS = (4, 8, 16, 32, 64, 128, 256)
PANEL_BLANK = 52
PANEL_0 = 53
TALL_0 = 164
LCD_CONTROL = 0xFF40
LCD_ENABLE = 0x80
WINDOW_ENABLE = 0x20
TAP_FRAMES = 16
CLOSE_SETTLE_FRAMES = 28
PLAYLIST_FRAME_LIMIT = 1400


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rom", type=Path, help="built .gbc file")
    parser.add_argument("wav", type=Path, help="comparison WAV to write")
    parser.add_argument("--symbols", type=Path, help="matching GBDK .noi or .sym file")
    parser.add_argument("--manifest", type=Path, default=MANIFEST, help="catalog in cartridge order")
    parser.add_argument("--first-100", action="store_true", help="require exact source art hashes and days 1 to 100")
    parser.add_argument("--sample-days", nargs="+", type=int, help="up to three days for audio and contact sheets")
    parser.add_argument("--names", nargs="+", help="optional labels for the sampled days")
    parser.add_argument("--seconds", type=float, default=10.0, help="duration of each excerpt")
    parser.add_argument("--gap", type=float, default=0.75, help="seconds between excerpts")
    parser.add_argument("--playlist-frame-limit", type=int, default=PLAYLIST_FRAME_LIMIT,
                        help="frame budget for a queued musical transition")
    parser.add_argument("--contact-sheet", type=Path, help="optional PNG with the selected gallery frames")
    parser.add_argument("--info-contact-sheet", type=Path, help="optional PNG with the selected Art pages")
    parser.add_argument("--info-detail-contact-sheet", type=Path, help="optional PNG with the selected Tune pages")
    parser.add_argument("--info-source-contact-sheet", type=Path, help="optional PNG with the selected Data pages")
    parser.add_argument("--navigation-contact-sheet", type=Path, help="optional PNG with the day and playlist menus")
    parser.add_argument("--tune-comparison", type=Path, help="optional WAV comparing both tracks for one canvas")
    parser.add_argument("--tune-contact-sheet", type=Path, help="optional PNG showing both Tune card selections")
    args = parser.parse_args()
    if not math.isfinite(args.seconds) or args.seconds <= 0:
        parser.error("--seconds must be finite and positive")
    if not math.isfinite(args.gap) or args.gap < 0:
        parser.error("--gap must be finite and nonnegative")
    if args.playlist_frame_limit < 90:
        parser.error("--playlist-frame-limit must be at least 90")
    try:
        manifest = json.loads(args.manifest.read_text())
        args.canvases = manifest["canvases"]
        days = [entry["day"] for entry in args.canvases]
    except (KeyError, OSError, TypeError, ValueError) as exc:
        parser.error(f"could not read the canvas catalog: {exc}")
    if any(type(day) is not int or not 0 <= day <= MAX_DAY for day in days):
        parser.error(f"catalog days must be integers in the range 0–{MAX_DAY}")
    if not 1 <= len(days) <= MAX_DAY or len(set(days)) != len(days):
        parser.error(f"catalog must have between 1 and {MAX_DAY} distinct canvas days")
    if days != sorted(days):
        parser.error("catalog canvas days must be in chronological order")
    if args.first_100 and days != list(range(1, 101)):
        parser.error("the first 100 catalog must list BasePaint days 1–100 in order")
    collection = manifest.get("rom_collection") or {}
    args.supports_detail = collection.get("detail") is True
    paint_convention = manifest.get("paint_date_convention")
    if paint_convention is not None and (
        not isinstance(paint_convention, dict) or paint_convention.get("first_day") != FIRST_PAINT_DATE.isoformat()
    ):
        parser.error("the paint-date convention must start Day 1 on August 9, 2023")
    for entry in args.canvases:
        if not isinstance(entry.get("title"), str) or not entry["title"].strip():
            parser.error(f"day {entry['day']} is missing its title")
        art_hash = entry.get("art_rgb555_sha256")
        if (art_hash is not None or args.first_100) and not re.fullmatch(r"[0-9a-f]{64}", str(art_hash)):
            parser.error(f"day {entry['day']} is missing a valid art_rgb555_sha256")
        if paint_convention is not None:
            painted = FIRST_PAINT_DATE + timedelta(days=entry["day"] - 1)
            display = f"{PAINT_MONTHS[painted.month - 1]} {painted.day} {painted.year}"
            if (entry.get("paint_date"), entry.get("rom_date")) != (painted.isoformat(), display):
                parser.error(f"day {entry['day']} must display its painting date {display}")
        if args.supports_detail and (
            entry.get("detail_dimensions") not in ([144, 144], [256, 256])
            or not re.fullmatch(r"[0-9a-f]{64}", str(entry.get("detail_rgb555_sha256")))
        ):
            parser.error(f"day {entry['day']} is missing its native Detail dimensions or RGB555 hash")
        fit_dimensions = entry.get("fit_dimensions")
        fit_hash = entry.get("fit_rgb555_sha256")
        if (fit_dimensions is not None or fit_hash is not None) and (
            not args.supports_detail or fit_dimensions != [144, 144]
            or not re.fullmatch(r"[0-9a-f]{64}", str(fit_hash))
            or (entry.get("detail_dimensions") == [144, 144] and fit_hash != entry["detail_rgb555_sha256"])
        ):
            parser.error(f"day {entry['day']} has invalid full-height Fit dimensions or RGB555 hash")
        if collection.get("gallery_title") is True:
            dimensions = entry.get("gallery_title_dimensions")
            if (dimensions not in ([104, 104], [112, 112])
                    or not re.fullmatch(r"[0-9a-f]{64}", str(entry.get("gallery_title_rgb555_sha256")))):
                parser.error(f"day {entry['day']} has invalid Title artwork dimensions or RGB555 hash")

    args.alternates = [index for index, entry in enumerate(args.canvases) if entry.get("alternate_track") == "lofi"]
    if (args.tune_comparison or args.tune_contact_sheet) and not args.alternates:
        parser.error("the catalog does not include a canvas with Pryn Beat 2")

    args.anchors = list(dict.fromkeys((0, len(days) // 2, len(days) - 1)))
    if args.sample_days:
        if len(args.sample_days) > MAX_AUDIO_SAMPLES or len(set(args.sample_days)) != len(args.sample_days):
            parser.error("--sample-days needs one to three distinct days")
        if any(day not in days for day in args.sample_days):
            parser.error("every --sample-days value must be in the catalog")
        args.samples = [days.index(day) for day in args.sample_days]
    else:
        args.samples = args.anchors
    if args.names and len(args.names) != len(args.samples):
        parser.error("--names needs one label per sampled day")
    if not args.names:
        args.names = [f"#{days[index]} {args.canvases[index]['title']}" for index in args.samples]
    if args.symbols is None:
        candidates = [args.rom.with_suffix(extension) for extension in (".noi", ".sym")]
        args.symbols = next((path for path in candidates if path.is_file()), None)
        if args.symbols is None:
            parser.error("provide the ROM's matching .noi or .sym file with --symbols")
    return args


def wram_symbols(path):
    symbols = {}
    for line in path.read_text().splitlines():
        noi = re.fullmatch(r"\s*DEF\s+(\S+)\s+0x([0-9a-fA-F]+)\s*", line)
        sym = re.match(r"\s*[0-9a-fA-F]+:([0-9a-fA-F]+)\s+(\S+)", line)
        if noi:
            name, address = noi.groups()
        elif sym:
            address, name = sym.groups()
        else:
            continue
        address = int(address, 16)
        if 0xC000 <= address <= 0xCFFF:
            symbols[name.lstrip("_")] = address

    for name in (INDEX_SYMBOL, MODE_SYMBOL, INFO_SYMBOL, PAGE_SYMBOL, OVERLAY_SYMBOL, PLAYLIST_SYMBOL,
                 QUEUE_SYMBOL, QUEUE_BARS_SYMBOL, DAY_VALUE_SYMBOL, DAY_CHOICE_SYMBOL,
                 SCOPE_SUBJECT_SYMBOL, SCOPE_COUNT_SYMBOL):
        if name not in symbols:
            raise ValueError(f"Missing fixed-WRAM symbol {name!r} in {path}")
    return symbols


def state_value(emulator, symbols, name):
    address = symbols[name]
    size = WIDE_SYMBOL_BYTES.get(name, 1)
    if size == 1:
        return emulator.memory[address]
    return int.from_bytes(bytes(emulator.memory[address : address + size]), "little")


def require_state(emulator, symbols, index, slideshow, action, *, page=None, overlay=NO_OVERLAY):
    if page is not None:
        overlay = INFO_OVERLAY
    actual = tuple(state_value(emulator, symbols, name) for name in (INDEX_SYMBOL, MODE_SYMBOL, INFO_SYMBOL, OVERLAY_SYMBOL))
    expected = (index, int(slideshow), int(page is not None), overlay)
    if actual != expected:
        raise RuntimeError(f"{action}: expected gallery state {expected}, got {actual}")
    if bool(emulator.memory[LCD_CONTROL] & WINDOW_ENABLE) != (overlay != NO_OVERLAY):
        raise RuntimeError(f"{action}: unexpected LCD Window state")
    actual_page = state_value(emulator, symbols, PAGE_SYMBOL)
    if page is not None and actual_page != page:
        raise RuntimeError(f"{action}: expected the {PAGE_NAMES[page]} page, got page index {actual_page}")


def tap(emulator, button, *, settle=TAP_FRAMES - 2):
    emulator.button_press(button)
    emulator.tick(2, render=False, sound=False)
    emulator.button_release(button)
    emulator.tick(settle, render=True, sound=False)


def sample_tap(emulator, button, action, *, count=TAP_FRAMES, hold=2):
    frames = [emulator.screen.image.convert("RGB")]
    emulator.button(button, delay=hold)
    for _ in range(count):
        emulator.tick(render=True, sound=False)
        frame = emulator.screen.image.convert("RGB")
        if not (emulator.memory[LCD_CONTROL] & LCD_ENABLE) or frame.getextrema() == ((255, 255),) * 3:
            raise RuntimeError(f"{action}: the display went blank during the transition")
        frames.append(frame)
    return frames


def require_atomic_menu(frames, action):
    images = [frame.tobytes() for frame in frames]
    if images[0] == images[-1] or any(image not in (images[0], images[-1]) for image in images):
        raise RuntimeError(f"{action}: expected only the previous and updated menu frames")


def require_gutter(frame, action):
    background = frame.getpixel((0, 0))
    gutter = frame.crop(LEFT_GUTTER)
    if gutter.getcolors(1) != [(gutter.width * gutter.height, background)]:
        raise RuntimeError(f"{action}: the five-pixel gutter does not match the gallery background")
    left, top, _, bottom = CANVAS_VIEWPORT
    artwork_edge = frame.crop((left, top, left + 1, bottom))
    if artwork_edge.getcolors(1) == [(artwork_edge.height, background)]:
        raise RuntimeError(f"{action}: the artwork does not start next to the gutter")


def require_sidebar_day(frame, day):
    background = frame.getpixel((0, 0))
    pixels = np.asarray(frame.crop(DAY_VIEWPORT), dtype=np.uint8)
    glyphs = np.any(pixels != background, axis=2)
    expected = np.zeros(glyphs.shape, dtype=bool)
    digits = str(day)
    left = (expected.shape[1] + 1 - len(digits) * 5) // 2
    for digit in digits:
        rows = DAY_GLYPHS[int(digit)]
        for row, bits in enumerate(rows):
            expected[row, left : left + 4] = [bool(bits & mask) for mask in (8, 4, 2, 1)]
        left += 5
    if not np.array_equal(expected, glyphs):
        raise RuntimeError(f"The Browse sidebar did not render the centered day number {day}")


def artwork_pixels(frame, viewport=CANVAS_VIEWPORT):
    # PyBoy expands each native five-bit component into the upper bits of the byte.
    return np.asarray(frame.crop(viewport), dtype=np.uint8) >> 3


def artwork_digest(frame):
    return hashlib.sha256(artwork_pixels(frame).tobytes()).hexdigest()


def require_canvas_art(frame, entry):
    day = entry["day"]
    require_gutter(frame, f"Browse to day {day}")
    require_sidebar_day(frame, day)
    actual_hash = artwork_digest(frame)
    expected_hash = entry.get("art_rgb555_sha256")
    if expected_hash and actual_hash != expected_hash:
        raise RuntimeError(f"Wrong artwork for day {day}: RGB555 hash {actual_hash}, expected {expected_hash}")
    return actual_hash


def require_artwork(emulator, gallery_frame, action):
    restored = emulator.screen.image.convert("RGB")
    require_gutter(restored, action)
    if restored.crop(CANVAS_VIEWPORT).tobytes() != gallery_frame.crop(CANVAS_VIEWPORT).tobytes():
        raise RuntimeError(f"{action}: the artwork was not restored")


def info_row_tiles(emulator, row):
    address = INFO_TILE_MAP + row * 32
    return emulator.memory[0, address : address + 20]


def window_text(emulator, row, *, panel=False):
    tiles = info_row_tiles(emulator, row)
    if panel:
        for index, tile in enumerate(tiles):
            if tile == PANEL_BLANK:
                tiles[index] = 0
            elif PANEL_0 <= tile < PANEL_0 + 37:
                tiles[index] = tile - PANEL_0 + 5
    return "".join(INFO_GLYPHS.get(tile, "?") for tile in tiles).strip()


def require_art_card(emulator, entry):
    day = entry["day"]
    header = window_text(emulator, 1)
    date = entry.get("rom_date", "BASEPAINT")
    if header.split() != f"{date} #{day}".split():
        raise RuntimeError(f"Art card for day {day} has the wrong header: {header!r}")

    title_rows = [info_row_tiles(emulator, row) for row in range(3, 9)]
    if not any(any(row[8:19]) for row in title_rows) or any(row[0] or row[19] for row in title_rows):
        raise RuntimeError(f"The title for day {day} is absent or crosses the Art card margins")

    for row, field, labels in ((10, "artists", ("ARTISTS",)), (12, "minted", ("MINTED",)),
                               (14, "placements", ("PLACEMENTS", "PIXELS"))):
        value = entry.get(field)
        display = window_text(emulator, row)
        numbers = {"--"} if value is None else {str(value), f"{value:,}"}
        if not any(display.startswith(label + " ") for label in labels) or display.rpartition(" ")[2] not in numbers:
            raise RuntimeError(f"Art card for day {day} shows {display!r} instead of {field} {value!r}")


def capture_info(emulator, symbols, index, entry, gallery_frame):
    name = f"day {entry['day']}"
    pages = []
    for button, page in (("select", ART_PAGE), ("right", TUNE_PAGE), ("down", DATA_PAGE)):
        tap(emulator, button)
        require_state(emulator, symbols, index, False, f"{button} shows {PAGE_NAMES[page]} for {name}", page=page)
        frame = emulator.screen.image.convert("RGB")
        if frame.getcolors(1) is not None:
            raise RuntimeError(f"The {PAGE_NAMES[page]} page did not render for {name}")
        if page == ART_PAGE:
            require_art_card(emulator, entry)
        pages.append(frame)

    if len({frame.tobytes() for frame in [gallery_frame, *pages]}) != 1 + len(PAGE_NAMES):
        raise RuntimeError(f"Paging Info did not reveal different content for {name}")
    tap(emulator, "right")
    require_state(emulator, symbols, index, False, f"Data is the last page for {name}", page=DATA_PAGE)
    previous_page = "left" if GALLERY_MODE_SYMBOL in symbols else "up"
    for button, page in (("left", TUNE_PAGE), (previous_page, ART_PAGE)):
        tap(emulator, button)
        require_state(emulator, symbols, index, False, f"{button} returns to {PAGE_NAMES[page]} for {name}", page=page)
    tap(emulator, "left")
    require_state(emulator, symbols, index, False, f"Art is the first page for {name}", page=ART_PAGE)

    tap(emulator, "down")
    require_state(emulator, symbols, index, False, f"Down opens Tune for {name}", page=TUNE_PAGE)
    tap(emulator, "b", settle=CLOSE_SETTLE_FRAMES)
    require_state(emulator, symbols, index, False, f"B closes Tune for {name}")
    require_artwork(emulator, gallery_frame, f"B closes Tune for {name}")
    tap(emulator, "select" if GALLERY_MODE_SYMBOL in symbols else "up")
    require_state(emulator, symbols, index, False, f"Reopening Info resets to Art for {name}", page=ART_PAGE)
    tap(emulator, "select", settle=CLOSE_SETTLE_FRAMES)
    require_state(emulator, symbols, index, False, f"Select closes Info for {name}")
    require_artwork(emulator, gallery_frame, f"Select closes Info for {name}")
    return pages


def capture_audio(emulator, seconds):
    sound = emulator.sound
    if sound.raw_buffer_format != "b":
        raise RuntimeError(f"Unexpected PyBoy sample format {sound.raw_buffer_format!r}")

    sample_count = round(seconds * sound.sample_rate)
    audio = np.empty((sample_count, 2), dtype=np.int8)
    position = 0
    for _ in range(math.ceil(seconds * 60) + 60):
        if not emulator.tick(render=False, sound=True):
            raise RuntimeError("Emulator stopped while recording")
        # PyBoy's head is a count of interleaved bytes, including on shortened frames.
        samples = np.frombuffer(sound.raw_buffer[: sound.raw_buffer_head], dtype=np.int8).reshape(-1, 2)
        count = min(len(samples), sample_count - position)
        audio[position : position + count] = samples[:count]
        position += count
        if position == sample_count:
            return audio
    raise RuntimeError(f"Recorded {position} of {sample_count} audio samples")


def open_gallery_browser(emulator, symbols, index, *, playing=False):
    tap(emulator, "start")
    require_state(emulator, symbols, index, playing, "Start opens Gallery Browser", overlay=BROWSER_OVERLAY)
    if window_text(emulator, 1) != "GALLERY BROWSER":
        raise RuntimeError("The Gallery Browser heading did not render")
    if menu_selection(emulator, GALLERY_BROWSE_CHOICES, "Gallery Browser") != 0:
        raise RuntimeError("Gallery Browser did not highlight Jump to Day first")


def open_day_picker(emulator, symbols, index):
    open_gallery_browser(emulator, symbols, index)
    tap(emulator, "a")


def require_day_picker(emulator, symbols, catalog, index, choice):
    require_state(emulator, symbols, index, False, "Day picker stays on the current canvas", overlay=DAY_OVERLAY)
    value = catalog[choice]["day"]
    actual = state_value(emulator, symbols, DAY_VALUE_SYMBOL)
    actual_choice = state_value(emulator, symbols, DAY_CHOICE_SYMBOL)
    if actual != value or actual_choice != choice:
        raise RuntimeError(f"Expected day picker index/day {(choice, value)}, got {(actual_choice, actual)}")
    if window_text(emulator, 1) != "JUMP TO DAY":
        raise RuntimeError("The day picker header did not render")
    digits = str(value)
    first_x = (20 - len(digits)) // 2
    top, bottom = (info_row_tiles(emulator, row) for row in (7, 8))
    for x, digit in enumerate(digits, first_x):
        if top[x] != TALL_0 + int(digit) * 2 or bottom[x] != top[x] + 1:
            raise RuntimeError(f"The day picker did not render the centered number {value}")


def seek_picker_choice(emulator, symbols, catalog, index, target):
    current = state_value(emulator, symbols, DAY_CHOICE_SYMBOL)
    if abs(target - current) > 4:
        direction = 1 if target > current else -1
        button = "right" if direction > 0 else "left"
        emulator.button_press(button)
        try:
            for _ in range(max(600, len(catalog) * 2)):
                emulator.tick(1, render=False, sound=False)
                current = state_value(emulator, symbols, DAY_CHOICE_SYMBOL)
                if (current - target) * direction >= 0:
                    break
            else:
                raise RuntimeError(f"Holding {button} did not reach day picker index {target}")
        finally:
            emulator.button_release(button)
            emulator.tick(3, render=True, sound=False)
        current = state_value(emulator, symbols, DAY_CHOICE_SYMBOL)
    while current != target:
        direction = 1 if target > current else -1
        tap(emulator, "right" if direction > 0 else "left")
        current += direction
        require_day_picker(emulator, symbols, catalog, index, current)
    require_day_picker(emulator, symbols, catalog, index, target)


def verify_day_picker(emulator, symbols, catalog, gallery_frame):
    last = len(catalog) - 1
    last_day = catalog[last]["day"]

    open_day_picker(emulator, symbols, 0)
    require_day_picker(emulator, symbols, catalog, 0, 0)
    day_frame = emulator.screen.image.convert("RGB")
    tap(emulator, "left")
    require_day_picker(emulator, symbols, catalog, 0, 0)
    tap(emulator, "right")
    require_day_picker(emulator, symbols, catalog, 0, min(1, last))
    tap(emulator, "left")
    require_day_picker(emulator, symbols, catalog, 0, 0)

    if last >= 35:
        held = []
        emulator.button_press("right")
        try:
            for _ in range(140):
                emulator.tick(1, render=False, sound=False)
                held.append(state_value(emulator, symbols, DAY_CHOICE_SYMBOL))
        finally:
            emulator.button_release("right")
            emulator.tick(3, render=True, sound=False)
        if held[9] != 1 or held[63] - held[31] <= held[31] - held[0]:
            raise RuntimeError("The day picker did not delay the first repeat and accelerate")
        if max(b - a for a, b in zip(held, held[1:])) < 2:
            raise RuntimeError("A long directional hold did not progress to a faster stride")
        choice = state_value(emulator, symbols, DAY_CHOICE_SYMBOL)
        tap(emulator, "left")
        require_day_picker(emulator, symbols, catalog, 0, choice - 1)

    gap = next((i for i in range(last) if catalog[i + 1]["day"] != catalog[i]["day"] + 1), None)
    if gap is not None:
        seek_picker_choice(emulator, symbols, catalog, 0, gap)
        tap(emulator, "right")
        require_day_picker(emulator, symbols, catalog, 0, gap + 1)

    seek_picker_choice(emulator, symbols, catalog, 0, last)
    tap(emulator, "right")
    require_day_picker(emulator, symbols, catalog, 0, last)
    last_day_frame = emulator.screen.image.convert("RGB")
    tap(emulator, "a", settle=CLOSE_SETTLE_FRAMES)
    require_state(emulator, symbols, last, False, "Day picker jumps to the last day")
    frame = emulator.screen.image.convert("RGB")
    require_sidebar_day(frame, last_day)
    expected_hash = catalog[last].get("art_rgb555_sha256")
    if expected_hash and artwork_digest(frame) != expected_hash:
        raise RuntimeError("The day jump did not display the target artwork")

    open_day_picker(emulator, symbols, last)
    require_day_picker(emulator, symbols, catalog, last, last)
    seek_picker_choice(emulator, symbols, catalog, last, 0)
    tap(emulator, "b", settle=CLOSE_SETTLE_FRAMES)
    require_state(emulator, symbols, last, False, "B cancels the edited day jump", overlay=BROWSER_OVERLAY)
    tap(emulator, "b", settle=CLOSE_SETTLE_FRAMES)
    require_state(emulator, symbols, last, False, "B closes Gallery Browser")
    require_artwork(emulator, frame, "B cancels the day picker")

    open_day_picker(emulator, symbols, last)
    seek_picker_choice(emulator, symbols, catalog, last, 0)
    tap(emulator, "start", settle=CLOSE_SETTLE_FRAMES)
    require_state(emulator, symbols, last, False, "Start cancels the day picker without jumping")
    require_artwork(emulator, frame, "Start cancels the day picker")

    open_day_picker(emulator, symbols, last)
    seek_picker_choice(emulator, symbols, catalog, last, 0)
    tap(emulator, "a", settle=CLOSE_SETTLE_FRAMES)
    require_state(emulator, symbols, 0, False, "Day picker jumps back to the first day")
    require_artwork(emulator, gallery_frame, "Day picker restores first artwork")
    return day_frame, last_day_frame


def menu_selection(emulator, choices, name):
    selected = []
    for mode, label in enumerate(choices):
        row = 4 + 2 * mode
        highlighted = info_row_tiles(emulator, row)[1] == PANEL_BLANK
        if window_text(emulator, row, panel=highlighted) != label:
            raise RuntimeError(f"{name} did not render {label}")
        if highlighted:
            selected.append(mode)
    if len(selected) != 1:
        raise RuntimeError(f"{name} highlighted {selected} instead of a single choice")
    return selected[0]


def choose_playlist(emulator, symbols, index, mode, *, playing=False):
    tap(emulator, "a")
    require_state(emulator, symbols, index, playing, "A opens Playlist", overlay=PLAYLIST_OVERLAY)
    expected_header = ["PLAYLIST", "PLAYING"] if playing else ["PLAYLIST"]
    if window_text(emulator, 1).split() != expected_header:
        raise RuntimeError("The Playlist header did not render the expected playback state")
    selected = menu_selection(emulator, PLAYLIST_CHOICES, "Playlist")
    while selected != mode:
        direction = 1 if mode > selected else -1
        tap(emulator, "down" if direction == 1 else "up")
        actual = menu_selection(emulator, PLAYLIST_CHOICES, "Playlist")
        if actual != selected + direction:
            raise RuntimeError("Playlist navigation did not highlight the next choice")
        selected = actual
    return emulator.screen.image.convert("RGB")


def start_playlist(emulator, symbols, index, mode):
    tap(emulator, "a", settle=CLOSE_SETTLE_FRAMES)
    require_state(emulator, symbols, index, True, f"A starts {PLAYLIST_CHOICES[mode]} playback")
    if state_value(emulator, symbols, PLAYLIST_SYMBOL) != mode:
        raise RuntimeError(f"A did not apply the {PLAYLIST_CHOICES[mode]} playlist")


def wait_for_playlist_advance(emulator, symbols, index, limit, count):
    # A manual browse can publish the new gallery index just before the
    # playlist finishes re-anchoring. Zero means the queued index is stale.
    for _ in range(TAP_FRAMES):
        if state_value(emulator, symbols, QUEUE_BARS_SYMBOL):
            break
        emulator.tick(1, render=False, sound=False)
    else:
        raise RuntimeError(f"No armed playlist queue following canvas {index}")
    if state_value(emulator, symbols, INDEX_SYMBOL) != index:
        raise RuntimeError(f"The gallery advanced while arming the queue following canvas {index}")

    expected = state_value(emulator, symbols, QUEUE_SYMBOL)
    if not 0 <= expected < count or expected == index:
        raise RuntimeError(f"Invalid queued canvas {expected} following {index}")
    for elapsed in range(TAP_FRAMES, limit + TAP_FRAMES, TAP_FRAMES):
        emulator.tick(TAP_FRAMES, render=False, sound=False)
        if state_value(emulator, symbols, INDEX_SYMBOL) != index:
            emulator.tick(TAP_FRAMES, render=True, sound=False)
            require_state(emulator, symbols, expected, True, "Playback advances to the queued canvas")
            return expected, elapsed
    raise RuntimeError(f"Playlist did not advance within {limit} frames from canvas index {index}")


def require_playlist_duration(emulator, bars):
    actual = window_text(emulator, 15)
    if actual.split() != ["BARS", "<", str(bars), ">"]:
        raise RuntimeError(f"Playlist length displays {actual!r}, expected {bars} bars")


def wait_for_playlist_bars(emulator, symbols, index, target, bars, limit):
    remaining = state_value(emulator, symbols, QUEUE_BARS_SYMBOL)
    if remaining != bars:
        raise RuntimeError(f"Expected {bars} queued bars, got {remaining}")
    for _ in range(0, limit * bars // PLAYLIST_LENGTHS[0], TAP_FRAMES):
        emulator.tick(TAP_FRAMES, render=False, sound=False)
        if state_value(emulator, symbols, INDEX_SYMBOL) != index:
            emulator.tick(TAP_FRAMES, render=True, sound=False)
            require_state(emulator, symbols, target, True, "Ordered advances on the selected bar count")
            if remaining > 1 or state_value(emulator, symbols, QUEUE_BARS_SYMBOL) != bars:
                raise RuntimeError(f"Ordered did not count down and requeue all {bars} bars")
            return
        current = state_value(emulator, symbols, QUEUE_BARS_SYMBOL)
        if current not in (remaining, remaining - 1):
            raise RuntimeError(f"Playlist countdown jumped from {remaining} to {current}")
        remaining = current
    raise RuntimeError(f"Ordered did not advance after its {bars} queued bars")


def verify_playlist_durations(emulator, symbols, catalog, limit):
    default, short = PLAYLIST_LENGTHS[:2]
    longest = PLAYLIST_LENGTHS[-1]
    choose_playlist(emulator, symbols, 0, ORDERED)
    if window_text(emulator, 14) != "UP/DOWN: MODE":
        raise RuntimeError("Playlist did not render the mode control above the length")
    require_playlist_duration(emulator, default)
    for bars in (*PLAYLIST_LENGTHS[1:], default):
        tap(emulator, "right")
        require_playlist_duration(emulator, bars)
    tap(emulator, "left")
    require_playlist_duration(emulator, longest)
    tap(emulator, "b", settle=CLOSE_SETTLE_FRAMES)
    require_state(emulator, symbols, 0, False, "B cancels the pending playlist length")

    choose_playlist(emulator, symbols, 0, ORDERED)
    require_playlist_duration(emulator, default)
    tap(emulator, "right")
    require_playlist_duration(emulator, short)
    start_playlist(emulator, symbols, 0, ORDERED)
    choose_playlist(emulator, symbols, 0, ORDERED, playing=True)
    require_playlist_duration(emulator, short)
    tap(emulator, "left")
    require_playlist_duration(emulator, default)
    tap(emulator, "b", settle=CLOSE_SETTLE_FRAMES)
    require_state(emulator, symbols, 0, True, "B cancels a length change during playback")
    count = len(catalog)
    current = 1 % count
    if count > 1:
        wait_for_playlist_bars(emulator, symbols, 0, current, short, limit)

    choose_playlist(emulator, symbols, current, ORDERED, playing=True)
    require_playlist_duration(emulator, short)
    tap(emulator, "left")
    tap(emulator, "left")
    require_playlist_duration(emulator, longest)
    start_playlist(emulator, symbols, current, ORDERED)
    target = (current + 1) % count
    if count > 1:
        wait_for_playlist_bars(emulator, symbols, current, target, longest, limit)
    tap(emulator, "b")
    require_state(emulator, symbols, target, False, "B stops the 256-bar playlist")
    jump_to_canvas(emulator, symbols, catalog, target, 0)

    choose_playlist(emulator, symbols, 0, ORDERED)
    require_playlist_duration(emulator, longest)
    tap(emulator, "right")
    require_playlist_duration(emulator, default)
    start_playlist(emulator, symbols, 0, ORDERED)
    tap(emulator, "b")
    require_state(emulator, symbols, 0, False, "Stop playback with the four-bar default restored")
    verified = " and eight- and 256-bar transitions" if count > 1 else ""
    print(f"Verified all playlist lengths and both wraps, B cancellation{verified}.")


def verify_audible_hold(emulator, symbols, index, limit, action):
    audio = capture_audio(emulator, 2.0).astype(np.int16)
    if np.ptp(audio, axis=0).max() < 2:
        raise RuntimeError(f"{action}: the held canvas stopped sounding")
    emulator.tick(limit, render=False, sound=False)
    require_state(emulator, symbols, index, True, action)


def verify_slideshow_pause(emulator, symbols, index, gallery_frame, limit, count, destination):
    choose_playlist(emulator, symbols, index, ORDERED)
    start_playlist(emulator, symbols, index, ORDERED)
    if count == 1:
        verify_audible_hold(emulator, symbols, index, limit, "Ordered holds the only canvas")
        tap(emulator, "b")
        require_state(emulator, symbols, index, False, "B stops one-canvas Ordered playback")
        return

    next_index = (index + 1) % count
    actual, baseline = wait_for_playlist_advance(emulator, symbols, index, limit, count)
    if actual != next_index or baseline < 96:
        raise RuntimeError("Ordered playback did not advance to the next canvas on its musical boundary")
    tap(emulator, "b")
    require_state(emulator, symbols, next_index, False, "B stops Ordered playback")
    tap(emulator, "left")
    require_state(emulator, symbols, index, False, "Left returns to the original canvas")

    choose_playlist(emulator, symbols, index, ORDERED)
    start_playlist(emulator, symbols, index, ORDERED)
    emulator.tick(3 * baseline // 4, render=False, sound=False)
    require_state(emulator, symbols, index, True, "Ordered playback holds before its musical boundary")
    tap(emulator, "select")
    require_state(emulator, symbols, index, True, "Info opens during Slideshow", page=ART_PAGE)
    for button, page in (("right", TUNE_PAGE), ("down", DATA_PAGE)):
        tap(emulator, button)
        emulator.tick(baseline // 2 + 15, render=False, sound=False)
        require_state(emulator, symbols, index, True, f"{PAGE_NAMES[page]} keeps Slideshow paused", page=page)

    tap(emulator, "select", settle=CLOSE_SETTLE_FRAMES)
    actual = state_value(emulator, symbols, INDEX_SYMBOL)
    if state_value(emulator, symbols, QUEUE_BARS_SYMBOL) == 0:
        # The old index stays published while the queued slide fades and uploads.
        if state_value(emulator, symbols, QUEUE_SYMBOL) != next_index:
            raise RuntimeError("Info resumed into an unexpected queued canvas")
        for _ in range(TAP_FRAMES):
            emulator.tick(render=True, sound=False)
            actual = state_value(emulator, symbols, INDEX_SYMBOL)
            if actual == next_index and state_value(emulator, symbols, QUEUE_BARS_SYMBOL):
                break
        else:
            raise RuntimeError("The downbeat transition did not settle after closing Info")
        require_canvas_art(emulator.screen.image.convert("RGB"), destination)
    if actual == index:
        require_state(emulator, symbols, index, True, "Select returns from Data to the paused slide")
        require_artwork(emulator, gallery_frame, "Select returns from Data to the paused slide")
        actual, _ = wait_for_playlist_advance(emulator, symbols, index, 2 * baseline // 3, count)
    else:
        require_state(emulator, symbols, next_index, True, "Playback resumed as soon as a downbeat arrived after Info")
    if actual != next_index:
        raise RuntimeError("Ordered playback did not resume on the next canvas")
    tap(emulator, "b")
    require_state(emulator, symbols, next_index, False, "B returns to Browse")


def verify_shuffle(emulator, symbols, catalog, limit):
    count = len(catalog)
    frame = choose_playlist(emulator, symbols, 0, SHUFFLE)
    start_playlist(emulator, symbols, 0, SHUFFLE)
    current = 0
    if count == 1:
        verify_audible_hold(emulator, symbols, current, limit, "Shuffle holds the only canvas")
    else:
        seen = {current}
        for _ in range(count - 1):
            current, _ = wait_for_playlist_advance(emulator, symbols, current, limit, count)
            if current in seen:
                raise RuntimeError("Shuffle repeated a canvas before playing the complete catalog")
            seen.add(current)
        current, _ = wait_for_playlist_advance(emulator, symbols, current, limit, count)

        tap(emulator, "right")
        current = (current + 1) % count
        require_state(emulator, symbols, current, True, "Right browses and re-anchors the active shuffle")
        current, _ = wait_for_playlist_advance(emulator, symbols, current, limit, count)
    tap(emulator, "b")
    require_state(emulator, symbols, current, False, "B stops Shuffle")
    jump_to_canvas(emulator, symbols, catalog, current, 0)
    return frame


def verify_ordered_cycle(emulator, symbols, catalog, limit):
    if len(catalog) == 1:
        return  # The one-canvas hold is checked by verify_slideshow_pause.
    choose_playlist(emulator, symbols, 0, ORDERED)
    start_playlist(emulator, symbols, 0, ORDERED)
    current = 0
    for target in [*range(1, len(catalog)), 0]:
        current, _ = wait_for_playlist_advance(emulator, symbols, current, limit, len(catalog))
        if current != target:
            raise RuntimeError(f"Ordered reached day {catalog[current]['day']} instead of {catalog[target]['day']}")
        require_canvas_art(emulator.screen.image.convert("RGB"), catalog[target])
    tap(emulator, "b")
    require_state(emulator, symbols, 0, False, "B stops Ordered after the catalog wraps")


def subject_matches(catalog, index):
    subject = catalog[index].get("rom_subject_id")
    if subject in (None, 255):
        return []
    ordered = ((index + offset) % len(catalog) for offset in range(1, len(catalog)))
    return [peer for peer in ordered if catalog[peer].get("rom_subject_id") == subject]


def verify_subject_playback(emulator, symbols, catalog, anchor, matches, limit):
    frame = choose_playlist(emulator, symbols, anchor, SAME_SUBJECT)
    label = catalog[anchor]["subject"].upper()[:18]
    expected_count = f"{len(matches)} MATCHING DAY" + ("S" if len(matches) != 1 else "")
    if window_text(emulator, 12) != label or window_text(emulator, 13) != expected_count:
        raise RuntimeError("Same Subject did not render the correct group or number of peers")
    start_playlist(emulator, symbols, anchor, SAME_SUBJECT)
    current = anchor
    for next_index in [*matches, anchor]:
        current, _ = wait_for_playlist_advance(emulator, symbols, current, limit, len(catalog))
        if current != next_index:
            raise RuntimeError("Same Subject left the current category or skipped a matching canvas")

    choose_playlist(emulator, symbols, anchor, ORDERED, playing=True)
    emulator.tick(limit, render=False, sound=False)
    require_state(emulator, symbols, anchor, True, "The Playlist menu pauses active playback", overlay=PLAYLIST_OVERLAY)
    tap(emulator, "b", settle=CLOSE_SETTLE_FRAMES)
    require_state(emulator, symbols, anchor, True, "B closes Playlist without applying the pending mode")
    if state_value(emulator, symbols, PLAYLIST_SYMBOL) != SAME_SUBJECT:
        raise RuntimeError("Cancel applied the pending playlist mode")
    tap(emulator, "b")
    require_state(emulator, symbols, anchor, False, "B stops Same Subject playback")
    return frame


def verify_subjects(emulator, symbols, catalog, limit):
    groups = [subject_matches(catalog, index) for index in range(len(catalog))]
    peer_anchor = next((index for index, group in enumerate(groups) if group), None)
    empty_anchor = next((index for index, group in enumerate(groups) if not group), None)
    current = 0
    views = []
    if peer_anchor is not None:
        jump_to_canvas(emulator, symbols, catalog, current, peer_anchor)
        frame = verify_subject_playback(emulator, symbols, catalog, peer_anchor, groups[peer_anchor], limit)
        views.append(("Same Subject", frame))
        current = peer_anchor
        print(f"Verified matching Same Subject playback from day {catalog[peer_anchor]['day']}.")

    if empty_anchor is not None:
        jump_to_canvas(emulator, symbols, catalog, current, empty_anchor)
        frame = choose_playlist(emulator, symbols, empty_anchor, SAME_SUBJECT)
        views.append(("No Subject Peers", frame))
        if window_text(emulator, 13) != "NO OTHER DAYS":
            raise RuntimeError("Same Subject did not show the empty state")
        tap(emulator, "a")
        require_state(emulator, symbols, empty_anchor, False, "Same Subject stays in the menu without peers",
                      overlay=PLAYLIST_OVERLAY)
        tap(emulator, "b", settle=CLOSE_SETTLE_FRAMES)
        require_state(emulator, symbols, empty_anchor, False, "B cancels the empty subject playlist")
        current = empty_anchor
        print(f"Verified the empty Same Subject menu for day {catalog[empty_anchor]['day']}.")
    jump_to_canvas(emulator, symbols, catalog, current, 0)
    return views


def similar_lists(catalog):
    indices = {entry["day"]: index for index, entry in enumerate(catalog)}
    lists = []
    for entry in catalog:
        day = entry["day"]
        published = entry.get("similar_days")
        included = entry.get("rom_similar_days")
        if not isinstance(published, list) or not all(type(pick) is int for pick in published):
            raise RuntimeError(f"The catalog is missing published BasePaint recommendations for day {day}")
        expected = list(dict.fromkeys(pick for pick in published if pick in indices and pick != day))
        if included != expected:
            raise RuntimeError(f"The in-ROM picks for day {day} do not preserve the published order")
        lists.append([indices[pick] for pick in included])
    return lists


def jump_to_canvas(emulator, symbols, catalog, current, target):
    if current == target:
        return
    target_day = catalog[target]["day"]
    open_day_picker(emulator, symbols, current)
    require_day_picker(emulator, symbols, catalog, current, current)
    seek_picker_choice(emulator, symbols, catalog, current, target)
    tap(emulator, "a", settle=CLOSE_SETTLE_FRAMES)
    require_state(emulator, symbols, target, False, f"Day picker jumps to day {target_day}")


def require_similar_menu(emulator, included_count):
    if included_count:
        detail = f"{included_count} INCLUDED DAY" + ("S" if included_count != 1 else "")
    else:
        detail = "NO INCLUDED DAYS"
    if window_text(emulator, 12) != "BASEPAINT PICKS" or window_text(emulator, 13) != detail:
        raise RuntimeError(f"Similar Canvases did not render the expected availability: {detail}")


def canvas_count_text(count):
    return f"{count} CANVAS" + ("ES" if count != 1 else "")


def require_gallery_scope(emulator, symbols, subject, count):
    actual = tuple(state_value(emulator, symbols, name) for name in (SCOPE_SUBJECT_SYMBOL, SCOPE_COUNT_SYMBOL))
    if actual != (subject, count):
        raise RuntimeError(f"Expected gallery scope {(subject, count)}, got {actual}")


def require_browser_scope(emulator, label, count):
    if (window_text(emulator, 12), window_text(emulator, 13)) != (label, canvas_count_text(count)):
        raise RuntimeError(f"Gallery Browser did not display {label} with {count} canvases")


def require_subject_choice(emulator, counts, selected, *, active=None):
    total = len(BASEPAINT_GENRES)
    first = min(max(selected - 3, 0), total - SUBJECT_LIST_ROWS)
    for row, index in enumerate(range(first, first + SUBJECT_LIST_ROWS), 4):
        genre = BASEPAINT_GENRES[index]
        tiles = info_row_tiles(emulator, row)
        label = "".join(INFO_GLYPHS.get(tile, "?") for tile in tiles[1:19]).strip()
        if label != genre.upper() or (tiles[0] == SUBJECT_CURSOR) != (index == selected):
            raise RuntimeError(f"Subject list row {row} shows {label!r}, expected {genre!r} with cursor {selected}")
        if (tiles[19] == ACTIVE_SUBJECT_DOT) != (genre == active):
            raise RuntimeError(f"Subject list has the wrong active marker for {genre}")
        position = INFO_TILE_MAP + row * 32 + 1
        attributes = emulator.memory[1, position : position + len(genre)]
        expected_palette = 0x0f if counts.get(genre, 0) else 0x0e
        if any(attribute != expected_palette for attribute in attributes):
            raise RuntimeError(f"Subject list row for {genre} has the wrong enabled or disabled palette")

    genre = BASEPAINT_GENRES[selected]
    count = counts.get(genre, 0)
    detail = f"{selected + 1}/{total} " + (canvas_count_text(count) if count else "UNAVAILABLE")
    if window_text(emulator, 13).split() != detail.split():
        raise RuntimeError(f"Subject picker did not show {detail!r}")
    if (window_text(emulator, 14) == "ACTIVE FILTER") != (genre == active):
        raise RuntimeError(f"Subject picker has the wrong active status for {genre}")
    if window_text(emulator, 17).startswith("A: APPLY") != bool(count):
        raise RuntimeError(f"Subject picker has the wrong Apply hint for {genre}")


def open_subject_picker(emulator, symbols, index):
    tap(emulator, "down")
    if menu_selection(emulator, GALLERY_BROWSE_CHOICES, "Gallery Browser") != 1:
        raise RuntimeError("Down did not highlight Browse by Subject")
    tap(emulator, "a")
    require_state(emulator, symbols, index, False, "A opens Browse by Subject", overlay=SUBJECT_OVERLAY)
    if window_text(emulator, 1) != "BROWSE BY SUBJECT":
        raise RuntimeError("The subject picker heading did not render")


def verify_transient_frames(emulator, symbols, catalog):
    gallery = emulator.screen.image.convert("RGB")
    open_gallery_browser(emulator, symbols, 0)
    action = "Move Gallery Browser cursor"
    require_atomic_menu(sample_tap(emulator, "down", action), action)
    if menu_selection(emulator, GALLERY_BROWSE_CHOICES, "Gallery Browser") != 1:
        raise RuntimeError("Down did not highlight Browse by Subject")
    tap(emulator, "a")
    action = "Move subject cursor"
    require_state(emulator, symbols, 0, False, action, overlay=SUBJECT_OVERLAY)
    require_atomic_menu(sample_tap(emulator, "down", action), action)
    tap(emulator, "b")
    tap(emulator, "b", settle=CLOSE_SETTLE_FRAMES)
    require_state(emulator, symbols, 0, False, "Close Gallery Browser")
    require_artwork(emulator, gallery, "Close Gallery Browser")

    if len(catalog) > 1:
        action = "Browse to the next canvas"
        frames = sample_tap(emulator, "right", action)
        require_state(emulator, symbols, 1, False, action)
        require_canvas_art(frames[-1], catalog[1])
        old, new = artwork_pixels(frames[0]), artwork_pixels(frames[-1])
        backdrop = np.asarray(frames[0].getpixel((0, 0)), dtype=np.uint8) >> 3
        allowed = {pixels.tobytes() for pixels in (old, (old + backdrop) // 2, np.broadcast_to(backdrop, old.shape),
                                                   (new + backdrop) // 2, new)}
        day_numbers = {frame.crop(DAY_VIEWPORT).tobytes() for frame in (frames[0], frames[-1])}
        for frame in frames:
            if artwork_pixels(frame).tobytes() not in allowed or frame.crop(DAY_VIEWPORT).tobytes() not in day_numbers:
                raise RuntimeError(f"{action}: displayed partially updated artwork or day number")
        swatch_area = (DAY_VIEWPORT[0], DAY_VIEWPORT[3], DAY_VIEWPORT[2], CANVAS_VIEWPORT[3])
        swatches_visible = [frame.crop(swatch_area).getcolors(1) is None for frame in frames]
        if swatches_visible[0] and swatches_visible[-1] and not all(swatches_visible):
            raise RuntimeError(f"{action}: the palette swatches disappeared during the fade")
        tap(emulator, "left")
        require_state(emulator, symbols, 0, False, "Return to first canvas after the fade")
        require_artwork(emulator, gallery, "Return to first canvas after the fade")
    print("Verified flash-free menu cursor moves" + (" and artwork fade." if len(catalog) > 1 else "."))


def require_gallery_mode(emulator, symbols, mode):
    actual = state_value(emulator, symbols, GALLERY_MODE_SYMBOL)
    if actual != mode:
        raise RuntimeError(f"Expected gallery view {mode}, got {actual}")


def require_gallery_title(emulator, frame, entry):
    dimensions = entry.get("gallery_title_dimensions")
    first_row = 1 if dimensions else 0
    title = entry.get("rom_title", entry["title"]).upper()
    first, second = title[:19], title[19:]
    if second and second[0] != " " and " " in first:
        last_space = first.rfind(" ")
        first, second = title[:last_space], title[last_space:]
    second = second.lstrip()
    if len(second) > 16:
        second = second[:13] + "..."
    glyphs = set(GALLERY_TITLE_GLYPHS.values())
    for row, columns, line in ((first_row, 19, first), (first_row + 1, 16, second)):
        address = TITLE_MAP + row * 32
        tiles = emulator.memory[0, address : address + columns]
        visible = "".join(GALLERY_TITLE_GLYPHS.get(tile, "\ufffd") for tile in tiles).rstrip()
        expected = "".join(char if char in glyphs else " " for char in line).rstrip()
        if visible != expected:
            raise RuntimeError(f"Day {entry['day']} Title view shows {visible!r}, expected {expected!r}")
    if frame.crop((5, first_row * 8, 133, (first_row + 1) * 8)).getcolors(1) is not None:
        raise RuntimeError(f"Day {entry['day']} Title heading did not render above the artwork")
    require_sidebar_day(frame, entry["day"])
    if dimensions:
        left, top = TITLE_ART_ORIGIN
        width, height = dimensions
        viewport = (left, top, left + width, top + height)
        expected = entry["gallery_title_rgb555_sha256"]
    else:
        viewport = (5, 16, 133, 144)
        expected = entry.get("art_rgb555_sha256")
    if expected and hashlib.sha256(artwork_pixels(frame, viewport).tobytes()).hexdigest() != expected:
        raise RuntimeError(f"Day {entry['day']} has the wrong artwork in the Title gallery view")


def require_gallery_view(emulator, symbols, mode, entry):
    require_gallery_mode(emulator, symbols, mode)
    frame = emulator.screen.image.convert("RGB")
    if mode == GALLERY_DEFAULT:
        require_canvas_art(frame, entry)
    elif mode == GALLERY_TITLE:
        require_gallery_title(emulator, frame, entry)
    elif mode == GALLERY_FULL:
        expected = entry.get("fit_rgb555_sha256")
        if expected is None and entry.get("detail_dimensions") == [144, 144]:
            expected = entry["detail_rgb555_sha256"]
        if expected is None:
            viewport = (16, 8, 144, 136)
            expected = entry.get("art_rgb555_sha256")
        else:
            viewport = FULL_VIEWPORT
        if expected and hashlib.sha256(artwork_pixels(frame, viewport).tobytes()).hexdigest() != expected:
            raise RuntimeError(f"Day {entry['day']} has the wrong artwork in the Full gallery view")
        left, _, right, _ = viewport
        background = frame.getpixel((0, 0))
        for edge in (frame.crop((0, 0, left, 144)), frame.crop((right, 0, 160, 144))):
            if edge.getcolors(1) != [(edge.width * edge.height, background)]:
                raise RuntimeError(f"Day {entry['day']} has content outside the Full gallery artwork")
    return frame


def verify_gallery_modes(emulator, symbols, catalog, limit):
    index = next((i for i, entry in enumerate(catalog) if entry.get("detail_dimensions") == [256, 256]
                  and entry.get("fit_dimensions") == [144, 144]), 0)
    if index:
        jump_to_canvas(emulator, symbols, catalog, 0, index)
    entry = catalog[index]
    views = [("Browse", require_gallery_view(emulator, symbols, GALLERY_DEFAULT, entry))]
    for mode, label in ((GALLERY_TITLE, "Title View"), (GALLERY_FULL, "Full View")):
        # Holding Up past the ordinary D-pad repeat interval still selects only one view.
        hold = 36 if mode == GALLERY_TITLE else 2
        sample_tap(emulator, "up", f"Up opens {label}", count=hold + CLOSE_SETTLE_FRAMES, hold=hold)
        require_state(emulator, symbols, index, False, f"Up opens {label}")
        views.append((label, require_gallery_view(emulator, symbols, mode, entry)))
        if mode == GALLERY_TITLE:
            tap(emulator, "select", settle=CLOSE_SETTLE_FRAMES)
            require_state(emulator, symbols, index, False, "Select opens Info from Title", page=ART_PAGE)
            require_gallery_mode(emulator, symbols, GALLERY_TITLE)
            tap(emulator, "select", settle=CLOSE_SETTLE_FRAMES)
            require_state(emulator, symbols, index, False, "Select returns from Info to Title")
            if require_gallery_view(emulator, symbols, GALLERY_TITLE, entry).tobytes() != views[-1][1].tobytes():
                raise RuntimeError("Closing Info did not restore the exact Title view")
    full_frame = views[-1][1]
    if len({frame.tobytes() for _, frame in views}) != len(views):
        raise RuntimeError("Up did not render three separate gallery views")

    for opener, closer in (("up", "b"), ("select", "select"), ("up", "up")):
        action = f"{opener} opens Info from Full"
        sample_tap(emulator, opener, action, count=CLOSE_SETTLE_FRAMES)
        require_state(emulator, symbols, index, False, action, page=ART_PAGE)
        require_gallery_mode(emulator, symbols, GALLERY_FULL)
        require_art_card(emulator, entry)
        if closer == "b":
            views.append(("Info from Full", emulator.screen.image.convert("RGB")))
        if closer == "up":
            tap(emulator, "right")
            require_state(emulator, symbols, index, False, "Right shows Tune in Info", page=TUNE_PAGE)
        action = f"{closer} closes Info"
        sample_tap(emulator, closer, action, count=CLOSE_SETTLE_FRAMES)
        require_state(emulator, symbols, index, False, action)
        mode = GALLERY_DEFAULT if closer == "up" else GALLERY_FULL
        frame = require_gallery_view(emulator, symbols, mode, entry)
        if frame.tobytes() != (views[0][1] if closer == "up" else full_frame).tobytes():
            raise RuntimeError(f"{action}: the exact gallery view was not restored")

    if len(catalog) > 1:
        choose_playlist(emulator, symbols, index, ORDERED)
        start_playlist(emulator, symbols, index, ORDERED)
        for mode in (GALLERY_DEFAULT, GALLERY_TITLE, GALLERY_FULL):
            if mode != GALLERY_DEFAULT:
                sample_tap(emulator, "up", "Change gallery view during playback", count=CLOSE_SETTLE_FRAMES)
                require_state(emulator, symbols, index, True, "Change gallery view during playback")
                require_gallery_view(emulator, symbols, mode, catalog[index])
            previous = index
            index, _ = wait_for_playlist_advance(emulator, symbols, index, limit, len(catalog))
            if index != (previous + 1) % len(catalog):
                raise RuntimeError("Changing gallery view altered Ordered playback")
            require_gallery_view(emulator, symbols, mode, catalog[index])
        tap(emulator, "b", settle=CLOSE_SETTLE_FRAMES)
        require_state(emulator, symbols, index, False, "B stops playback in Full")
    else:
        for _ in range(2):
            tap(emulator, "up", settle=CLOSE_SETTLE_FRAMES)

    entry = catalog[index]
    full_frame = require_gallery_view(emulator, symbols, GALLERY_FULL, entry)
    for opener, overlay in (("start", BROWSER_OVERLAY), ("a", PLAYLIST_OVERLAY)):
        action = f"{opener} opens a menu from Full"
        sample_tap(emulator, opener, action, count=CLOSE_SETTLE_FRAMES)
        require_state(emulator, symbols, index, False, action, overlay=overlay)
        sample_tap(emulator, "b", "Return to Full from a menu", count=CLOSE_SETTLE_FRAMES)
        require_state(emulator, symbols, index, False, "B returns to Full from a menu")
        require_gallery_mode(emulator, symbols, GALLERY_FULL)
        if emulator.screen.image.convert("RGB").tobytes() != full_frame.tobytes():
            raise RuntimeError("Closing a menu did not restore the exact Full view")
    if entry.get("detail_dimensions"):
        tap(emulator, "down", settle=48)
        require_detail_view(emulator, symbols, index, False)
        tap(emulator, "b", settle=48)
        require_state(emulator, symbols, index, False, "B returns from Zoom to Full")
        require_gallery_mode(emulator, symbols, GALLERY_FULL)
        if emulator.screen.image.convert("RGB").tobytes() != full_frame.tobytes():
            raise RuntimeError("Leaving Zoom did not restore the exact Full view")
    if len(catalog) > 1:
        for button, target in (("right", (index + 1) % len(catalog)), ("left", index)):
            action = f"{button} browses in Full"
            sample_tap(emulator, button, action, count=CLOSE_SETTLE_FRAMES)
            require_state(emulator, symbols, target, False, action)
            require_gallery_view(emulator, symbols, GALLERY_FULL, catalog[target])

    tap(emulator, "up", settle=CLOSE_SETTLE_FRAMES)
    require_state(emulator, symbols, index, False, "Up opens Info before restoring Browse", page=ART_PAGE)
    tap(emulator, "up", settle=CLOSE_SETTLE_FRAMES)
    require_state(emulator, symbols, index, False, "Up restores Browse from Info")
    require_gallery_view(emulator, symbols, GALLERY_DEFAULT, entry)
    if index:
        jump_to_canvas(emulator, symbols, catalog, index, 0)
    print("Verified the three gallery views, their playback behavior, and return from Info, menus, and Zoom.")
    return views


def require_direction_repeat(emulator, button, observe, expected, action):
    previous = observe()
    changes = 0
    emulator.button_press(button)
    try:
        for _ in range(120):
            emulator.tick(render=False, sound=False)
            current = observe()
            if current == previous:
                continue
            if current != expected[changes]:
                raise RuntimeError(f"{action}: repeated to {current}, expected {expected[changes]}")
            changes += 1
            if changes == len(expected):
                break
            previous = current
        else:
            raise RuntimeError(f"{action}: a held button did not repeat")
    finally:
        emulator.button_release(button)
    for step in range(32):
        emulator.tick(render=step == 31, sound=False)
        if observe() != expected[-1]:
            raise RuntimeError(f"{action}: movement continued after release")


def verify_direction_repeats(emulator, symbols, catalog):
    gallery = emulator.screen.image.convert("RGB")
    open_gallery_browser(emulator, symbols, 0)
    browser_choice = lambda: menu_selection(emulator, GALLERY_BROWSE_CHOICES, "Gallery Browser")
    require_direction_repeat(emulator, "down", browser_choice, [1, 2], "Gallery Browser Down")
    require_direction_repeat(emulator, "up", browser_choice, [1, 0], "Gallery Browser Up")
    open_subject_picker(emulator, symbols, 0)
    subject_choice = lambda: int(window_text(emulator, 13).partition("/")[0]) - 1
    initial = subject_choice()
    count = len(BASEPAINT_GENRES)
    next_subject = (initial + 1) % count
    for forward, backward in (("down", "up"), ("right", "left")):
        require_direction_repeat(emulator, forward, subject_choice, [next_subject, (initial + 2) % count],
                                 f"Subject {forward}")
        require_direction_repeat(emulator, backward, subject_choice, [next_subject, initial], f"Subject {backward}")
    tap(emulator, "b")
    tap(emulator, "b", settle=CLOSE_SETTLE_FRAMES)

    choose_playlist(emulator, symbols, 0, ORDERED)
    playlist_choice = lambda: menu_selection(emulator, PLAYLIST_CHOICES, "Playlist")
    require_direction_repeat(emulator, "down", playlist_choice, [SHUFFLE, SAME_SUBJECT], "Playlist mode Down")
    bars = lambda: int(window_text(emulator, 15).split()[2])
    require_direction_repeat(emulator, "right", bars, [8, 16], "Playlist length Right")
    tap(emulator, "b", settle=CLOSE_SETTLE_FRAMES)

    tap(emulator, "select")
    page = lambda: state_value(emulator, symbols, PAGE_SYMBOL)
    require_direction_repeat(emulator, "right", page, [TUNE_PAGE, DATA_PAGE], "Info Right")
    require_direction_repeat(emulator, "left", page, [TUNE_PAGE, ART_PAGE], "Info Left")
    tap(emulator, "b", settle=CLOSE_SETTLE_FRAMES)

    count = len(catalog)
    if count > 1:
        index = lambda: state_value(emulator, symbols, INDEX_SYMBOL)
        require_direction_repeat(emulator, "right", index, [1, 2 % count], "Gallery Right")
        require_direction_repeat(emulator, "left", index, [1, 0], "Gallery Left")
    require_state(emulator, symbols, 0, False, "D-pad repeat test returns to Browse")
    require_artwork(emulator, gallery, "D-pad repeat test returns to Browse")
    print("Verified held D-pad repeat and release in menus and the gallery.")


def detail_position(emulator, symbols):
    if DETAIL_SCALE_SYMBOL in symbols:
        return tuple(int.from_bytes(bytes(emulator.memory[symbols[name] : symbols[name] + 2]), "little")
                     for name in (DETAIL_X_SYMBOL, DETAIL_Y_SYMBOL))
    return state_value(emulator, symbols, DETAIL_X_SYMBOL), state_value(emulator, symbols, DETAIL_Y_SYMBOL)


def require_detail_view(emulator, symbols, index, playing, *, scale=1):
    require_state(emulator, symbols, index, playing, "Detail keeps the same canvas and playlist")
    if not state_value(emulator, symbols, DETAIL_SYMBOL) or (emulator.memory[LCD_CONTROL] & 0x0a) != 0x08:
        raise RuntimeError("Detail did not select its artwork map and hide sidebar sprites")
    if DETAIL_SCALE_SYMBOL in symbols and state_value(emulator, symbols, DETAIL_SCALE_SYMBOL) != scale:
        raise RuntimeError(f"Detail did not enter scale {scale}")
    position = detail_position(emulator, symbols)
    if tuple(value & 255 for value in position) != (emulator.memory[0xff43], emulator.memory[0xff42]):
        raise RuntimeError("Detail coordinates and visible scroll registers disagree")
    return position


def pan_detail(emulator, symbols, direction, destination, *, edge=True):
    horizontal = direction in ("left", "right")
    axis = 0 if horizontal else 1
    step = 1 if direction in ("right", "down") else -1
    initial = previous = detail_position(emulator, symbols)
    emulator.button_press(direction)
    try:
        for _ in range(512):
            emulator.tick(render=False, sound=False)
            position = detail_position(emulator, symbols)
            if (position[1 - axis] != initial[1 - axis] or step * (position[axis] - previous[axis]) < 0
                    or step * (destination - position[axis]) < 0):
                raise RuntimeError(f"Detail pan {direction} moved outside its axis or bounds")
            if position[axis] == destination:
                break
            previous = position
        else:
            raise RuntimeError(f"Holding {direction} did not reach Detail coordinate {destination}")
        if edge:
            emulator.tick(8, render=False, sound=False)
            if detail_position(emulator, symbols) != position:
                raise RuntimeError(f"Detail pan {direction} continued past its edge")
    finally:
        emulator.button_release(direction)
    emulator.tick(10, render=True, sound=False)
    if detail_position(emulator, symbols) != position:
        raise RuntimeError(f"Detail pan {direction} continued after release")


def detail_pixels(emulator):
    return np.asarray(emulator.screen.image.convert("RGB"), dtype=np.uint8) >> 3


def require_zoomed_art(emulator, symbols, index, doubled, expected):
    actual = require_detail_view(emulator, symbols, index, False, scale=2)
    x, y = expected
    if actual != expected or not np.array_equal(detail_pixels(emulator), doubled[y : y + 144, x : x + 160]):
        raise RuntimeError(f"Zoom did not render a pixel-for-pixel 2× Detail crop at {expected}")


def verify_detail_zoom(emulator, symbols, index, entry, art, overview):
    side = len(art)
    native = require_detail_view(emulator, symbols, index, False)
    original = detail_pixels(emulator)
    tap(emulator, "select", settle=72)
    if side == 256:
        fit = detail_pixels(emulator)
        if entry.get("fit_dimensions") == [144, 144]:
            expected = (0, 0)
            margins = (fit[:, :8], fit[:, 152:])
            matches = hashlib.sha256(fit[:, 8:152].tobytes()).hexdigest() == entry["fit_rgb555_sha256"]
        else:
            expected = (240, 0)
            margins = (fit[:8], fit[136:], fit[:, :16], fit[:, 144:])
            matches = np.array_equal(fit[8:136, 16:144], artwork_pixels(overview))
        if (require_detail_view(emulator, symbols, index, False, scale=0) != expected or not matches
                or not all(np.all(edge == fit[0, 0]) for edge in margins)):
            raise RuntimeError(f"Day {entry['day']} Fit disagrees with the centered canvas artwork or viewport")
        pan_detail(emulator, symbols, "right", expected[0])
        pan_detail(emulator, symbols, "down", expected[1])
        if not np.array_equal(detail_pixels(emulator), fit):
            raise RuntimeError("Directional input changed the Fit artwork")
        if entry.get("fit_dimensions") == [144, 144]:
            print(f"Verified exact full-height 144×144 Fit artwork and eight-pixel margins for day {entry['day']}.")
        tap(emulator, "a", settle=72)
    if require_detail_view(emulator, symbols, index, False) != native or not np.array_equal(detail_pixels(emulator), original):
        raise RuntimeError("Fit did not preserve the previous 1× Detail position and pixels")

    doubled = art.repeat(2, axis=0).repeat(2, axis=1)
    start = (64, 72) if side == 144 else (2 * native[0] + 80, 2 * native[1] + 72)
    tap(emulator, "a", settle=72)
    require_zoomed_art(emulator, symbols, index, doubled, start)
    moved = (min(2 * side - 160, start[0] + 22), start[1])
    pan_detail(emulator, symbols, "right", moved[0], edge=False)
    require_zoomed_art(emulator, symbols, index, doubled, moved)
    tap(emulator, "select", settle=72)
    if side == 144:
        unzoomed, pixels = (0, 0), original
    else:
        x = min(96, max(0, (moved[0] // 2 - 40) & ~1))
        y = min(112, max(0, (moved[1] // 2 - 36) & ~1))
        unzoomed, pixels = (x, y), art[y : y + 144, x : x + 160]
    if (require_detail_view(emulator, symbols, index, False) != unzoomed
            or not np.array_equal(detail_pixels(emulator), pixels)):
        raise RuntimeError("Select did not restore 1× Detail around the zoomed source center")

    tap(emulator, "a", settle=72)
    pan_detail(emulator, symbols, "left", 0)
    pan_detail(emulator, symbols, "up", 0)
    require_zoomed_art(emulator, symbols, index, doubled, (0, 0))
    edge = (2 * side - 160, 2 * side - 144)
    pan_detail(emulator, symbols, "right", edge[0])
    pan_detail(emulator, symbols, "down", edge[1])
    require_zoomed_art(emulator, symbols, index, doubled, edge)
    print(f"Verified 2× Detail pixels, pan bounds and 1× camera restoration for a {side}-pixel canvas.")


def verify_detail_art(emulator, symbols, index, entry):
    width, height = entry["detail_dimensions"]
    overview = emulator.screen.image.convert("RGB")
    open_gallery_browser(emulator, symbols, index)
    original_menu = emulator.screen.image.convert("RGB")
    tap(emulator, "b", settle=CLOSE_SETTLE_FRAMES)
    tap(emulator, "down", settle=48)
    position = require_detail_view(emulator, symbols, index, False)
    if width == 144:
        if position != (0, 0):
            raise RuntimeError("A 144-pixel Detail image did not stay centered")
        before = detail_pixels(emulator)
        pan_detail(emulator, symbols, "right", 0)
        pan_detail(emulator, symbols, "down", 0)
        after = detail_pixels(emulator)
        if not np.array_equal(before, after) or not (np.all(after[:, :8] == after[0, 0])
                                                     and np.all(after[:, 152:] == after[0, 0])):
            raise RuntimeError("A 144-pixel Detail image moved or lost its eight-pixel side padding")
        art = after[:, 8:152]
    else:
        if position != (48, 56):
            raise RuntimeError("A 256-pixel Detail image did not open at its center")
        center = detail_pixels(emulator)
        pan_detail(emulator, symbols, "right", 64, edge=False)
        released = detail_pixels(emulator)
        art = np.empty((height, width, 3), dtype=np.uint8)
        covered = np.zeros((height, width), dtype=bool)
        pan_detail(emulator, symbols, "left", 0)
        for direction, limit in (("up", 0), ("right", 96), ("down", 112), ("left", 0)):
            pan_detail(emulator, symbols, direction, limit)
            x, y = require_detail_view(emulator, symbols, index, False)
            pixels = detail_pixels(emulator)
            region = np.s_[y : y + 144, x : x + 160]
            overlap = covered[region]
            if not np.array_equal(art[region][overlap], pixels[overlap]):
                raise RuntimeError("Overlapping Detail views disagree after panning")
            art[region] = pixels
            covered[region] = True
        if not covered.all() or not np.array_equal(center, art[56:200, 48:208]):
            raise RuntimeError("Detail corners did not reconstruct the source canvas and its center")
        if not np.array_equal(released, art[56:200, 64:224]):
            raise RuntimeError("Releasing the D-pad mid-pan did not preserve the exact Detail viewport")
    if hashlib.sha256(art.tobytes()).hexdigest() != entry["detail_rgb555_sha256"]:
        raise RuntimeError(f"Day {entry['day']} Detail disagrees with the native RGB555 artwork hash")
    if DETAIL_SCALE_SYMBOL in symbols:
        verify_detail_zoom(emulator, symbols, index, entry, art, overview)
    tap(emulator, "b", settle=48)
    require_state(emulator, symbols, index, False, "B returns to the same canvas overview")
    if state_value(emulator, symbols, DETAIL_SYMBOL) or emulator.screen.image.convert("RGB").tobytes() != overview.tobytes():
        raise RuntimeError("B did not restore the exact canvas overview")
    open_gallery_browser(emulator, symbols, index)
    if emulator.screen.image.convert("RGB").tobytes() != original_menu.tobytes():
        raise RuntimeError("Detail changed the restored Gallery Browser tiles or colors")
    tap(emulator, "b", settle=CLOSE_SETTLE_FRAMES)
    require_state(emulator, symbols, index, False, "Close restored Gallery Browser after Detail")
    print(f"Verified 1:1 Detail pixels and return to Browse for day {entry['day']} ({width}×{height}).")


def verify_detail(emulator, symbols, catalog, limit):
    for name in (DETAIL_SYMBOL, DETAIL_X_SYMBOL, DETAIL_Y_SYMBOL):
        if name not in symbols:
            raise RuntimeError(f"Detail build is missing fixed-WRAM symbol {name!r}")
    representatives = {}
    for index, entry in enumerate(catalog):
        geometry = (entry["detail_dimensions"][0], entry.get("fit_dimensions") is not None)
        representatives.setdefault(geometry, index)
    current = 0
    for index in representatives.values():
        jump_to_canvas(emulator, symbols, catalog, current, index)
        verify_detail_art(emulator, symbols, index, catalog[index])
        current = index

    if len(catalog) > 1:
        choose_playlist(emulator, symbols, current, ORDERED)
        start_playlist(emulator, symbols, current, ORDERED)
        remaining = state_value(emulator, symbols, QUEUE_BARS_SYMBOL)
        queued = state_value(emulator, symbols, QUEUE_SYMBOL)
        overview = emulator.screen.image.convert("RGB")
        tap(emulator, "down", settle=48)
        scale = 1
        if DETAIL_SCALE_SYMBOL in symbols:
            tap(emulator, "a", settle=72)
            scale = 2
        position = require_detail_view(emulator, symbols, current, True, scale=scale)
        audio = capture_audio(emulator, 2.0).astype(np.int16)
        emulator.tick(limit, render=False, sound=False)
        if (np.ptp(audio, axis=0).max() < 2 or require_detail_view(emulator, symbols, current, True, scale=scale) != position
                or state_value(emulator, symbols, QUEUE_BARS_SYMBOL) != remaining
                or state_value(emulator, symbols, QUEUE_SYMBOL) != queued):
            raise RuntimeError("Detail interrupted music, moved while idle, or advanced the playlist queue")
        tap(emulator, "b", settle=48)
        require_state(emulator, symbols, current, True, "B leaves Detail without stopping the playlist")
        if state_value(emulator, symbols, DETAIL_SYMBOL) or emulator.screen.image.convert("RGB").tobytes() != overview.tobytes():
            raise RuntimeError("Leaving Detail did not restore the playing overview")
        current, _ = wait_for_playlist_advance(emulator, symbols, current, limit, len(catalog))
        if current != queued:
            raise RuntimeError("The playlist did not resume its original next canvas after Detail")
        tap(emulator, "b")
        print("Verified audible music and paused playlist count in Detail, then playback resumed.")
    jump_to_canvas(emulator, symbols, catalog, current, 0)


def set_subject_choice(emulator, counts, initial, selection, *, active=None):
    steps = (selection - initial) % len(BASEPAINT_GENRES)
    for _ in range(steps):
        tap(emulator, "down")
    require_subject_choice(emulator, counts, selection, active=active)


def verify_filtered_playlists(emulator, symbols, catalog, members, limit):
    anchor = current = members[0]
    count = len(catalog)
    for mode in (ORDERED, SHUFFLE):
        choose_playlist(emulator, symbols, current, mode)
        start_playlist(emulator, symbols, current, mode)
        if len(members) == 1:
            verify_audible_hold(emulator, symbols, current, limit, "Playlist holds the only matching canvas")
        elif mode == ORDERED:
            for target in [*members[1:], anchor]:
                current, _ = wait_for_playlist_advance(emulator, symbols, current, limit, count)
                if current != target:
                    raise RuntimeError("Ordered left the filter or skipped a matching canvas")
        else:
            unseen = set(members) - {current}
            for _ in range(len(members) - 1):
                current, _ = wait_for_playlist_advance(emulator, symbols, current, limit, count)
                if current not in unseen:
                    raise RuntimeError("Shuffle left the filter or repeated a matching canvas")
                unseen.remove(current)
        tap(emulator, "b")
        require_state(emulator, symbols, current, False, "B stops the filtered playlist")
    return current


def verify_gallery_subject_filter(emulator, symbols, catalog, limit):
    groups = {}
    for index, entry in enumerate(catalog):
        subject = entry.get("rom_subject_id")
        if subject not in (None, ALL_SUBJECTS) and entry.get("subject") in BASEPAINT_GENRES:
            groups.setdefault(subject, []).append(index)
    groups = dict(sorted(groups.items()))
    counts = {catalog[members[0]]["subject"]: len(members) for members in groups.values()}
    initial_artwork = emulator.screen.image.convert("RGB")
    open_gallery_browser(emulator, symbols, 0)
    require_gallery_scope(emulator, symbols, ALL_SUBJECTS, len(catalog))
    require_browser_scope(emulator, "ALL CANVASES", len(catalog))
    browser_frame = emulator.screen.image.convert("RGB")
    initial_subject = catalog[0].get("subject")
    initial = BASEPAINT_GENRES.index(initial_subject) if initial_subject in BASEPAINT_GENRES else 0
    open_subject_picker(emulator, symbols, 0)
    count_genres = len(BASEPAINT_GENRES)
    for offset in range(count_genres):
        selected = (initial + offset) % count_genres
        require_subject_choice(emulator, counts, selected)
        if not counts.get(BASEPAINT_GENRES[selected]):
            tap(emulator, "a")
            require_state(emulator, symbols, 0, False, "A cannot apply an unavailable genre", overlay=SUBJECT_OVERLAY)
            require_gallery_scope(emulator, symbols, ALL_SUBJECTS, len(catalog))
            require_subject_choice(emulator, counts, selected)
        tap(emulator, "down")
    require_subject_choice(emulator, counts, initial)
    tap(emulator, "up")
    require_subject_choice(emulator, counts, (initial - 1) % count_genres)
    subject_frame = emulator.screen.image.convert("RGB")
    tap(emulator, "b")
    require_state(emulator, symbols, 0, False, "B returns from Subjects to Gallery Browser", overlay=BROWSER_OVERLAY)
    require_gallery_scope(emulator, symbols, ALL_SUBJECTS, len(catalog))
    tap(emulator, "b", settle=CLOSE_SETTLE_FRAMES)
    require_state(emulator, symbols, 0, False, "B closes Gallery Browser")
    require_artwork(emulator, initial_artwork, "Leaving the subject list restores the original palette and canvas")
    print(f"Verified all {count_genres} genres, counts and disabled styles, with {len(counts)} available in this ROM.")
    if not groups:
        return [("Gallery Browser", browser_frame), ("Browse by Subject", subject_frame)]

    picks = similar_lists(catalog)
    subjects = [subject for subject, members in groups.items() if len(members) > 1 and 0 not in members] or list(groups)
    selection = next((subject for subject in subjects if any(
        0 < len(set(picks[anchor]) & set(groups[subject])) < len(picks[anchor]) for anchor in groups[subject]
    )), subjects[0])
    members = groups[selection]
    genre = catalog[members[0]]["subject"]
    choice = BASEPAINT_GENRES.index(genre)
    label = genre.upper()

    open_gallery_browser(emulator, symbols, 0)
    open_subject_picker(emulator, symbols, 0)
    set_subject_choice(emulator, counts, initial, choice)
    subject_frame = emulator.screen.image.convert("RGB")
    tap(emulator, "a", settle=CLOSE_SETTLE_FRAMES)
    require_state(emulator, symbols, members[0], False, "A applies the selected subject")
    require_gallery_scope(emulator, symbols, selection, len(members))
    tap(emulator, "left")
    require_state(emulator, symbols, members[-1], False, "Left wraps to the final matching canvas")
    for index in [*members, members[0]]:
        tap(emulator, "right")
        require_state(emulator, symbols, index, False, "Browse crosses only matching canvases and wraps")
        require_canvas_art(emulator.screen.image.convert("RGB"), catalog[index])

    if len(members) > 1:
        verify_subject_playback(emulator, symbols, catalog, members[0], members[1:], limit)
    current = verify_filtered_playlists(emulator, symbols, catalog, members, limit)
    anchor = next((index for index in members if 0 < len(set(picks[index]) & set(members)) < len(picks[index])), members[0])
    jump_to_canvas(emulator, symbols, catalog, current, anchor)
    require_gallery_scope(emulator, symbols, selection, len(members))
    eligible = [index for index in picks[anchor] if index in members]
    choose_playlist(emulator, symbols, anchor, SIMILAR)
    require_similar_menu(emulator, len(eligible))
    current = anchor
    if eligible:
        start_playlist(emulator, symbols, anchor, SIMILAR)
        for target in eligible:
            current = advance_similar(emulator, symbols, catalog, current, target, limit)
    else:
        tap(emulator, "a")
        require_state(emulator, symbols, current, False, "Similar cannot start without matching picks", overlay=PLAYLIST_OVERLAY)
    tap(emulator, "b", settle=CLOSE_SETTLE_FRAMES)
    require_state(emulator, symbols, current, False, "B stops or closes the filtered Similar playlist")

    filtered_artwork = emulator.screen.image.convert("RGB")
    open_gallery_browser(emulator, symbols, current)
    require_browser_scope(emulator, label, len(members))
    open_subject_picker(emulator, symbols, current)
    require_subject_choice(emulator, counts, choice, active=genre)
    unavailable = next((i for i, name in enumerate(BASEPAINT_GENRES) if not counts.get(name)), None)
    if unavailable is not None:
        set_subject_choice(emulator, counts, choice, unavailable, active=genre)
        tap(emulator, "a")
        require_state(emulator, symbols, current, False, "An unavailable genre preserves the active filter",
                      overlay=SUBJECT_OVERLAY)
        require_gallery_scope(emulator, symbols, selection, len(members))
    tap(emulator, "start", settle=CLOSE_SETTLE_FRAMES)
    require_state(emulator, symbols, current, False, "Start closes the subject picker")
    require_gallery_scope(emulator, symbols, selection, len(members))
    require_artwork(emulator, filtered_artwork, "Leaving the subject list restores the filtered canvas")
    open_gallery_browser(emulator, symbols, current)
    tap(emulator, "down")
    tap(emulator, "down")
    if menu_selection(emulator, GALLERY_BROWSE_CHOICES, "Gallery Browser") != 2:
        raise RuntimeError("Gallery Browser did not highlight All Canvases")
    tap(emulator, "a", settle=CLOSE_SETTLE_FRAMES)
    require_state(emulator, symbols, current, False, "All Canvases preserves the current canvas")
    require_gallery_scope(emulator, symbols, ALL_SUBJECTS, len(catalog))

    outside = next((index for index in range(len(catalog)) if index not in members), None)
    if outside is not None:
        open_gallery_browser(emulator, symbols, current)
        open_subject_picker(emulator, symbols, current)
        require_subject_choice(emulator, counts, choice)
        tap(emulator, "a", settle=CLOSE_SETTLE_FRAMES)
        require_state(emulator, symbols, current, False, "Filtering keeps the current matching canvas")
        jump_to_canvas(emulator, symbols, catalog, current, outside)
        require_gallery_scope(emulator, symbols, ALL_SUBJECTS, len(catalog))
        current = outside
    jump_to_canvas(emulator, symbols, catalog, current, 0)
    print(f"Verified the {label} gallery scope, its playlist membership, and restoration of All Canvases.")
    return [("Gallery Browser", browser_frame), ("Browse by Subject", subject_frame)]


def advance_similar(emulator, symbols, catalog, current, target, limit):
    actual, _ = wait_for_playlist_advance(emulator, symbols, current, limit, len(catalog))
    day = catalog[target]["day"]
    if actual != target:
        raise RuntimeError(f"Similar Canvases selected day {catalog[actual]['day']}, expected day {day}")
    require_canvas_art(emulator.screen.image.convert("RGB"), catalog[target])
    return target


def verify_similar_loop(emulator, symbols, catalog, lists, anchor, limit):
    picks = lists[anchor]
    frame = choose_playlist(emulator, symbols, anchor, SIMILAR)
    require_similar_menu(emulator, len(picks))
    frames = [("Similar Canvases", frame)]
    start_playlist(emulator, symbols, anchor, SIMILAR)

    current = anchor
    for target in [*picks, picks[0]]:
        current = advance_similar(emulator, symbols, catalog, current, target, limit)
    print(f"Verified published Similar order and unchanged anchor for day {catalog[anchor]['day']}.")

    # Use an adjacent canvas whose first pick differs from the old anchor's
    # next pick so the transition demonstrates a re-anchor.
    for offset in range(len(picks)):
        old_next = picks[(offset + 1) % len(picks)]
        neighbors = (("right", (current + 1) % len(catalog)), ("left", (current - 1) % len(catalog)))
        manual = next(((button, index) for button, index in neighbors
                       if index != anchor and lists[index] and lists[index][0] != old_next), None)
        if manual is not None:
            break
        current = advance_similar(emulator, symbols, catalog, current, old_next, limit)
    if manual is not None:
        button, new_anchor = manual
        tap(emulator, button)
        require_state(emulator, symbols, new_anchor, True, "Manual Browse re-anchors Similar Canvases")
        current = advance_similar(emulator, symbols, catalog, new_anchor, lists[new_anchor][0], limit)
        print(f"Verified Similar Canvases re-anchors to day {catalog[new_anchor]['day']} after manual Browse.")
    tap(emulator, "b")
    require_state(emulator, symbols, current, False, "B stops Similar Canvases")
    return current, frames


def verify_similar_playlist(emulator, symbols, catalog, limit):
    lists = similar_lists(catalog)
    anchor = next((index for index, picks in enumerate(lists) if len(picks) > 1), None)
    current = 0
    frames = []
    if anchor is not None:
        jump_to_canvas(emulator, symbols, catalog, current, anchor)
        current, frames = verify_similar_loop(emulator, symbols, catalog, lists, anchor, limit)

    single = next((index for index, picks in enumerate(lists) if len(picks) == 1), None)
    if single is not None:
        jump_to_canvas(emulator, symbols, catalog, current, single)
        frame = choose_playlist(emulator, symbols, single, SIMILAR)
        require_similar_menu(emulator, 1)
        frames.append(("One Included Day", frame))
        start_playlist(emulator, symbols, single, SIMILAR)
        current = advance_similar(emulator, symbols, catalog, single, lists[single][0], limit)
        verify_audible_hold(emulator, symbols, current, limit, "The only included recommendation remains active")
        right = (current + 1) % len(catalog)
        if lists[right]:
            tap(emulator, "right")
            require_state(emulator, symbols, right, True, "Manual Browse re-anchors a one-pick Similar playlist")
            current = advance_similar(emulator, symbols, catalog, right, lists[right][0], limit)
        tap(emulator, "b")
        require_state(emulator, symbols, current, False, "B stops Similar Canvases after the one-pick hold")
        print(f"Verified the one-pick Similar playlist for day {catalog[single]['day']} holds and keeps sounding.")

    empty = next((index for index, picks in enumerate(lists) if not picks), None)
    if empty is not None:
        jump_to_canvas(emulator, symbols, catalog, current, empty)
        frame = choose_playlist(emulator, symbols, empty, SIMILAR)
        require_similar_menu(emulator, 0)
        frames.append(("No Included Days", frame))
        tap(emulator, "a")
        require_state(emulator, symbols, empty, False, "Similar Canvases stays open without picks", overlay=PLAYLIST_OVERLAY)
        tap(emulator, "b", settle=CLOSE_SETTLE_FRAMES)
        require_state(emulator, symbols, empty, False, "B closes the empty Similar menu")
        print(f"Verified the empty Similar menu cannot start for day {catalog[empty]['day']}.")
    return frames


def open_tune_card(emulator, symbols, index, *, playing=False):
    tap(emulator, "select")
    require_state(emulator, symbols, index, playing, "Select opens Art before Tune", page=ART_PAGE)
    tap(emulator, "right")
    require_state(emulator, symbols, index, playing, "Right opens Tune", page=TUNE_PAGE)


def close_tune_card(emulator, symbols, index, *, playing=False):
    tap(emulator, "b", settle=CLOSE_SETTLE_FRAMES)
    require_state(emulator, symbols, index, playing, "B returns from Tune to the canvas")


def require_tune_source(emulator, entry, *, alternate=False):
    if entry.get("alternate_track") != "lofi":
        if window_text(emulator, 1) != "LIVE CHIPTUNE" or window_text(emulator, 15).startswith("A:"):
            raise RuntimeError(f"Day {entry['day']} exposes a tune switch without an alternate track")
        return

    expected = ("PRYN BEAT 2", "A: GENERATED") if alternate else ("GENERATED TUNE", "A: BEAT 2")
    actual = (window_text(emulator, 1), window_text(emulator, 15))
    if actual != expected:
        raise RuntimeError(f"Day {entry['day']} Tune displays {actual}, expected {expected}")

    tempo = 75 if alternate else entry["music_profile"]["tempo"]
    row = info_row_tiles(emulator, 4)
    digits = [TALL_0 + int(digit) * 2 for digit in str(tempo)]
    if row[7 : 7 + len(digits)] != digits:
        raise RuntimeError(f"Day {entry['day']} Tune did not render {tempo} BPM")
    if alternate:
        details = (window_text(emulator, row).split() for row in (9, 11, 13))
        if list(details) != [["MIX", "KEYS/DRUMS"], ["GROOVE", "STRAIGHT"], ["VOICES", "4"]]:
            raise RuntimeError("Pryn Beat 2 should display keys/drums, a straight groove, and four voices")


def verify_unflagged_tune(emulator, symbols, index, entry):
    open_tune_card(emulator, symbols, index)
    require_tune_source(emulator, entry)
    before = emulator.screen.image.convert("RGB")
    tap(emulator, "a")
    require_state(emulator, symbols, index, False, "A leaves an unflagged Tune card unchanged", page=TUNE_PAGE)
    require_tune_source(emulator, entry)
    if emulator.screen.image.convert("RGB").tobytes() != before.tobytes():
        raise RuntimeError(f"A changed the Tune card of unflagged day {entry['day']}")
    close_tune_card(emulator, symbols, index)


def verify_tune_choices(emulator, symbols, args):
    catalog = args.canvases
    current = state_value(emulator, symbols, INDEX_SYMBOL)
    unflagged = next((index for index in range(len(catalog)) if index not in args.alternates), None)
    if not args.alternates:
        verify_unflagged_tune(emulator, symbols, current, catalog[current])
        return None

    comparison = None
    for index in args.alternates:
        entry = catalog[index]
        jump_to_canvas(emulator, symbols, catalog, current, index)
        tap(emulator, "select")
        require_state(emulator, symbols, index, False, "Select opens Art before the alternate test", page=ART_PAGE)
        tap(emulator, "a")
        require_state(emulator, symbols, index, False, "A only switches tracks on Tune", page=ART_PAGE)
        tap(emulator, "right")
        require_state(emulator, symbols, index, False, "Right opens the default Generated Tune", page=TUNE_PAGE)
        require_tune_source(emulator, entry)
        generated_frame = emulator.screen.image.convert("RGB")
        generated_audio = capture_audio(emulator, args.seconds)

        tap(emulator, "a")
        require_state(emulator, symbols, index, False, "A switches to Pryn Beat 2 on Tune", page=TUNE_PAGE)
        require_tune_source(emulator, entry, alternate=True)
        alternate_frame = emulator.screen.image.convert("RGB")
        alternate_audio = capture_audio(emulator, args.seconds)
        if np.array_equal(generated_audio, alternate_audio) or any(
            np.ptp(samples.astype(np.int16), axis=0).max() < 2 for samples in (generated_audio, alternate_audio)
        ):
            raise RuntimeError(f"Day {entry['day']} did not produce two distinct audible tracks")
        if comparison is None:
            labels = (f"Day {entry['day']} Generated", f"Day {entry['day']} Pryn Beat 2")
            comparison = labels, (generated_frame, alternate_frame), (generated_audio, alternate_audio)

        tap(emulator, "right")
        require_state(emulator, symbols, index, False, "Right opens Why", page=DATA_PAGE)
        tap(emulator, "a")
        require_state(emulator, symbols, index, False, "A does not switch the tune on Why", page=DATA_PAGE)
        tap(emulator, "left")
        require_tune_source(emulator, entry, alternate=True)
        close_tune_card(emulator, symbols, index)

        if unflagged is not None:
            jump_to_canvas(emulator, symbols, catalog, index, unflagged)
            verify_unflagged_tune(emulator, symbols, unflagged, catalog[unflagged])
            jump_to_canvas(emulator, symbols, catalog, unflagged, index)
        open_tune_card(emulator, symbols, index)
        require_tune_source(emulator, entry, alternate=True)
        tap(emulator, "a")
        require_state(emulator, symbols, index, False, "A restores Generated Tune", page=TUNE_PAGE)
        require_tune_source(emulator, entry)
        tap(emulator, "a")
        require_tune_source(emulator, entry, alternate=True)
        close_tune_card(emulator, symbols, index)
        if len(catalog) > 1:
            previous = (index - 1) % len(catalog)
            jump_to_canvas(emulator, symbols, catalog, index, previous)
            choose_playlist(emulator, symbols, previous, ORDERED)
            start_playlist(emulator, symbols, previous, ORDERED)
            actual, _ = wait_for_playlist_advance(emulator, symbols, previous, args.playlist_frame_limit, len(catalog))
            if actual != index:
                raise RuntimeError(f"Ordered did not reach alternate-track day {entry['day']}")
            open_tune_card(emulator, symbols, index, playing=True)
            require_tune_source(emulator, entry, alternate=True)
            close_tune_card(emulator, symbols, index, playing=True)
            tap(emulator, "b")
            require_state(emulator, symbols, index, False, "B stops Ordered after checking the alternate")
        current = index
        print(f"Verified Day {entry['day']} Generated default, both Tune switches and Pryn Beat 2 persistence when revisited.")
    return comparison


def require_title_state(emulator, symbols, screen, selection, action):
    actual = tuple(state_value(emulator, symbols, key) for key in (TITLE_SYMBOL, TITLE_SCREEN_SYMBOL, TITLE_SELECTION_SYMBOL))
    if actual != (1, screen, selection):
        raise RuntimeError(f"{action}: got title state {actual}")


def title_row_tiles(emulator, row):
    address = TITLE_MAP + row * 32
    return emulator.memory[0, address : address + 20]


def title_text(emulator, row, *, left=0):
    return "".join(INFO_GLYPHS.get(tile - TITLE_FONT_FIRST, " ")
                   for tile in title_row_tiles(emulator, row)[left:]).split()


def require_title_covers(emulator, symbols, catalog):
    subjects = {entry.get("rom_subject_id") for entry in catalog} - {None, ALL_SUBJECTS}
    cover_count = state_value(emulator, symbols, TITLE_COVER_COUNT_SYMBOL)
    if cover_count != len(subjects):
        raise RuntimeError(f"Title cover count {cover_count} disagrees with the {len(subjects)} included subjects")
    if cover_count:
        title_cover_row(emulator)


def title_cover_row(emulator):
    expected = list(range(TITLE_LABEL_FIRST, TITLE_LABEL_FIRST + 20))
    for label_row, cover_row in TITLE_COVER_ROWS_BY_LABEL.items():
        if title_row_tiles(emulator, label_row) == expected:
            return cover_row
    raise RuntimeError("Title menu accepted input before committing its cover labels")


def require_title_art(emulator, symbols, title, intro):
    logo = np.asarray(title.crop((20, 4, 140, 44)), dtype=np.uint8)
    if intro is None or max(title.getpixel((0, 0))) > 24 or np.all(logo >= 200, axis=2).sum() < 80:
        raise RuntimeError("The blue title intro or white logo did not render")
    cover_count = state_value(emulator, symbols, TITLE_COVER_COUNT_SYMBOL)
    if cover_count:
        top = title_cover_row(emulator) * 8
        left_edges = (56,) if cover_count == 1 else (32, 88)
        extents = ((left, top, left + 40, top + 40) for left in left_edges)
        if any(title.crop(extent).getcolors(1) is not None for extent in extents):
            raise RuntimeError("Title cover artwork did not render in its thumbnail region")
    elif title.crop((0, 112, 160, 144)).getcolors(1) != [(160 * 32, title.getpixel((0, 0)))]:
        raise RuntimeError("A title with no subjects displayed stale covers or labels")


def require_title_options(emulator, symbols, enabled, bars_index):
    bars = PLAYLIST_LENGTHS[bars_index]
    music = "ON" if enabled else "OFF"
    selection = state_value(emulator, symbols, TITLE_SELECTION_SYMBOL)
    cursors = [INFO_GLYPHS.get(title_row_tiles(emulator, row)[0] - TITLE_FONT_FIRST)
               for row in (8, 10)]
    if (title_text(emulator, 6) != ["OPTIONS"]
            or title_text(emulator, 8, left=1) != ["MUSIC", music]
            or title_text(emulator, 10, left=1) != ["SLIDESHOW", "BARS", str(bars)]
            or [i for i, cursor in enumerate(cursors) if cursor == ">"] != [selection]
            or title_text(emulator, 16) != ["B:", "BACK"]):
        raise RuntimeError(f"Startup Options did not display Music {music} and {bars} bars")
    if (state_value(emulator, symbols, MUSIC_ENABLED_SYMBOL) != enabled
            or state_value(emulator, symbols, PLAYLIST_LENGTH_SYMBOL) != bars_index):
        raise RuntimeError("Displayed startup settings disagree with the selected options")


def enter_title_gallery(emulator, symbols):
    tap(emulator, "start", settle=96)
    if state_value(emulator, symbols, TITLE_SYMBOL):
        raise RuntimeError("Start did not leave the title screen")
    require_state(emulator, symbols, 0, False, "Start opens the first gallery canvas")


def verify_title_options(emulator, symbols, catalog, limit, title_frame):
    tap(emulator, "down")
    require_title_state(emulator, symbols, TITLE_MENU, 1, "Down highlights Options")
    tap(emulator, "a")
    require_title_state(emulator, symbols, TITLE_OPTIONS, 0, "A opens Options on Music")
    require_title_options(emulator, symbols, 1, 0)
    default_options = emulator.screen.image.convert("RGB")
    tap(emulator, "right")
    require_title_options(emulator, symbols, 0, 0)
    tap(emulator, "a")
    require_title_options(emulator, symbols, 1, 0)
    tap(emulator, "a")
    require_title_options(emulator, symbols, 0, 0)
    tap(emulator, "down")
    require_title_state(emulator, symbols, TITLE_OPTIONS, 1, "Down highlights Slideshow Bars")
    tap(emulator, "left")
    require_title_options(emulator, symbols, 0, len(PLAYLIST_LENGTHS) - 1)
    tap(emulator, "right")
    require_title_options(emulator, symbols, 0, 0)
    tap(emulator, "right")
    require_title_options(emulator, symbols, 0, 1)
    options_frame = emulator.screen.image.convert("RGB")
    if options_frame.tobytes() == default_options.tobytes():
        raise RuntimeError("Changing startup options did not update the visible screen")
    tap(emulator, "b")
    require_title_state(emulator, symbols, TITLE_MENU, 1, "B returns to the title menu")
    require_title_covers(emulator, symbols, catalog)
    banner = (0, 0, 160, 56)
    if emulator.screen.image.convert("RGB").crop(banner).tobytes() != title_frame.crop(banner).tobytes():
        raise RuntimeError("Returning from Options changed the title artwork")
    tap(emulator, "up")
    require_title_state(emulator, symbols, TITLE_MENU, 0, "Up highlights Start")
    enter_title_gallery(emulator, symbols)
    require_canvas_art(emulator.screen.image.convert("RGB"), catalog[0])
    if np.ptp(capture_audio(emulator, 1.0).astype(np.int16), axis=0).max() >= 2:
        raise RuntimeError("Music Off still left audible gallery output")
    choose_playlist(emulator, symbols, 0, ORDERED)
    require_playlist_duration(emulator, 8)
    start_playlist(emulator, symbols, 0, ORDERED)
    if len(catalog) > 1:
        wait_for_playlist_bars(emulator, symbols, 0, 1, 8, limit)
    if np.ptp(capture_audio(emulator, 1.0).astype(np.int16), axis=0).max() >= 2:
        raise RuntimeError("Slideshow playback ignored the Music Off setting")
    return options_frame


def boot_gallery(emulator, symbols, args, *, inspect_title=False):
    if TITLE_SYMBOL not in symbols:
        emulator.tick(200, render=True, sound=False)
        require_state(emulator, symbols, 0, False, "Boot into Browse")
        return []

    intro = None
    for _ in range(600):
        emulator.tick(render=inspect_title, sound=False)
        if not state_value(emulator, symbols, TITLE_SYMBOL):
            continue
        screen = state_value(emulator, symbols, TITLE_SCREEN_SYMBOL)
        if screen == TITLE_MENU:
            break
        if inspect_title and screen == TITLE_DROP:
            frame = emulator.screen.image.convert("RGB")
            red, green, blue = frame.getpixel((0, 0))
            if blue > 64 and blue > max(red, green) * 1.3:
                intro = frame
    else:
        raise RuntimeError("The title menu did not appear after startup")
    emulator.tick(render=True, sound=False)
    require_title_state(emulator, symbols, TITLE_MENU, 0, "Title opens with Start selected")
    require_title_covers(emulator, symbols, args.canvases)
    frames = []
    if inspect_title:
        title = emulator.screen.image.convert("RGB")
        require_title_art(emulator, symbols, title, intro)
        checkpoint = io.BytesIO()
        emulator.save_state(checkpoint)
        options = verify_title_options(emulator, symbols, args.canvases, args.playlist_frame_limit, title)
        frames = [("Title intro", intro), ("Title menu", title), ("Startup Options", options)]
        checkpoint.seek(0)
        emulator.load_state(checkpoint)
        emulator.tick(TAP_FRAMES, render=True, sound=False)
        require_title_state(emulator, symbols, TITLE_MENU, 0, "Return to default title settings")
        if state_value(emulator, symbols, MUSIC_ENABLED_SYMBOL) != 1 or state_value(emulator, symbols, PLAYLIST_LENGTH_SYMBOL):
            raise RuntimeError("Default Music On and four-bar playback did not restore")
        print("Verified title artwork, Options rendering, muted playback and inherited slideshow length.")
    enter_title_gallery(emulator, symbols)
    return frames


def visible_tune_profile(entry):
    profile = entry["music_profile"]
    return (profile["tempo"], profile["tonic"], profile["mode"], profile["groove"],
            min(profile["density"], 2), entry.get("alternate_track"))


def capture_gallery(args):
    with args.rom.open("rb") as rom_file:
        rom_file.seek(0x143)
        if rom_file.read(1) not in (b"\x80", b"\xc0"):
            raise ValueError(f"{args.rom} does not declare Game Boy Color support")
    symbols = wram_symbols(args.symbols)
    emulator = PyBoy(str(args.rom), window="null", cgb=True, sound_emulated=True,
                     sound_volume=100, sound_sample_rate=48000)
    emulator.set_emulation_speed(0)
    catalog = args.canvases
    last = len(catalog) - 1
    info_cases = set(args.anchors) | set(args.samples)
    info_cases.add(max(range(len(catalog)), key=lambda index: len(catalog[index]["title"])))
    for field in ("artists", "minted", "placements"):
        missing = next((index for index, entry in enumerate(catalog) if entry.get(field) is None), None)
        if missing is not None:
            info_cases.add(missing)

    try:
        startup_frames = boot_gallery(emulator, symbols, args, inspect_title=True)
        verify_transient_frames(emulator, symbols, catalog)
        mode_frames = []
        if GALLERY_MODE_SYMBOL in symbols:
            mode_frames = verify_gallery_modes(emulator, symbols, catalog, args.playlist_frame_limit)
        if DETAIL_SYMBOL in symbols:
            verify_direction_repeats(emulator, symbols, catalog)
        if args.supports_detail:
            verify_detail(emulator, symbols, catalog, args.playlist_frame_limit)
        tap(emulator, "left")
        require_state(emulator, symbols, last, False, "Left wraps first to last")
        tap(emulator, "right")
        require_state(emulator, symbols, 0, False, "Right wraps last to first")

        gallery_frames = {}
        info_frames = {}
        clips = {}
        tested_hashes = []
        for index, entry in enumerate(catalog):
            day = entry["day"]
            if index:
                tap(emulator, "right")
            require_state(emulator, symbols, index, False, f"Browse to day {day}")
            frame = emulator.screen.image.convert("RGB")
            tested_hashes.append(require_canvas_art(frame, entry))

            if index == 0:
                first_frame = frame
            if index in args.samples:
                gallery_frames[index] = frame
                clips[index] = capture_audio(emulator, args.seconds)
                require_state(emulator, symbols, index, False, f"Remain on day {day} in Browse")
            if index in info_cases:
                pages = capture_info(emulator, symbols, index, entry, frame)
                if index in args.samples:
                    info_frames[index] = pages
            if index in args.anchors:
                verify_slideshow_pause(emulator, symbols, index, frame, args.playlist_frame_limit, len(catalog),
                                       catalog[(index + 1) % len(catalog)])
                tap(emulator, "left")
                require_state(emulator, symbols, index, False, f"Browse returns to day {day}")
                require_artwork(emulator, frame, f"Browse returns to day {day}")

        tap(emulator, "right")
        require_state(emulator, symbols, 0, False, "Right wraps after browsing the entire catalog")
        require_artwork(emulator, first_frame, "Right wraps after browsing the entire catalog")

        emulator.tick(args.playlist_frame_limit, render=False, sound=False)
        require_state(emulator, symbols, 0, False, "Browse stays put beyond the slideshow interval")
        choose_playlist(emulator, symbols, 0, ORDERED)
        start_playlist(emulator, symbols, 0, ORDERED)
        info_button = "select" if GALLERY_MODE_SYMBOL in symbols else "up"
        tap(emulator, info_button)
        require_state(emulator, symbols, 0, True, f"{info_button} opens Info", page=ART_PAGE)
        tap(emulator, "b", settle=CLOSE_SETTLE_FRAMES)
        require_state(emulator, symbols, 0, True, "B closes Info without stopping Slideshow")
        tap(emulator, "b")
        require_state(emulator, symbols, 0, False, "B stops playback in the gallery")
        day_frames = verify_day_picker(emulator, symbols, catalog, first_frame)
        verify_playlist_durations(emulator, symbols, catalog, args.playlist_frame_limit)
        verify_ordered_cycle(emulator, symbols, catalog, args.playlist_frame_limit)
        shuffle_frame = verify_shuffle(emulator, symbols, catalog, args.playlist_frame_limit)
        navigation_frames = startup_frames + mode_frames + list(zip(("Jump to Day", "Last Available Day", "Shuffle"),
                                                                    (*day_frames, shuffle_frame)))
        navigation_frames.extend(verify_gallery_subject_filter(emulator, symbols, catalog, args.playlist_frame_limit))
        navigation_frames.extend(verify_subjects(emulator, symbols, catalog, args.playlist_frame_limit))
        navigation_frames.extend(verify_similar_playlist(emulator, symbols, catalog, args.playlist_frame_limit))
        tune_comparison = verify_tune_choices(emulator, symbols, args)

        if not all(entry.get("art_rgb555_sha256") for entry in catalog) and len(set(tested_hashes)) != len(catalog):
            raise RuntimeError("The gallery did not render distinct artwork for the unhashed catalog")
        pages = [[info_frames[index][page] for index in args.samples] for page in range(len(PAGE_NAMES))]
        for page, page_frames in enumerate(pages):
            expected = len(args.samples)
            if page == TUNE_PAGE and all(catalog[index].get("music_profile") for index in args.samples):
                expected = len({visible_tune_profile(catalog[index]) for index in args.samples})
            if len({hashlib.sha256(frame.tobytes()).digest() for frame in page_frames}) < expected:
                raise RuntimeError(f"The gallery did not render distinct {PAGE_NAMES[page]} pages for the samples")
        print(f"Verified Browse order, day labels and artwork for {len(catalog)} canvases.")
        print("Verified Info on days " + ", ".join(str(catalog[index]["day"]) for index in sorted(info_cases)) + ".")
        print("Verified precise day seeking, hold acceleration and endpoints, plus Ordered and Shuffle playback.")
        return ([gallery_frames[index] for index in args.samples], pages, navigation_frames, tune_comparison,
                [clips[index] for index in args.samples], emulator.sound.sample_rate)
    finally:
        emulator.stop(save=False)


def verify_tune_power_cycle(args):
    symbols = wram_symbols(args.symbols)
    emulator = PyBoy(str(args.rom), window="null", cgb=True, sound_emulated=True, sound_volume=100)
    emulator.set_emulation_speed(0)
    try:
        boot_gallery(emulator, symbols, args)
        current = 0
        for index in args.alternates:
            jump_to_canvas(emulator, symbols, args.canvases, current, index)
            open_tune_card(emulator, symbols, index)
            require_tune_source(emulator, args.canvases[index])
            close_tune_card(emulator, symbols, index)
            current = index
        print("Verified the next boot resets the alternate track selection to Generated.")
    finally:
        emulator.stop(save=False)


def write_comparison(path, names, clips, sample_rate, gap):
    if len({hashlib.sha256(clip.tobytes()).digest() for clip in clips}) != len(clips):
        raise RuntimeError("Recorded audio excerpts were identical")

    centered = []
    for name, clip in zip(names, clips):
        samples = clip.astype(np.float32)
        samples -= samples.mean(axis=0)
        rms = math.sqrt(float(np.mean(samples ** 2)))
        if rms < 0.5:
            raise RuntimeError(f"No audible APU signal for {name!r} (raw RMS {rms:.2f})")
        centered.append(samples)

    # Preserve relative levels across canvases and remove the emulator mixer's DC offset.
    peak = max(float(np.max(np.abs(samples))) for samples in centered)
    gain = 0.85 * 32767 / peak
    silence = np.zeros((round(gap * sample_rate), 2), dtype="<i2").tobytes()
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        position = 0.0
        for index, (name, samples) in enumerate(zip(names, centered)):
            if index:
                wav.writeframesraw(silence)
                position += gap
            fade_frames = min(round(0.012 * sample_rate), len(samples) // 2)
            if fade_frames:
                fade = np.linspace(0.0, 1.0, fade_frames, dtype=np.float32)[:, None]
                samples[:fade_frames] *= fade
                samples[-fade_frames:] *= fade[::-1]
            wav.writeframesraw(np.rint(samples * gain).astype("<i2").tobytes())
            print(f"{position:06.2f}s  {name}")
            position += len(samples) / sample_rate


def write_contact_sheet(path, names, frames, *, columns=None):
    width, height = (dimension * 2 for dimension in frames[0].size)
    columns = min(columns or len(frames), len(frames))
    rows = (len(frames) + columns - 1) // columns
    sheet = Image.new("RGB", (width * columns, (height + 24) * rows), "#141920")
    labels = ImageDraw.Draw(sheet)
    for index, (name, frame) in enumerate(zip(names, frames)):
        row, column = divmod(index, columns)
        x = column * width
        y = row * (height + 24)
        sheet.paste(frame.resize((width, height), Image.Resampling.NEAREST), (x, y))
        labels.text((x + 8, y + height + 7), name, fill="#e7e9ed")
    path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(path)


def main():
    args = parse_args()
    frames, info_frames, navigation_frames, tune_comparison, clips, rate = capture_gallery(args)
    if tune_comparison is not None:
        verify_tune_power_cycle(args)
        labels, shots, tune_clips = tune_comparison
        if args.tune_comparison:
            write_comparison(args.tune_comparison, labels, tune_clips, rate, args.gap)
        if args.tune_contact_sheet:
            write_contact_sheet(args.tune_contact_sheet, labels, shots)
    write_comparison(args.wav, args.names, clips, rate, args.gap)
    if args.contact_sheet:
        write_contact_sheet(args.contact_sheet, args.names, frames)
    info_paths = (args.info_contact_sheet, args.info_detail_contact_sheet, args.info_source_contact_sheet)
    for path, page_frames in zip(info_paths, info_frames):
        if path:
            write_contact_sheet(path, args.names, page_frames)
    if args.navigation_contact_sheet:
        labels, shots = zip(*navigation_frames)
        write_contact_sheet(args.navigation_contact_sheet, labels, shots, columns=3)


if __name__ == "__main__":
    main()
