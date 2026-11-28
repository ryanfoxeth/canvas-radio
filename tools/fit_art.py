"""Compare 144-pixel encodes of full-canvas pixel artwork."""

from functools import lru_cache

import numpy as np
from PIL import Image


FIT_SIDE = 144
FIT_FILTERS = ("nearest", "area", "area-stroke", "lanczos", "balanced")


@lru_cache(maxsize=4)
def coverage_weights(source_side):
    edges = np.arange(FIT_SIDE + 1) * (source_side / FIT_SIDE)
    starts = np.floor(edges[:-1]).astype(int)
    indices = starts[:, None] + np.arange(int(np.ceil(source_side / FIT_SIDE)) + 1)
    weights = np.clip(
        np.minimum(edges[1:, None], indices + 1) - np.maximum(edges[:-1, None], indices),
        0.0, 1.0,
    )
    return indices.clip(0, source_side - 1), (weights / weights.sum(axis=1, keepdims=True)).astype(np.float32)


def area_average(pixels):
    """Account for fractional source pixel coverage at noninteger ratios."""
    indices, weights = coverage_weights(pixels.shape[0])
    columns = np.einsum("ij,kij...->ki...", weights, pixels[:, indices])
    return np.einsum("ij,ij...->i...", weights, columns[indices])


def narrow_strokes(pixels, lightness):
    """Detect connected thin marks with a contrasting neighboring pixel."""
    strokes = np.zeros(pixels.shape[:2], dtype=bool)
    for row, col in ((0, 1), (1, 0), (1, 1), (1, -1)):
        along_a = np.roll(pixels, (row, col), axis=(0, 1))
        along_b = np.roll(pixels, (-row, -col), axis=(0, 1))
        connected = ((pixels == along_a).all(axis=2) & (pixels == along_b).all(axis=2))
        a = np.abs(lightness - np.roll(lightness, (-col, row), axis=(0, 1)))
        b = np.abs(lightness - np.roll(lightness, (col, -row), axis=(0, 1)))
        strokes |= connected & (np.minimum(a, b) > 0.10)
    strokes[[0, -1], :] = False
    strokes[:, [0, -1]] = False
    return strokes


def image_from_rgb(pixels):
    return Image.fromarray(np.rint(pixels).clip(0, 255).astype(np.uint8))


def fit_inputs(source, pixels, strokes):
    whole = area_average(pixels)
    weights = 1.0 + 0.95 * strokes.astype(np.float32)
    protected = area_average(pixels * weights[..., None]) / area_average(weights)[..., None]
    area = image_from_rgb(whole)
    area_stroke = image_from_rgb(protected)
    lanczos = source.resize((FIT_SIDE, FIT_SIDE), Image.Resampling.LANCZOS)
    return {
        "nearest": source.resize((FIT_SIDE, FIT_SIDE), Image.Resampling.NEAREST),
        "area": area,
        "area-stroke": area_stroke,
        "lanczos": lanczos,
        "balanced": Image.blend(area_stroke, lanczos, 0.45),
    }


def fit_variants(source, encode_tiles, oklab, filters=FIT_FILTERS):
    """Return encoded candidates and per-canvas error scores at screen size."""
    pixels = np.asarray(source, dtype=np.float32)
    original = oklab(pixels / 255)
    strokes = narrow_strokes(pixels, original[..., 0])
    reference = area_average(original)
    coverage = area_average(strokes.astype(np.float32))
    stroke_sum = area_average(original * strokes[..., None])
    stroke_reference = stroke_sum / np.maximum(coverage[..., None], 1e-6)

    def score(preview):
        converted = oklab(np.asarray(preview) / 255)
        difference = converted - reference
        composition_error = (difference ** 2).sum(axis=2).mean()
        edge_error = sum((np.diff(difference[..., 0], axis=axis) ** 2).mean() for axis in (0, 1))
        stroke_error = (((converted - stroke_reference) ** 2).sum(axis=2) * coverage).mean()
        return float(composition_error + 0.17 * edge_error + 0.50 * stroke_error)

    inputs = fit_inputs(source, pixels, strokes)
    choices = {}
    for name in filters:
        encoded = encode_tiles(inputs[name])
        choices[name] = encoded, score(encoded[-1])
    return choices


def choose_fit(source, encode_tiles, oklab, *, preferred=None):
    if source.size == (FIT_SIDE, FIT_SIDE):
        return encode_tiles(source), "native"
    filters = FIT_FILTERS if preferred is None else (preferred,)
    choices = fit_variants(source, encode_tiles, oklab, filters)
    name = min(choices, key=lambda candidate: choices[candidate][1])
    return choices[name][0], name
