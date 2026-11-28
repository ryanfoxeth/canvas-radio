# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy==2.5.5", "pillow==12.3.0"]
# ///

"""Convert local BasePaint PNGs and metadata into GBC gallery assets.

Run with `uv run tools/import_canvases.py`. The source PNGs stay unchanged.
"""

from argparse import ArgumentParser
from colorsys import rgb_to_hsv
from collections import Counter
from datetime import date, timedelta
from functools import partial
from hashlib import sha256
from itertools import combinations
from math import isfinite
from pathlib import Path
import json
import os
import re
from shutil import which
from subprocess import DEVNULL, run
from tempfile import TemporaryDirectory
import unicodedata

import numpy as np
from PIL import Image

from palette_seams import optimize_tile_colors, stabilize_palette_indices


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = ROOT / "assets" / "canvas_sources.json"
DEFAULT_OUTPUT = ROOT / "build" / "collections" / "first100"
ALTERNATE_MUSIC = ROOT / "assets" / "alternate_music.json"
ALTERNATE_SCORE = ROOT / "src" / "lofi_score.h"
ART_SIDE = 128
THUMBNAIL_SIDE = 40
TILE_SIDE = 8
PALETTE_COUNT = 7
COLORS_PER_PALETTE = 4
ART_COLOR_CANDIDATES = 32
PALETTE_SEAM_TOLERANCE = 0.04
SWATCH_LIMIT = 24
FIRST_ART_BANK = 2  # Bank 0 contains fixed code; bank 1 contains the renderers.
ART_PER_BANK = 3
CATALOG_PAGE_SIZE = 64
CATALOG_ENTRY_BYTES = 46
DETAIL_BAND_ROWS = 8
DETAIL_MAX_BANDS = 4
DETAIL_SIDES = (144, 256)
FIT_SIDE = 144
GALLERY_TITLE_SIDE = 112
GALLERY_TITLE_CHUNK_TILES = (96, 32, 68)
GALLERY_TITLE_ENTRY_BYTES = (1 + len(GALLERY_TITLE_CHUNK_TILES)) * 3
CREDIT_PAGE_SIZE = 16
CREDIT_NAME_LIMIT = 36
DETAIL_ENTRY_BYTES = 1 + PALETTE_COUNT * COLORS_PER_PALETTE * 2 + DETAIL_MAX_BANDS * 5
ART_ENTRY_BYTES = (
    PALETTE_COUNT * COLORS_PER_PALETTE * 2
    + (ART_SIDE // TILE_SIDE) ** 2 * (1 + TILE_SIDE * 2)
    + (THUMBNAIL_SIDE // TILE_SIDE) ** 2 * (TILE_SIDE * 2)
)
LAST_ROM_BANK = 254  # GBDK reserves 255 as the auto-bank marker.
ROM_BANK_BYTES = 16 * 1024
FIRST_PAINT_DATE = date(2023, 8, 9)
MONTH_NAMES = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")
LUMA_WEIGHTS = np.array([0.2126, 0.7152, 0.0722])
PROFILE_FIELDS = ("tonic", "mode", "tempo", "groove", "instrument", "texture", "density", "seed")
ALTERNATE_TRACKS = {"lofi": "MUSIC_TRACK_LOFI"}
OVERVIEW_FILTERS = ("nearest", "adaptive", "area", "area-stroke")


def image_stats(source):
    pixels = np.asarray(source, dtype=np.float64) / 255
    colors, counts = np.unique(pixels.reshape(-1, 3), axis=0, return_counts=True)
    luma = pixels @ LUMA_WEIGHTS
    mean_edge = sum(np.abs(np.diff(pixels, axis=axis)).mean() for axis in (0, 1)) / 2
    hue_strength = np.zeros(12)
    palette_usage = {}
    for color, count in zip(colors, counts):
        hue, saturation, value = rgb_to_hsv(*color)
        hue_strength[int(hue * 12) % 12] += count * saturation * value
        hex_color = "#" + "".join(f"{round(component * 255):02x}" for component in color)
        palette_usage[hex_color] = int(count)

    return {
        "dimensions": list(source.size),
        "palette_pixel_counts": palette_usage,
        "dominant_hue_sector": int(hue_strength.argmax()),
        "mean_luma": float(luma.mean()),
        "luma_contrast": float(luma.std()),
        "mean_chroma": float(np.ptp(pixels, axis=-1).mean()),
        "mean_edge_strength": float(mean_edge),
    }


def music_profile(day, stats, placements, checksum):
    luma = stats["mean_luma"]
    chroma = stats["mean_chroma"]
    edges = stats["mean_edge_strength"]
    contrast = stats["luma_contrast"]
    # Dark scenes get minor harmony. Highly saturated scenes use Dorian.
    mode = 2 if chroma >= 0.3 else 1 if luma < 0.4 else 0
    # Gentle art leaves the bass and percussion space. More detailed art uses
    # quicker subdivisions and a sharper lead. The waveform bank is shared.
    groove = 3 if edges < 0.025 else 2 if edges >= 0.075 else 1
    density = min(3, int(edges * 28) + int(placements is not None and placements >= 180_000))
    return dict(zip(PROFILE_FIELDS, (
        (stats["dominant_hue_sector"] * 7 + 2) % 12,
        mode,
        min(155, round(55 + edges * 890)),
        groove,
        2 if chroma >= 0.30 else 1 if luma < 0.40 else 0,
        min(3, int(contrast * 11)),
        density,
        int(checksum[:2], 16) ^ (day & 0xFF),
    )))


def rgb555(values):
    return (np.asarray(values, dtype=np.uint16) * 31 + 127) // 255


def pack_rgb555(colors):
    r, g, b = colors.T
    return r | g << 5 | b << 10


def linear_rgb(values):
    values = np.asarray(values, dtype=np.float64)
    return np.where(values <= 0.04045, values / 12.92, ((values + 0.055) / 1.055) ** 2.4)


def oklab(values):
    lms = linear_rgb(values) @ np.array([
        [0.4122214708, 0.5363325363, 0.0514459929],
        [0.2119034982, 0.6806995451, 0.1073969566],
        [0.0883024619, 0.2817188376, 0.6299787005],
    ]).T
    return np.cbrt(lms) @ np.array([
        [0.2104542553, 0.7936177850, -0.0040720468],
        [1.9779984951, -2.4285922050, 0.4505937099],
        [0.0259040371, 0.7827717662, -0.8086757660],
    ]).T


def local_palette(histogram, color_error):
    used = histogram > 0
    weights = histogram[used, None]
    errors = color_error[used]
    best = np.full(len(errors), np.inf)
    palette = []
    for _ in range(COLORS_PER_PALETTE):
        total = (weights * np.minimum(best[:, None], errors)).sum(axis=0)
        total[palette] = np.inf
        choice = int(total.argmin())
        palette.append(choice)
        best = np.minimum(best, errors[:, choice])
    return tuple(sorted(palette))


def palette_candidates(tile_histograms, color_error):
    color_count = len(color_error)
    if color_count <= COLORS_PER_PALETTE:
        palette = np.pad(np.arange(color_count), (0, COLORS_PER_PALETTE - color_count), mode="edge")
        return palette[None, :]
    if color_count <= 14:
        return np.array(list(combinations(range(color_count), COLORS_PER_PALETTE)))

    # Local optima keep the search bounded by the number of tiles when the
    # source has many colors. Retain one palette trained on the whole image.
    palettes = {local_palette(histogram, color_error) for histogram in tile_histograms}
    palettes.add(local_palette(tile_histograms.sum(axis=0), color_error))
    return np.array(sorted(palettes))


def pick_palettes(tile_histograms, color_error):
    combinations_to_try = palette_candidates(tile_histograms, color_error)
    error_by_color = color_error[:, combinations_to_try].min(axis=2)
    error_by_tile = tile_histograms @ error_by_color
    picked, attributes = pick_palette_indices(error_by_tile)
    return combinations_to_try[picked], attributes


def pick_palette_indices(error_by_tile):
    picked = []
    best_error = np.full(len(error_by_tile), np.inf)
    for _ in range(PALETTE_COUNT):
        total = np.minimum(best_error[:, None], error_by_tile).sum(axis=0)
        choice = int(total.argmin())
        picked.append(choice)
        best_error = np.minimum(best_error, error_by_tile[:, choice])

    # Refine each selected palette against the combined error of the others.
    for _ in range(PALETTE_COUNT):
        changed = False
        for index in range(PALETTE_COUNT):
            others = picked[:index] + picked[index + 1:]
            baseline = error_by_tile[:, others].min(axis=1)
            errors = np.minimum(baseline[:, None], error_by_tile).sum(axis=0)
            candidate = int(errors.argmin())
            if errors[candidate] + 1e-12 < errors[picked[index]]:
                picked[index] = candidate
                changed = True
        if not changed:
            break

    return picked, error_by_tile[:, picked].argmin(axis=1)


def split_tiles(pixels):
    rows = len(pixels) // TILE_SIDE
    channels = pixels.shape[2:]
    tiles = pixels.reshape(rows, TILE_SIDE, rows, TILE_SIDE, *channels)
    return tiles.swapaxes(1, 2).reshape(rows * rows, TILE_SIDE, TILE_SIDE, *channels)


def pack_tile_bits(local_indices):
    bit_weights = (128 >> np.arange(TILE_SIDE)).astype(np.uint16)
    low = (local_indices & 1) @ bit_weights
    high = ((local_indices >> 1) & 1) @ bit_weights
    return np.stack([low, high], axis=2).ravel()


def render_tiles(tiles, side):
    rows = side // TILE_SIDE
    reconstructed = tiles.reshape(rows, rows, TILE_SIDE, TILE_SIDE, 3)
    reconstructed = reconstructed.swapaxes(1, 2).reshape(side, side, 3)
    return Image.fromarray(np.round(reconstructed * (255 / 31)).astype(np.uint8))


def tile_art(source, encode):
    return encode(source.resize((ART_SIDE, ART_SIDE), Image.Resampling.NEAREST))


def encode_tiles(image, *, seam_weight=0, seam_color_weight=0):
    side = image.width
    colors, indexed = np.unique(np.asarray(image).reshape(-1, 3), axis=0, return_inverse=True)
    if seam_weight or seam_color_weight:
        source_lab = oklab(colors / 255)
        source_tiles = split_tiles(source_lab[indexed].reshape(side, side, 3))
    if len(colors) > ART_COLOR_CANDIDATES:
        image = image.quantize(
            colors=ART_COLOR_CANDIDATES,
            method=Image.Quantize.MEDIANCUT,
            dither=Image.Dither.NONE,
        ).convert("RGB")
        colors, indexed = np.unique(np.asarray(image).reshape(-1, 3), axis=0, return_inverse=True)

    tiles = split_tiles(indexed.reshape(side, side))
    tile_histograms = np.array([np.bincount(tile.ravel(), minlength=len(colors)) for tile in tiles])

    color_components = rgb555(colors)
    original_lab = oklab(colors / 255)
    gbc_lab = oklab(color_components / 31)
    errors = ((original_lab[:, None, :] - gbc_lab[None, :, :]) ** 2).sum(axis=2)
    palettes, attributes = pick_palettes(tile_histograms, errors)
    nearest = errors[:, palettes].argmin(axis=2).T
    if seam_weight:
        mapped_colors = np.take_along_axis(palettes, nearest, axis=1)
        nearest_colors = np.moveaxis(mapped_colors[:, tiles], 0, 1)
        error_by_tile = tile_histograms @ errors[:, palettes].min(axis=2)
        attributes = stabilize_palette_indices(source_tiles, gbc_lab, nearest_colors, error_by_tile,
                                               attributes, weight=seam_weight,
                                               source_tolerance=PALETTE_SEAM_TOLERANCE)
    if seam_color_weight:
        source_error = ((source_tiles[..., None, :] - gbc_lab) ** 2).sum(axis=-1)
        attributes, local_indices = optimize_tile_colors(
            source_tiles, gbc_lab, source_error, palettes, attributes,
            weight=seam_color_weight, source_tolerance=PALETTE_SEAM_TOLERANCE,
        )
    else:
        local_indices = nearest[attributes[:, None, None], tiles]

    gbc_palettes = pack_rgb555(color_components[palettes.ravel()])
    rendered = color_components[palettes[attributes[:, None, None], local_indices]]
    return gbc_palettes, attributes, pack_tile_bits(local_indices), render_tiles(rendered, side)


def two_pixel_cells(pixels):
    channels = pixels.shape[2:]
    return (
        pixels.reshape(ART_SIDE, 2, ART_SIDE, 2, *channels)
        .swapaxes(1, 2)
        .reshape(ART_SIDE, ART_SIDE, 4, *channels)
    )


def thin_strokes(pixels, colors, lab):
    matches = {}

    def same(row, column):
        offset = row, column
        if offset not in matches:
            matches[offset] = (pixels == np.roll(pixels, offset, axis=(0, 1))).all(axis=-1)
        return matches[offset]

    strokes = np.zeros(pixels.shape[:2], dtype=bool)
    for row, column in ((0, 1), (1, 0), (1, 1), (1, -1)):
        continuity = same(row, column) & same(-row, -column)
        continuity &= same(2 * row, 2 * column) | same(-2 * row, -2 * column)
        strokes |= continuity & ~(same(-column, row) | same(column, -row))
    # Exclude wraparound introduced by np.roll.
    strokes[[0, 1, -2, -1], :] = False
    strokes[:, [0, 1, -2, -1]] = False
    singleton = ((colors[:, :, :, None] == colors[:, :, None, :]).all(axis=-1).sum(axis=3) == 1)
    neighbors = (lab.sum(axis=2, keepdims=True) - lab) / 3
    high_contrast = ((lab - neighbors) ** 2).sum(axis=-1) >= 0.13 ** 2
    return two_pixel_cells(strokes) & singleton & high_contrast


def stroke_medoid(colors, lab, weights):
    center = (lab * weights[..., None]).sum(axis=2) / weights.sum(axis=2, keepdims=True)
    errors = ((lab - center[..., None, :]) ** 2).sum(axis=-1)
    # Use the same bottom-right sample as NEAREST when distances are equal.
    selected = 3 - errors[:, :, ::-1].argmin(axis=-1)
    overview = np.take_along_axis(colors, selected[..., None, None], axis=2)[:, :, 0, :]
    return Image.fromarray(overview)


def joint_stroke_tiles(source, target, weights, native_colors, *, seam_weight=0, seam_color_weight=0):
    if len(native_colors) > ART_COLOR_CANDIDATES:
        quantized = source.quantize(colors=ART_COLOR_CANDIDATES, dither=Image.Dither.NONE).convert("RGB")
        native_colors = np.unique(rgb555(np.asarray(quantized).reshape(-1, 3)), axis=0)
    palette_lab = oklab(native_colors / 31)
    errors = ((target[..., None, :] - palette_lab) ** 2).sum(axis=-1) * weights[..., None]
    tiled = split_tiles(errors).reshape(-1, TILE_SIDE * TILE_SIDE, len(native_colors))
    if len(native_colors) <= COLORS_PER_PALETTE:
        candidate = np.pad(np.arange(len(native_colors)),
                           (0, COLORS_PER_PALETTE - len(native_colors)), mode="edge")
        candidates = candidate[None, :]
    elif len(native_colors) <= 14:
        candidates = np.array(list(combinations(range(len(native_colors)), COLORS_PER_PALETTE)))
    else:
        colors = {local_palette(np.ones(len(tile)), tile) for tile in tiled}
        flat = tiled.reshape(-1, len(native_colors))
        colors.add(local_palette(np.ones(len(flat)), flat))
        candidates = np.array(sorted(colors))

    # Evaluate candidate palettes in bounded batches to limit working memory.
    batch = 24
    tile_errors = np.concatenate([
        tiled[..., candidates[start:start + batch]].min(axis=-1).sum(axis=1)
        for start in range(0, len(candidates), batch)
    ], axis=1)
    picked, attributes = pick_palette_indices(tile_errors)
    palettes = candidates[picked]
    if seam_weight or seam_color_weight:
        source_tiles = split_tiles(target)
    if seam_weight:
        local_indices = tiled[..., palettes].argmin(axis=-1)
        nearest = palettes[np.arange(PALETTE_COUNT), local_indices]
        nearest_colors = np.moveaxis(nearest, -1, 1).reshape(-1, PALETTE_COUNT, TILE_SIDE, TILE_SIDE)
        attributes = stabilize_palette_indices(source_tiles, palette_lab, nearest_colors,
                                               tile_errors[:, picked], attributes, weight=seam_weight,
                                               source_tolerance=PALETTE_SEAM_TOLERANCE)
    if seam_color_weight:
        shape = (-1, TILE_SIDE, TILE_SIDE, len(native_colors))
        attributes, indices = optimize_tile_colors(
            source_tiles, palette_lab, tiled.reshape(shape), palettes, attributes,
            weight=seam_color_weight, source_tolerance=PALETTE_SEAM_TOLERANCE,
        )
        indices = indices.reshape(-1, TILE_SIDE * TILE_SIDE)
    else:
        indices = np.take_along_axis(tiled, palettes[attributes, None, :], axis=2).argmin(axis=2)
    per_tile = palettes[attributes]
    colors = np.take_along_axis(per_tile, indices, axis=1)
    encoded = pack_rgb555(native_colors[palettes.ravel()])
    preview = render_tiles(native_colors[colors].reshape(-1, TILE_SIDE, TILE_SIDE, 3), ART_SIDE)
    return encoded, attributes, pack_tile_bits(indices.reshape(-1, TILE_SIDE, TILE_SIDE)), preview


def adaptive_overview(source, encode, seam_weight, seam_color_weight):
    # The original 144-pixel archive needs a mild resize. Keep its existing
    # pixel-art sampling, and reserve adaptive filtering for a true 2:1 shrink.
    if source.size != (ART_SIDE * 2, ART_SIDE * 2):
        return tile_art(source, encode), "nearest"
    pixels = np.asarray(source)
    colors = two_pixel_cells(pixels)
    lab = oklab(colors / 255)
    strokes = thin_strokes(pixels, colors, lab)
    weights = 1 + 2.3 * strokes
    native_colors = np.unique(rgb555(pixels.reshape(-1, 3)), axis=0)
    if len(native_colors) <= COLORS_PER_PALETTE:
        return encode(stroke_medoid(colors, lab, weights)), "stroke-medoid"

    area = encode(source.resize((ART_SIDE, ART_SIDE), Image.Resampling.BOX))
    if not strokes.any():
        return area, "area"
    totals = weights.sum(axis=2)
    target = (lab * weights[..., None]).sum(axis=2) / totals[..., None]
    joint = joint_stroke_tiles(source, target, totals, native_colors,
                               seam_weight=seam_weight, seam_color_weight=seam_color_weight)

    def error(preview):
        target_lab = oklab(rgb555(np.asarray(preview)) / 31)
        return ((lab - target_lab[..., None, :]) ** 2).sum(axis=-1)

    area_error = error(area[-1])
    joint_error = error(joint[-1])
    # Take the stroke-preserving reconstruction when most of the area fit is
    # retained and the protected strokes are materially clearer.
    if joint_error.mean() <= area_error.mean() * 1.05 ** 2 and (
        joint_error[strokes].mean() <= area_error[strokes].mean() * 0.85 ** 2
    ):
        return joint, "joint-stroke"
    return area, "area"


def build_overview(source, requested, *, encode=encode_tiles, seam_weight=0, seam_color_weight=0):
    if requested == "adaptive":
        return adaptive_overview(source, encode, seam_weight, seam_color_weight)
    if requested == "area-stroke" and source.size == (ART_SIDE * 2, ART_SIDE * 2):
        pixels = np.asarray(source)
        cells = two_pixel_cells(pixels)
        strokes = thin_strokes(pixels, cells, oklab(cells / 255))
        weights = 1 + 0.85 * strokes
        targets = (cells * weights[..., None]).sum(axis=2) / weights.sum(axis=2, keepdims=True)
        return encode(Image.fromarray(np.rint(targets).astype(np.uint8))), "area-stroke"
    if requested in ("area", "area-stroke"):
        return encode(source.resize((ART_SIDE, ART_SIDE), Image.Resampling.BOX)), "area"
    return tile_art(source, encode), "nearest"


def apply_display_palette(source, replacements):
    if not replacements:
        return source
    source_pixels = np.asarray(source)
    remapped = source_pixels.copy()
    for color, replacement in replacements.items():
        original = tuple(bytes.fromhex(color[1:]))
        mask = (source_pixels == original).all(axis=-1)
        remapped[mask] = np.rint(np.asarray(replacement) * (255 / 31)).astype(np.uint8)
    return Image.fromarray(remapped)


def thumbnail_art(source, carried_palettes, *, seam_weight=0, seam_color_weight=0):
    thumbnail = source.resize((THUMBNAIL_SIDE, THUMBNAIL_SIDE), Image.Resampling.BOX)
    tiles = split_tiles(np.asarray(thumbnail))
    tile_lab = oklab(tiles / 255)

    words = carried_palettes.reshape(PALETTE_COUNT, COLORS_PER_PALETTE)
    colors = np.stack([words & 31, (words >> 5) & 31, (words >> 10) & 31], axis=-1)
    palette_lab = oklab(colors / 31)
    errors = ((tile_lab[:, :, :, None, None] - palette_lab) ** 2).sum(axis=-1)
    error_by_tile = errors.min(axis=-1).sum(axis=(1, 2))
    attributes = error_by_tile.argmin(axis=1)
    if seam_weight:
        nearest = errors.argmin(axis=-1) + np.arange(PALETTE_COUNT) * COLORS_PER_PALETTE
        nearest_colors = np.moveaxis(nearest, -1, 1)
        attributes = stabilize_palette_indices(tile_lab, palette_lab.reshape(-1, 3), nearest_colors,
                                               error_by_tile, attributes, weight=seam_weight,
                                               source_tolerance=PALETTE_SEAM_TOLERANCE)
    if seam_color_weight:
        palette_indices = np.arange(len(carried_palettes)).reshape(words.shape)
        shape = (-1, TILE_SIDE, TILE_SIDE, len(carried_palettes))
        attributes, pixels = optimize_tile_colors(
            tile_lab, palette_lab.reshape(-1, 3), errors.reshape(shape), palette_indices,
            attributes, weight=seam_color_weight, source_tolerance=PALETTE_SEAM_TOLERANCE,
        )
    else:
        pixels = errors[np.arange(len(tiles)), :, :, attributes].argmin(axis=-1)

    rendered = colors[attributes[:, None, None], pixels]
    return attributes | 0x08, pack_tile_bits(pixels), render_tiles(rendered, THUMBNAIL_SIDE)


def c_array(values, hex_digits=2, indent=4, suffix=","):
    pad = " " * indent
    lines = [pad + "{"]
    for offset in range(0, len(values), 16):
        lines.append(pad + "    " + ", ".join(f"0x{value:0{hex_digits}x}" for value in values[offset:offset + 16]) + ",")
    lines.append(pad + "}" + suffix)
    return "\n".join(lines)


def display_title(text, day):
    punctuation = str.maketrans({
        "’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-", "…": "...",
    })
    text = unicodedata.normalize("NFKD", text.translate(punctuation))
    text = text.encode("ascii", "ignore").decode("ascii")
    return " ".join(text.split()) or f"Day {day}"


def source_palette(entry, stats, replacements=None):
    # Prefer the original palette in its assigned theme order. A canvas
    # without a theme palette can still show the dominant source colors.
    colors = entry.get("palette_hex") or sorted(
        stats["palette_pixel_counts"], key=stats["palette_pixel_counts"].get, reverse=True
    )
    colors = colors[:SWATCH_LIMIT]
    rgb = [list(bytes.fromhex(color.removeprefix("#"))) for color in colors]
    components = rgb555(rgb)
    if replacements:
        for index, color in enumerate(colors):
            canonical = "#" + color.removeprefix("#").upper()
            if canonical in replacements:
                components[index] = replacements[canonical]
    return pack_rgb555(components)


def metric_literal(value, missing, suffix=""):
    return missing if value is None else f"{value}{suffix}"


def finish_import(generated, generated_src):
    for path, contents in generated.items():
        if path.exists() and path.read_text() == contents:
            continue
        temporary = path.with_suffix(f"{path.suffix}.tmp")
        temporary.write_text(contents)
        temporary.replace(path)

    # Earlier preview canvases and any replaced catalog entries are generated.
    # Remove only files that match the importer's exact output convention.
    for path in generated_src.glob("canvas_*.c"):
        is_generated_name = re.fullmatch(
            r"canvas_(?:art_\d+|catalog_page_\d+|detail_(?:bank_\d+|(?:fit_)?page_\d+|catalog"
            r"|title_(?:bank_\d+|page_\d+|catalog))|credits_(?:bank_\d+|catalog)|attract_(?:bank_\d+|catalog))\.c",
            path.name,
        )
        if path not in generated and is_generated_name:
            generator = "import_attract" if path.name.startswith("canvas_attract_") else "import_canvases"
            if path.read_bytes().startswith(f"/* Generated by tools/{generator}.py. */\n".encode("ascii")):
                path.unlink()


def detail_bands(day, tiles_per_side, tiles, attributes, kind="detail"):
    bytes_per_tile = TILE_SIDE * 2
    bands = []
    for row in range(0, tiles_per_side, DETAIL_BAND_ROWS):
        start = row * tiles_per_side
        stop = min(row + DETAIL_BAND_ROWS, tiles_per_side) * tiles_per_side
        stem = f"canvas_{kind}_band_{day}_{row // DETAIL_BAND_ROWS}"
        bands.append((stem, tiles[start * bytes_per_tile:stop * bytes_per_tile], attributes[start:stop]))
    return bands


def generate_detail(generated, generated_src, detail_items, first_page_bank, page_count, fit_items=None,
                    bank_usage=None):
    asset_tables = [("detail", detail_items, first_page_bank)]
    if fit_items is not None:
        asset_tables.append(("fit", fit_items, first_page_bank + page_count))
    first_data_bank = first_page_bank + page_count * len(asset_tables)
    bins = []
    locations = {}
    bands = [
        band for _, items, _ in asset_tables for item in items if item is not None
        for band in item[2]
    ]
    for stem, tiles, attributes in sorted(bands, key=lambda band: -(len(band[1]) + len(band[2]))):
        size = len(tiles) + len(attributes)
        for index, (used, records) in enumerate(bins):
            if used + size <= ROM_BANK_BYTES:
                records.append((stem, tiles, attributes))
                bins[index] = used + size, records
                break
        else:
            index = len(bins)
            bins.append((size, [(stem, tiles, attributes)]))
        locations[stem] = first_data_bank + index

    last_bank = first_data_bank + len(bins) - 1
    if last_bank > LAST_ROM_BANK:
        mode = "Native detail and full-height Fit" if fit_items is not None else "Native detail"
        raise ValueError(
            f"{mode} for {len(detail_items)} canvases needs bank {last_bank}; "
            f"the last fixed data bank is {LAST_ROM_BANK}"
        )

    generated_header = "/* Generated by tools/import_canvases.py. */"
    for index, (used, records) in enumerate(bins):
        bank = first_data_bank + index
        if bank_usage is not None:
            bank_usage[bank] = used
        source = [generated_header, f"#pragma bank {bank}", "#include <stdint.h>", ""]
        for stem, tiles, attributes in records:
            source.extend((
                f"const uint8_t {stem}_tiles[] = " + c_array(tiles, indent=0, suffix=";"),
                f"const uint8_t {stem}_attributes[] = " + c_array(attributes, indent=0, suffix=";"),
                "",
            ))
        generated[generated_src / f"canvas_detail_bank_{bank}.c"] = "\n".join(source)

    directory = [generated_header, '#include "canvas_detail_assets.h"', ""]
    for kind, all_items, first_bank in asset_tables:
        prefix = "canvas_detail" if kind == "detail" else "canvas_detail_fit"
        for page in range(page_count):
            offset = page * CATALOG_PAGE_SIZE
            items = all_items[offset:offset + CATALOG_PAGE_SIZE]
            if bank_usage is not None:
                bank_usage[first_bank + page] = len(items) * DETAIL_ENTRY_BYTES
            source = [generated_header, f"#pragma bank {first_bank + page}", '#include "canvas_detail_assets.h"', ""]
            for item in items:
                if item is not None:
                    for stem, _, _ in item[2]:
                        source.extend((f"extern const uint8_t {stem}_tiles[];",
                                       f"extern const uint8_t {stem}_attributes[];"))
            source.extend(("", f"const CanvasDetailAsset canvas_{kind}_entries_{page}[] = {{"))
            for item in items:
                if item is None:
                    source.append("    { 0, { 0 }, { { 0, 0, 0 } } },")
                    continue
                side, palettes, canvas_bands = item
                source.extend((f"    {{ {side},", c_array(palettes, hex_digits=4, indent=8), "        {"))
                for stem, _, _ in canvas_bands:
                    source.append(f"            {{ {stem}_tiles, {stem}_attributes, {locations[stem]} }},")
                for _ in range(len(canvas_bands), DETAIL_MAX_BANDS):
                    source.append("            { 0, 0, 0 },")
                source.extend(("        },", "    },"))
            source.extend(("};", ""))
            generated[generated_src / f"{prefix}_page_{page}.c"] = "\n".join(source)
        directory.extend((
            *(f"extern const CanvasDetailAsset canvas_{kind}_entries_{page}[];" for page in range(page_count)),
            "",
            f"const CanvasDetailPage canvas_{kind}_pages[CANVAS_CATALOG_PAGE_COUNT] = {{",
            *(f"    {{ {first_bank + page}, canvas_{kind}_entries_{page} }}," for page in range(page_count)),
            "};",
            "",
        ))
    generated[generated_src / "canvas_detail_catalog.c"] = "\n".join(directory)
    return last_bank


def find_gbcompress():
    gbdk_home = os.environ.get("GBDK_HOME")
    if gbdk_home:
        candidate = Path(gbdk_home).expanduser() / "bin" / "gbcompress"
    else:
        command = which("gbcompress")
        if command:
            return Path(command)
        candidate = Path.home() / "Library/Application Support/modretro-chromatic/toolchain/.local/gbdk/bin/gbcompress"
    if candidate.is_file() and os.access(candidate, os.X_OK):
        return candidate.resolve()
    raise ValueError("--gallery-title needs GBDK's gbcompress; set GBDK_HOME or put gbcompress on PATH")


def gallery_title_chunks(palettes, attributes, tiles, compressor):
    data = np.asarray(tiles, dtype=np.uint8).tobytes()
    colors = np.asarray(palettes, dtype="<u2").tobytes()
    mapping = np.asarray(attributes, dtype=np.uint8).tobytes()
    # The compact palette/map stream also fits gaps between native Detail bands.
    raw_chunks = [colors + mapping]
    offset = 0
    for count in GALLERY_TITLE_CHUNK_TILES:
        end = offset + count * TILE_SIDE * 2
        raw_chunks.append(data[offset:end])
        offset = end
    chunks = []
    with TemporaryDirectory(prefix="canvas-radio-title-") as directory:
        source = Path(directory) / "art.bin"
        target = Path(directory) / "art.zx0"
        for chunk in raw_chunks:
            source.write_bytes(chunk)
            run([compressor, "--alg=zx0", source, target], check=True, stdout=DEVNULL)
            chunks.append(target.read_bytes())
    return chunks


def pack_bank_records(records, bank_usage, overflow):
    banks = {}
    locations = {}
    last_bank = max(bank_usage)
    for symbol, chunk in sorted(records, key=lambda record: -len(record[1])):
        size = len(chunk)
        candidates = [bank for bank, used in bank_usage.items() if used + size <= ROM_BANK_BYTES]
        if candidates:
            bank = max(candidates, key=lambda index: (bank_usage[index], -index))
        else:
            last_bank += 1
            if last_bank > LAST_ROM_BANK:
                raise ValueError(overflow)
            bank = last_bank
            bank_usage[bank] = 0
        bank_usage[bank] += size
        banks.setdefault(bank, []).append((symbol, chunk))
        locations[symbol] = bank
    return last_bank, banks, locations


def generate_gallery_title(generated, generated_src, items, bank_usage, first_catalog_bank, page_count):
    prefix = "canvas_detail_title"
    header = "/* Generated by tools/import_canvases.py. */"
    include = '#include "gallery_title.h"'
    for offset in range(0, len(items), CATALOG_PAGE_SIZE):
        page = items[offset:offset + CATALOG_PAGE_SIZE]
        bank_usage[first_catalog_bank + offset // CATALOG_PAGE_SIZE] += len(page) * GALLERY_TITLE_ENTRY_BYTES

    records = [(f"canvas_title_{day}_{index}", chunk)
               for day, chunks in items for index, chunk in enumerate(chunks)]
    last_bank, banks, locations = pack_bank_records(
        records, bank_usage, f"Gallery title art for {len(items)} canvases exceeds the 4 MiB ROM bank budget"
    )

    for bank, contents in banks.items():
        source = [header, f"#pragma bank {bank}", "#include <stdint.h>", ""]
        for symbol, chunk in contents:
            source.extend((f"const uint8_t {symbol}[] = " + c_array(chunk, indent=0, suffix=";"), ""))
        generated[generated_src / f"{prefix}_bank_{bank}.c"] = "\n".join(source)

    directory = [header, include, ""]
    for page_number in range(page_count):
        offset = page_number * CATALOG_PAGE_SIZE
        bank = first_catalog_bank + page_number
        table = f"canvas_title_entries_{page_number}"
        source = [header, f"#pragma bank {bank}", include, ""]
        rows = []
        for day, chunks in items[offset:offset + CATALOG_PAGE_SIZE]:
            symbols = [f"canvas_title_{day}_{index}" for index in range(len(chunks))]
            source.extend(f"extern const uint8_t {symbol}[];" for symbol in symbols)
            row = ", ".join(f"{{ {symbol}, {locations[symbol]} }}" for symbol in symbols)
            rows.append(f"    {{ {{ {row} }} }},")
        source.extend(("", f"const GalleryTitleEntry {table}[] = {{", *rows, "};", ""))
        generated[generated_src / f"{prefix}_page_{page_number}.c"] = "\n".join(source)
        directory.append(f"extern const GalleryTitleEntry {table}[];")
    directory.extend(("", "const GalleryTitlePage canvas_gallery_title_pages[CANVAS_CATALOG_PAGE_COUNT] = {"))
    directory.extend(f"    {{ {first_catalog_bank + page}, canvas_title_entries_{page} }},"
                     for page in range(page_count))
    directory.extend(("};", ""))
    generated[generated_src / f"{prefix}_catalog.c"] = "\n".join(directory)
    return last_bank


def load_canvas_credits(path, entries):
    snapshot = json.loads(path.read_text())
    by_day = snapshot["by_day"]
    profiles = snapshot.get("profiles", {})
    if not isinstance(by_day, dict) or not isinstance(profiles, dict):
        raise ValueError("expected by_day and profiles objects")

    totals = Counter()
    for entry in entries:
        day = entry["day"]
        contributors = by_day.get(str(day))
        if not isinstance(contributors, dict) or not contributors:
            raise ValueError(f"Day {day} has no verified contributor list")
        for wallet, pixels in contributors.items():
            if not re.fullmatch(r"0x[0-9a-f]{40}", wallet) or type(pixels) is not int or pixels <= 0:
                raise ValueError(f"Day {day} has an invalid contributor record")
        if entry.get("artists") is not None and len(contributors) != entry["artists"]:
            raise ValueError(f"Day {day} contributor count differs from its canvas metadata")
        if entry.get("placements") is not None and sum(contributors.values()) != entry["placements"]:
            raise ValueError(f"Day {day} pixel total differs from its canvas metadata")
        totals.update(contributors)

    if len(totals) > 65535 or max(totals.values()) > 0xffffffff:
        raise ValueError("contributor rank or pixel total exceeds the ROM record size")

    names = {}
    for wallet in totals:
        raw_name = profiles.get(wallet)
        if raw_name is None:
            continue
        if not isinstance(raw_name, str):
            raise ValueError("expected public display names as strings")
        name = unicodedata.normalize("NFKD", raw_name).encode("ascii", "ignore").decode("ascii").upper()
        name = " ".join(re.sub(r"[^A-Z0-9 .@_'&+\-]", " ", name).split())
        if re.search(r"[A-Z0-9]", name) and len(name) <= CREDIT_NAME_LIMIT:
            names[wallet] = name
    duplicates = Counter(names.values())
    return [{"wallet": wallet, "pixels": pixels,
             "display_name": names[wallet] if wallet in names and duplicates[names[wallet]] == 1 else None}
            for wallet, pixels in sorted(totals.items(), key=lambda item: (-item[1], item[0]))], snapshot


def generate_credits(generated, generated_src, credits, bank_usage, *, delta_counts=False):
    header = "/* Generated by tools/import_canvases.py. */"
    wallet_labels = set()
    records = []
    for offset in range(0, len(credits), CREDIT_PAGE_SIZE):
        packed = bytearray()
        previous = None
        for credit in credits[offset:offset + CREDIT_PAGE_SIZE]:
            name = credit["display_name"]
            pixels = credit["pixels"]
            if delta_counts and previous is not None:
                difference = previous - pixels
                while difference >= 128:
                    packed.append(128 | (difference & 127))
                    difference >>= 7
                packed.append(difference)
            else:
                packed.extend(pixels.to_bytes(4, "little"))
            previous = pixels
            packed.append(len(name) if name else 0)
            if name:
                packed.extend(name.encode("ascii"))
            else:
                wallet = credit["wallet"]
                label = bytes.fromhex(wallet[2:10] + wallet[-8:])
                if label in wallet_labels:
                    raise ValueError(f"Credits contain an ambiguous abbreviated wallet: {wallet}")
                wallet_labels.add(label)
                packed.extend(label)
        records.append((f"canvas_credits_{offset // CREDIT_PAGE_SIZE}", packed))

    last_bank, banks, locations = pack_bank_records(
        records, bank_usage, f"Credits for {len(credits)} artists exceed the 4 MiB ROM bank budget"
    )
    for bank, contents in banks.items():
        source = [header, f"#pragma bank {bank}", "#include <stdint.h>", ""]
        for symbol, chunk in contents:
            source.extend((f"const uint8_t {symbol}[] = " + c_array(chunk, indent=0, suffix=";"), ""))
        generated[generated_src / f"canvas_credits_bank_{bank}.c"] = "\n".join(source)
    generated[generated_src / "canvas_credits_catalog.c"] = "\n".join([
        header,
        '#include "credits.h"',
        "",
        *(f"extern const uint8_t {symbol}[];" for symbol, _ in records),
        "",
        "const CreditPage canvas_credit_pages[CREDIT_PAGE_COUNT] = {",
        *(f"    {{ {symbol}, {locations[symbol]} }}," for symbol, _ in records),
        "};",
        "",
    ])
    return last_bank


def validate_attract_selection(clips, entries):
    if not 2 <= len(clips) <= 254:
        raise ValueError("attract mode requires between 2 and 254 animations")
    subjects = {entry['day']: entry.get('subject') for entry in entries}
    days = [clip['day'] for clip in clips]
    if len(set(days)) != len(days) or any(not subjects.get(day) for day in days):
        raise ValueError("attract animations must use distinct canvases from this cartridge")
    sequence = [subjects[day] for day in days]
    cartridge_subjects = {subject for subject in subjects.values() if subject}
    cycle = sequence[:len(cartridge_subjects)]
    if set(cycle) != cartridge_subjects or sequence != cycle * (len(sequence) // len(cycle)):
        raise ValueError("attract animations must cycle evenly through this cartridge's subjects")
    for clip, subject in zip(clips, sequence):
        clip['subject'] = subject


def select_entries(entries, day_args, subject_args):
    day_numbers = [entry["day"] for entry in entries]
    if not day_numbers or any(type(day) is not int or not 1 <= day <= 65535 for day in day_numbers):
        raise ValueError("Source canvas days must be integers from 1 to 65535")
    if len(day_numbers) != len(set(day_numbers)):
        raise ValueError("Source canvas days must be unique")

    selected_days = set()
    available_days = set(day_numbers)
    for item in day_args:
        for token in item.split(","):
            match = re.fullmatch(r"([0-9]+)(?:-([0-9]+))?", token.strip())
            if not match:
                raise ValueError(f"Invalid day or range: {token!r}")
            first = int(match[1])
            last = int(match[2]) if match[2] else first
            if not 1 <= first <= last <= 65535:
                raise ValueError(f"Day selection must be in the range 1 to 65535: {token!r}")
            picked = {day for day in available_days if first <= day <= last}
            if not picked:
                raise ValueError(f"No source days match {token!r}")
            repeated = min(picked & selected_days, default=None)
            if repeated is not None:
                raise ValueError(f"Day {repeated} was selected more than once")
            selected_days.update(picked)

    available_subjects = {
        entry["subject"].casefold(): entry["subject"] for entry in entries if entry.get("subject")
    }
    selected_subjects = set()
    for subject_arg in subject_args:
        name = subject_arg.strip().casefold()
        if name not in available_subjects:
            raise ValueError(f"Unknown subject {subject_arg!r}. Available subjects: "
                             + ", ".join(sorted(available_subjects.values())))
        if name in selected_subjects:
            raise ValueError(f"Subject {available_subjects[name]!r} was selected more than once")
        selected_subjects.add(name)

    chosen = entries
    if selected_days or selected_subjects:
        chosen = [entry for entry in entries if entry["day"] in selected_days
                  or (entry.get("subject") or "").casefold() in selected_subjects]
    return (sorted(chosen, key=lambda entry: entry["day"]), sorted(selected_days),
            sorted(available_subjects[name] for name in selected_subjects))


def load_alternate_music():
    # Authored assignments belong to BasePaint days, regardless of the collection.
    music = json.loads(ALTERNATE_MUSIC.read_text())
    tracks = music["by_day"]
    if not isinstance(tracks, dict):
        raise ValueError("expected a by_day object")
    for day, track in tracks.items():
        if not re.fullmatch(r"[1-9][0-9]{0,4}", day) or int(day) > 65535:
            raise ValueError(f"invalid BasePaint day {day!r}")
        if not isinstance(track, str) or track not in ALTERNATE_TRACKS:
            raise ValueError(f"unknown alternate track {track!r} for Day {day}")
    credits = music.get("tracks", {})
    if not isinstance(credits, dict) or any(
        track not in ALTERNATE_TRACKS or not isinstance(credit, dict) for track, credit in credits.items()
    ):
        raise ValueError("expected credits keyed by known alternate tracks")
    return tracks, credits


def load_artwork_overrides(path):
    if path is None:
        return {}
    data = json.loads(path.read_text())
    overrides = data["by_day"]
    if not isinstance(overrides, dict):
        raise ValueError("expected a by_day object")
    result = {}
    for day, override in overrides.items():
        if not re.fullmatch(r"[1-9][0-9]{0,4}", day) or int(day) > 65535:
            raise ValueError(f"invalid BasePaint day {day!r}")
        if not isinstance(override, dict) or set(override) - {
            "overview_filter", "palette_rgb555", "palette_seam_weight", "palette_seam_color_weight"
        }:
            raise ValueError(f"invalid artwork override fields for Day {day}")
        current = {}
        if "overview_filter" in override:
            requested = override["overview_filter"]
            if requested not in OVERVIEW_FILTERS:
                raise ValueError(f"unknown artwork overview filter for Day {day}: {requested!r}")
            current["overview_filter"] = requested
        for field in ("palette_seam_weight", "palette_seam_color_weight"):
            if field in override:
                weight = override[field]
                if type(weight) not in (int, float) or weight < 0 or not isfinite(weight):
                    raise ValueError(f"invalid {field} for Day {day}: {weight!r}")
                current[field] = weight
        if "palette_rgb555" in override:
            palette = override["palette_rgb555"]
            if not isinstance(palette, dict):
                raise ValueError(f"Day {day} palette_rgb555 must map source colors to RGB555 triplets")
            normalized = {}
            for color, channels in palette.items():
                if not re.fullmatch(r"#[0-9A-Fa-f]{6}", color):
                    raise ValueError(f"invalid source palette color {color!r} for Day {day}")
                if not isinstance(channels, list) or len(channels) != 3 or any(
                    type(component) is not int or not 0 <= component <= 31 for component in channels
                ):
                    raise ValueError(f"invalid RGB555 value for {color} on Day {day}: {channels!r}")
                if color.upper() in normalized:
                    raise ValueError(f"duplicate source palette color {color!r} for Day {day}")
                normalized[color.upper()] = channels
            current["palette_rgb555"] = normalized
        if current:
            result[int(day)] = current
    return result


def load_fit_choices(path):
    if path is None:
        return {}
    choices = json.loads(path.read_text())["by_day"]
    if not isinstance(choices, dict):
        raise ValueError("expected a by_day object")
    result = {}
    for day, choice in choices.items():
        if not re.fullmatch(r"[1-9][0-9]{0,4}", day) or int(day) > 65535:
            raise ValueError(f"invalid BasePaint day {day!r}")
        if not isinstance(choice, str) or not choice.strip():
            raise ValueError(f"invalid Fit filter for Day {day}: {choice!r}")
        result[int(day)] = choice
    return result


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--source-manifest", type=Path, default=DEFAULT_SOURCE,
                        help="full source archive manifest; images are relative to its directory")
    parser.add_argument("--similar-snapshot", type=Path,
                        help="verified recommendations (defaults to similar_sources.json beside the source manifest)")
    parser.add_argument("--days", nargs="+", action="extend", default=[], metavar="DAY_OR_RANGE",
                        help="day IDs and inclusive ranges, separated by spaces or commas")
    parser.add_argument("--subjects", nargs="+", action="extend", default=[], metavar="SUBJECT",
                        help="official subject labels to include, in union with --days")
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT,
                        help="write src/ and assets/manifest.json here (defaults to build/collections/first100)")
    parser.add_argument("--preview-dir", type=Path, help="Also write PNG previews of the converted graphics")
    parser.add_argument("--overview-filter", choices=("nearest", "adaptive"), default="nearest",
                        help="keep the original overview or choose a filter for each 256-pixel canvas")
    parser.add_argument("--artwork-overrides", type=Path,
                        help="day-specific overview filters and RGB555 display palette corrections")
    parser.add_argument("--detail", action="store_true", help="also encode native-size 1:1 inspect art")
    parser.add_argument("--full-height-fit", action="store_true",
                        help="also encode a 144×144 overview for the Fit mode (requires --detail)")
    parser.add_argument("--fit-choices", type=Path, help="day-specific full-height Fit filter choices")
    parser.add_argument("--gallery-title", action="store_true",
                        help="encode complete 112×112 artwork for the Title gallery view")
    parser.add_argument("--credits-snapshot", type=Path,
                        help="include a verified BasePaint contributor list for the selected days")
    parser.add_argument("--attract-snapshot", type=Path,
                        help="include balanced pairs of original animations in the title idle loop")
    parser.add_argument("--alternate-music", action="store_true",
                        help="include private alternate scores from the local assignments and score header")
    args = parser.parse_args()
    if args.full_height_fit and not args.detail:
        parser.error("--full-height-fit requires --detail")
    if args.fit_choices and not args.full_height_fit:
        parser.error("--fit-choices requires --full-height-fit")
    if args.attract_snapshot and not args.credits_snapshot:
        parser.error("--attract-snapshot requires --credits-snapshot for the Top 10")

    output_root = args.output_root.resolve()
    source_file = args.source_manifest.resolve()
    source_assets = source_file.parent
    similar_file = (args.similar_snapshot or source_assets / "similar_sources.json").resolve()
    custom_sources = (source_file != DEFAULT_SOURCE.resolve()
                      or similar_file != DEFAULT_SOURCE.with_name("similar_sources.json").resolve())
    if output_root in (ROOT, DEFAULT_OUTPUT.resolve()) and (
        custom_sources or args.days or args.subjects or args.detail or args.overview_filter != "nearest"
        or args.artwork_overrides or args.alternate_music or args.credits_snapshot
        or (output_root == ROOT and args.gallery_title)
    ):
        parser.error("a custom archive, subset, art mode, or alternate music requires a separate --output-root")
    generated_src = output_root / "src"
    generated_assets = output_root / "assets"
    artwork_file = args.artwork_overrides.resolve() if args.artwork_overrides else None
    fit_file = args.fit_choices.resolve() if args.fit_choices else None
    credits_file = args.credits_snapshot.resolve() if args.credits_snapshot else None
    attract_file = args.attract_snapshot.resolve() if args.attract_snapshot else None
    if (generated_assets / "manifest.json").resolve() in (
        source_file, similar_file, artwork_file, fit_file, credits_file, attract_file
    ):
        parser.error("the generated manifest must differ from the input files")
    try:
        source_manifest = json.loads(source_file.read_text())
        entries, requested_days, requested_subjects = select_entries(
            source_manifest["canvases"], args.days, args.subjects
        )
    except (OSError, ValueError, KeyError) as error:
        parser.error(str(error))
    credits, credit_snapshot = [], {}
    if credits_file:
        try:
            credits, credit_snapshot = load_canvas_credits(credits_file, entries)
        except (OSError, TypeError, ValueError, KeyError) as error:
            parser.error(f"invalid credits snapshot {credits_file}: {error}")
    days = [entry["day"] for entry in entries]
    art_bank_count = (len(days) + ART_PER_BANK - 1) // ART_PER_BANK
    page_count = (len(days) + CATALOG_PAGE_SIZE - 1) // CATALOG_PAGE_SIZE
    first_catalog_bank = FIRST_ART_BANK + art_bank_count
    last_bank = first_catalog_bank + page_count - 1
    if last_bank > LAST_ROM_BANK:
        parser.error(f"The {len(days)} selected canvases need ROM bank {last_bank}; bank {LAST_ROM_BANK} is the limit")
    day_indices = {day: index for index, day in enumerate(days)}
    similar_snapshot = {}
    similar_by_day = {}
    if args.similar_snapshot or similar_file.exists():
        try:
            similar_snapshot = json.loads(similar_file.read_text())
            similar_by_day = similar_snapshot["by_day"]
        except (OSError, TypeError, ValueError, KeyError) as error:
            parser.error(f"invalid recommendation snapshot {similar_file}: {error}")
        if not isinstance(similar_by_day, dict):
            parser.error(f"recommendation snapshot {similar_file} must contain a by_day object")
    alternate_tracks, alternate_credits = {}, {}
    if args.alternate_music:
        if not ALTERNATE_SCORE.is_file():
            parser.error(f"--alternate-music requires the local score at {ALTERNATE_SCORE}")
        try:
            alternate_tracks, alternate_credits = load_alternate_music()
        except (OSError, TypeError, ValueError, KeyError) as error:
            parser.error(f"invalid alternate music assignments {ALTERNATE_MUSIC}: {error}")
    try:
        artwork_overrides = load_artwork_overrides(artwork_file)
    except (OSError, TypeError, ValueError, KeyError) as error:
        parser.error(f"invalid artwork overrides {artwork_file}: {error}")
    if args.gallery_title:
        try:
            title_compressor = find_gbcompress()
        except ValueError as error:
            parser.error(str(error))
    if args.full_height_fit:
        from fit_art import FIT_FILTERS, choose_fit

        try:
            fit_choices = load_fit_choices(fit_file)
            for day, choice in fit_choices.items():
                if choice not in FIT_FILTERS:
                    raise ValueError(f"unknown Fit filter for Day {day}: {choice!r}")
        except (OSError, TypeError, ValueError, KeyError) as error:
            parser.error(f"invalid Fit choices {fit_file}: {error}")
    included_tracks = {alternate_tracks[str(day)] for day in days if str(day) in alternate_tracks}
    included_credits = {
        track: credit for track, credit in alternate_credits.items() if track in included_tracks
    }
    subjects = sorted({entry["subject"] for entry in entries if entry.get("subject")})
    if len(subjects) > 255:
        parser.error("the selected canvases have more than 255 subject labels")
    subject_ids = {subject: index for index, subject in enumerate(subjects)}
    if args.preview_dir:
        args.preview_dir.mkdir(parents=True, exist_ok=True)

    generated = {}
    imported = []
    catalog_items = []
    detail_items = []
    fit_items = [] if args.full_height_fit else None
    title_items = []
    bank_usage = {}
    title_capacity = 0
    for index, entry in enumerate(entries):
        bank = FIRST_ART_BANK + index // ART_PER_BANK
        bank_usage[bank] = bank_usage.get(bank, 0) + ART_ENTRY_BYTES
        day = entry["day"]
        source_path = source_assets / entry["local_image"]
        checksum = sha256(source_path.read_bytes()).hexdigest()
        composite = None
        with Image.open(source_path) as raw:
            rgba = raw.convert("RGBA")
            if rgba.getchannel("A").getextrema() != (255, 255):
                composite = (entry.get("palette_hex") or ["#ffffff"])[0]
                rgba = Image.alpha_composite(Image.new("RGBA", rgba.size, composite), rgba)
            source = rgba.convert("RGB")
        if args.detail and (source.width not in DETAIL_SIDES or source.height != source.width):
            parser.error(f"Day {day} has unsupported native detail dimensions {source.width}×{source.height}")

        stats = image_stats(source)
        music_facts = {
            "edge": round(1000 * stats["mean_edge_strength"]),
            "luma": round(1000 * stats["mean_luma"]),
            "chroma": round(1000 * stats["mean_chroma"]),
            "contrast": round(1000 * stats["luma_contrast"]),
            "hue_sector": stats["dominant_hue_sector"],
        }
        placements = entry.get("placements")
        profile = music_profile(day, stats, placements, checksum)
        override = artwork_overrides.get(day, {})
        replacements = override.get("palette_rgb555")
        seam_weight = override.get("palette_seam_weight", 0)
        seam_color_weight = override.get("palette_seam_color_weight", 0)
        encode = partial(encode_tiles, seam_weight=seam_weight, seam_color_weight=seam_color_weight)
        display_source = apply_display_palette(source, replacements)
        (palettes, attributes, tiles, preview), chosen_filter = build_overview(
            display_source, override.get("overview_filter", args.overview_filter),
            encode=encode, seam_weight=seam_weight, seam_color_weight=seam_color_weight,
        )
        thumbnail_attributes, thumbnail_tiles, thumbnail_preview = thumbnail_art(
            display_source, palettes, seam_weight=seam_weight, seam_color_weight=seam_color_weight,
        )
        if args.preview_dir:
            preview.save(args.preview_dir / f"{day}.png")
            thumbnail_preview.save(args.preview_dir / f"{day}-thumbnail.png")

        variable = f"canvas_art_{day}"
        generated_art = [
            "/* Generated by tools/import_canvases.py. */",
            f"#pragma bank {bank}",
            '#include "canvas_art.h"',
            "",
            f"const CanvasArt {variable} = {{",
            c_array(palettes, hex_digits=4),
            c_array(attributes),
            c_array(tiles),
            c_array(thumbnail_tiles),
            "};",
            "",
        ]
        generated[generated_src / f"{variable}.c"] = "\n".join(generated_art)
        palette_name = f"source_palette_{day}"
        palette_words = source_palette(entry, stats, replacements)
        thumbnail_name = f"thumbnail_attributes_{day}"
        catalog_assets = [
            f"static const uint16_t {palette_name}[] = {{",
            "    " + ", ".join(f"0x{word:04x}" for word in palette_words),
            "};",
            "",
            f"static const uint8_t {thumbnail_name}[] = {{",
            "    " + ", ".join(f"0x{attribute:02x}" for attribute in thumbnail_attributes[:15]) + ",",
            "    " + ", ".join(f"0x{attribute:02x}" for attribute in thumbnail_attributes[15:]),
            "};",
            "",
        ]
        rom_title = display_title(entry["title"], day)
        title = json.dumps(rom_title)
        paint_date = FIRST_PAINT_DATE + timedelta(days=day - 1)
        published_date = entry.get("archive_date")
        try:
            archive_date = (date.fromisoformat(published_date) if published_date else
                            paint_date + timedelta(days=1))
        except (TypeError, ValueError) as error:
            raise ValueError(f"Invalid published archive date for Day {day}") from error
        rom_date = f"{MONTH_NAMES[paint_date.month - 1]} {paint_date.day} {paint_date.year}"
        subject_id = subject_ids.get(entry.get("subject"))
        subject_literal = "CANVAS_SUBJECT_UNKNOWN" if subject_id is None else str(subject_id)
        alternate_track = alternate_tracks.get(str(day))
        track_literal = ALTERNATE_TRACKS.get(alternate_track, "MUSIC_TRACK_GENERATED")
        raw_similar = similar_by_day.get(str(day))
        if raw_similar is not None and (not isinstance(raw_similar, list) or any(
                type(related) is not int or not 1 <= related <= 65535 for related in raw_similar)):
            raise ValueError(f"Invalid Similar Canvases source for Day {day}")
        rom_similar = [related for related in dict.fromkeys(raw_similar or [])
                       if related != day and related in day_indices]
        if len(rom_similar) > 255:
            raise ValueError(f"Day {day} has more than 255 in-collection recommendations")
        similar_name = "0"
        if rom_similar:
            similar_name = f"similar_indices_{day}"
            similar_indices = [day_indices[related] for related in rom_similar]
            catalog_assets.extend([
                f"static const CanvasIndex {similar_name}[] = "
                + c_array(similar_indices, hex_digits=4, indent=0, suffix=";"),
                "",
            ])
        title_capacity = max(title_capacity, len(rom_title) + 1)
        entry_bytes = (
            CATALOG_ENTRY_BYTES + len(rom_title) + len(rom_date) + 2
            + 2 * (len(palette_words) + len(rom_similar)) + len(thumbnail_attributes)
        )
        artist_literal = metric_literal(entry.get("artists"), "CANVAS_ARTISTS_UNKNOWN")
        placement_literal = metric_literal(placements, "CANVAS_TOTAL_UNKNOWN", "ul")
        mint_literal = metric_literal(entry.get("minted"), "CANVAS_TOTAL_UNKNOWN", "ul")
        music = ", ".join(str(profile[field]) for field in PROFILE_FIELDS)
        facts = ", ".join(f".{field} = {value}" for field, value in music_facts.items())
        initializer = (
            f"    {{ {{{day}, {title}, {artist_literal}, {placement_literal}, {mint_literal},\n"
            f"        {palette_name}, {len(palette_words)}, {{{music}}},\n"
            f"        {{ {facts} }}, {json.dumps(rom_date)}, {subject_literal}, {track_literal} }},\n"
            f"      {bank}, &{variable}, {thumbnail_name}, {similar_name}, {len(rom_similar)} }},"
        )
        catalog_items.append({
            "art": variable,
            "assets": catalog_assets,
            "initializer": initializer,
            "bytes": entry_bytes,
        })
        rendered_rgb555 = np.rint(np.asarray(preview) * (31 / 255)).astype(np.uint8)
        imported_entry = {
            **entry,
            "rom_bank": bank,
            "rom_catalog_bank": first_catalog_bank + index // CATALOG_PAGE_SIZE,
            "rom_title": rom_title,
            "archive_date": archive_date.isoformat(),
            "paint_date": paint_date.isoformat(),
            "rom_date": rom_date,
            "rom_subject_id": subject_id,
            "similar_days": raw_similar,
            "rom_similar_days": rom_similar,
            "sha256": checksum,
            "art_rgb555_sha256": sha256(rendered_rgb555.tobytes()).hexdigest(),
            "overview_filter": chosen_filter,
            "image_stats": stats,
            "music_profile": profile,
            "music_facts": music_facts,
            "alternate_track": alternate_track,
        }
        if composite is not None:
            imported_entry["alpha_composited_on"] = composite
        if override:
            imported_entry["artwork_override"] = override
        if args.gallery_title:
            title_image = display_source.resize((GALLERY_TITLE_SIDE, GALLERY_TITLE_SIDE), Image.Resampling.LANCZOS)
            title_palettes, title_attrs, title_tiles, title_preview = encode(title_image)
            chunks = gallery_title_chunks(title_palettes, title_attrs, title_tiles, title_compressor)
            title_items.append((day, chunks))
            imported_entry["gallery_title_dimensions"] = list(title_image.size)
            imported_entry["gallery_title_filter"] = "lanczos"
            imported_entry["gallery_title_rgb555_sha256"] = sha256(
                rgb555(np.asarray(title_preview)).astype(np.uint8)
            ).hexdigest()
            if args.preview_dir:
                title_preview.save(args.preview_dir / f"{day}-gallery-title.png")
        if args.detail:
            native_palettes, native_attrs, native_tiles, native_preview = encode(display_source)
            tiles_per_side = source.width // TILE_SIDE
            detail_items.append((tiles_per_side, native_palettes,
                                 detail_bands(day, tiles_per_side, native_tiles, native_attrs)))
            imported_entry["detail_dimensions"] = list(source.size)
            imported_entry["detail_rgb555_sha256"] = sha256(rgb555(np.asarray(native_preview)).astype(np.uint8)).hexdigest()
            if fit_items is not None:
                if source.width == FIT_SIDE:
                    fit_items.append(None)
                    fit_preview = native_preview
                    fit_filter = "native"
                else:
                    (fit_palettes, fit_attrs, fit_tiles, fit_preview), fit_filter = choose_fit(
                        display_source, encode, oklab, preferred=fit_choices.get(day)
                    )
                    fit_tiles_per_side = FIT_SIDE // TILE_SIDE
                    fit_items.append((
                        fit_tiles_per_side, fit_palettes,
                        detail_bands(day, fit_tiles_per_side, fit_tiles, fit_attrs, kind="fit"),
                    ))
                imported_entry["fit_filter"] = fit_filter
                imported_entry["fit_dimensions"] = [FIT_SIDE, FIT_SIDE]
                imported_entry["fit_rgb555_sha256"] = sha256(
                    rgb555(np.asarray(fit_preview)).astype(np.uint8)
                ).hexdigest()
                if args.preview_dir:
                    fit_preview.save(args.preview_dir / f"{day}-fit.png")
        imported.append(imported_entry)

    for page_number in range(page_count):
        offset = page_number * CATALOG_PAGE_SIZE
        page = catalog_items[offset:offset + CATALOG_PAGE_SIZE]
        page_bytes = sum(item["bytes"] for item in page)
        bank = first_catalog_bank + page_number
        bank_usage[bank] = page_bytes
        if page_bytes > ROM_BANK_BYTES:
            raise ValueError(f"Catalog bank {bank} (starting at Day {days[offset]}) needs {page_bytes} bytes")
        generated[generated_src / f"canvas_catalog_page_{page_number}.c"] = "\n".join([
            "/* Generated by tools/import_canvases.py. */",
            f"#pragma bank {bank}",
            '#include "canvas_art.h"',
            "",
            *(f"extern const CanvasArt {item['art']};" for item in page),
            "",
            *(line for item in page for line in item["assets"]),
            f"const CanvasEntry canvas_entries_{page_number}[] = {{",
            *(item["initializer"] for item in page),
            "};",
            "",
        ])

    generated[generated_src / "canvas_catalog.c"] = "\n".join([
        "/* Generated by tools/import_canvases.py. */",
        '#include "canvas_art.h"',
        "",
        *(f"extern const CanvasEntry canvas_entries_{page}[];" for page in range(page_count)),
        "",
        "const CanvasCatalogPage canvas_catalog[CANVAS_CATALOG_PAGE_COUNT] = {",
        *(f"    {{ {first_catalog_bank + page}, canvas_entries_{page} }}," for page in range(page_count)),
        "};",
        "",
    ])
    if args.detail:
        try:
            last_bank = generate_detail(
                generated, generated_src, detail_items, last_bank + 1, page_count, fit_items, bank_usage
            )
        except ValueError as error:
            parser.error(str(error))
    if args.gallery_title:
        try:
            last_bank = generate_gallery_title(generated, generated_src, title_items, bank_usage,
                                               first_catalog_bank, page_count)
        except ValueError as error:
            parser.error(str(error))
    attract_clips = []
    if attract_file:
        from import_attract import generate_attract

        try:
            last_bank, attract_clips = generate_attract(generated, generated_src, attract_file, bank_usage)
            validate_attract_selection(attract_clips, entries)
        except (OSError, ValueError, KeyError, TypeError) as error:
            parser.error(f"invalid attract snapshot {attract_file}: {error}")
    if credits:
        try:
            last_bank = generate_credits(generated, generated_src, credits, bank_usage,
                                         delta_counts=bool(attract_clips))
        except ValueError as error:
            parser.error(str(error))
    generated[generated_src / "canvas_catalog.inc"] = "\n".join([
        "/* Generated by tools/import_canvases.py. */",
        f"#define CANVAS_COUNT {len(days)}u",
        f"#define CANVAS_CATALOG_PAGE_SIZE {CATALOG_PAGE_SIZE}u",
        f"#define CANVAS_CATALOG_PAGE_COUNT {page_count}u",
        f"#define CANVAS_TITLE_CAPACITY {title_capacity}u",
        f"#define CANVAS_SUBJECT_COUNT {len(subjects)}u",
        *(["#define CANVAS_HAS_DETAIL 1"] if args.detail else []),
        *(["#define CANVAS_HAS_FIT 1"] if args.full_height_fit else []),
        *(["#define CANVAS_HAS_GALLERY_TITLE 1"] if args.gallery_title else []),
        *(["#define CANVAS_HAS_ALTERNATE_MUSIC 1"] if included_tracks else []),
        *([f"#define CANVAS_CREDIT_COUNT {len(credits)}u"] if credits else []),
        *(["#define CANVAS_HAS_ATTRACT_VIDEO 1", f"#define CANVAS_ATTRACT_CLIP_COUNT {len(attract_clips)}u"]
          if attract_clips else []),
        *(["#define CANVAS_HAS_CREDIT_DELTAS 1"] if attract_clips else []),
        "#define CANVAS_SUBJECT_NAMES { \\",
        *(f"    {json.dumps(subject)}, \\" for subject in subjects),
        '    "Unknown" \\',
        "}",
        "",
    ])
    generated[generated_assets / "manifest.json"] = json.dumps(
        {
            **source_manifest,
            "rom_collection": {
                "source_manifest": str(source_file),
                "source_count": len(source_manifest["canvases"]),
                "canvas_count": len(days),
                "first_day": days[0],
                "last_day": days[-1],
                "requested_days": requested_days,
                "requested_subjects": requested_subjects,
                "catalog_pages": page_count,
                "last_rom_bank": last_bank,
                "overview_filter": args.overview_filter,
                "detail": args.detail,
                **({"full_height_fit": True} if args.full_height_fit else {}),
                **({"gallery_title": True} if args.gallery_title else {}),
                **({"credited_artists": len(credits)} if credits else {}),
            },
            "archive_date_convention": {
                "calendar": "Published archive date, or the day after the painting date when unavailable",
                "first_day": (FIRST_PAINT_DATE + timedelta(days=1)).isoformat(),
                "source": "https://basepaint.xyz/canvas/1",
            },
            "paint_date_convention": {
                "calendar": "The calendar day the canvas opened for painting, as shown in the player",
                "first_day": FIRST_PAINT_DATE.isoformat(),
                "source": "https://basepaint.xyz/gallery",
            },
            "similar_canvases": {
                **{key: similar_snapshot.get(key) for key in ("source", "verified_at", "method")},
                "source_snapshot": str(similar_file) if similar_snapshot else None,
                "verified_days": sum(isinstance(similar_by_day.get(str(day)), list) for day in days),
                "rom_filter": "Preserve source rank, retain only days included in the ROM, and remove duplicates and the anchor day.",
            },
            "alternate_music": included_credits,
            **({"attract_clips": attract_clips} if attract_clips else {}),
            **({"artist_credits": {"source": credit_snapshot.get("source"),
                                   "metric": credit_snapshot.get("metric"),
                                   "verified_at": credit_snapshot.get("verified_at"),
                                   "contributors": credits}} if credits else {}),
            "rom_subjects": subjects,
            "canvases": imported,
        },
        ensure_ascii=False,
        indent=2,
    ) + "\n"
    generated_src.mkdir(parents=True, exist_ok=True)
    generated_assets.mkdir(parents=True, exist_ok=True)
    finish_import(generated, generated_src)


if __name__ == "__main__":
    main()
