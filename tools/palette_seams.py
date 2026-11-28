"""Reduce artificial edges between independently paletted Game Boy tiles."""

from math import isqrt

import numpy as np


def edge_weights(first, second, tolerance):
    distance = np.linalg.norm(first - second, axis=-1)
    return np.maximum(1.0 - distance / tolerance, 0.0)


def stabilize_palette_indices(source_tiles, color_lab, nearest_colors, error_by_tile, attributes, *,
                              weight, source_tolerance):
    """Reassign existing palettes to minimize color error and false tile edges.

    Source tiles use tile-major order with per-pixel OKLab.
    ``nearest_colors`` holds one output color ID per tile, candidate palette,
    and tile pixel. ``color_lab`` describes those RGB555 output colors.
    ``error_by_tile`` and ``attributes`` hold the existing unary loss and choices.
    """
    if not weight or len(attributes) <= 1:
        return attributes

    side = isqrt(len(attributes))
    palette_count = error_by_tile.shape[1]
    source = source_tiles.reshape(side, side, *source_tiles.shape[1:])
    choices = nearest_colors.reshape(side, side, palette_count, *source_tiles.shape[1:3])
    choices = np.moveaxis(choices, 2, -1)
    color_cost = ((color_lab[:, None] - color_lab[None, :]) ** 2).sum(axis=-1)

    # Penalize color differences created where the original edge is flat.
    x_weight = edge_weights(source[:, :-1, :, -1], source[:, 1:, :, 0], source_tolerance)
    y_weight = edge_weights(source[:-1, :, -1, :], source[1:, :, 0, :], source_tolerance)
    left, right = choices[:, :-1, :, -1], choices[:, 1:, :, 0]
    top, bottom = choices[:-1, :, -1, :], choices[1:, :, 0, :]
    x_cost = (color_cost[left[..., None], right[..., None, :]] * x_weight[..., None, None]).sum(axis=2)
    y_cost = (color_cost[top[..., None], bottom[..., None, :]] * y_weight[..., None, None]).sum(axis=2)
    x_cost *= weight
    y_cost *= weight

    assigned = attributes.reshape(side, side).copy()
    unary = error_by_tile.reshape(side, side, palette_count)
    checkerboard = np.indices((side, side)).sum(axis=0) % 2
    # Opposite checkerboard cells are independent within each pass. Leave
    # ties untouched and stop once neither half improves its local cost.
    for _ in range(12):
        changed = False
        for parity in (0, 1):
            score = unary.copy()
            score[:, :-1] += np.take_along_axis(x_cost, assigned[:, 1:, None, None], axis=3)[..., 0]
            score[:, 1:] += np.take_along_axis(x_cost, assigned[:, :-1, None, None], axis=2)[..., 0, :]
            score[:-1] += np.take_along_axis(y_cost, assigned[1:, :, None, None], axis=3)[..., 0]
            score[1:] += np.take_along_axis(y_cost, assigned[:-1, :, None, None], axis=2)[..., 0, :]
            choice = score.argmin(axis=2)
            best = np.take_along_axis(score, choice[..., None], axis=2)[..., 0]
            current = np.take_along_axis(score, assigned[..., None], axis=2)[..., 0]
            improved = (checkerboard == parity) & (best + 1e-12 < current)
            assigned[improved] = choice[improved]
            changed |= improved.any()
        if not changed:
            break
    return assigned.ravel()


def optimize_tile_colors(source_tiles, color_lab, errors, palettes, attributes, *, weight, source_tolerance):
    """Keep repeated source colors together while choosing their palette slots.

    A single assignment applies to every occurrence of a source color in a
    tile. This lets flat areas cross a tile edge without pushing the color
    change one pixel inside the tile.
    """
    tile_count, tile_width, _, _ = source_tiles.shape
    colors_per_tile = tile_width * tile_width
    positions = np.arange(tile_count * colors_per_tile).reshape(tile_count, colors_per_tile)
    groups = np.empty_like(positions)
    for tile, colors in enumerate(source_tiles.reshape(tile_count, colors_per_tile, 3)):
        _, groups[tile] = np.unique(colors.round(5), axis=0, return_inverse=True)
    groups = (groups + positions[:, :1]).reshape(tile_count, tile_width, tile_width)

    group_errors = np.zeros((positions.size, len(color_lab)))
    np.add.at(group_errors, groups, errors)
    per_tile_errors = group_errors.reshape(tile_count, colors_per_tile, len(color_lab))
    attrs = attributes.copy()
    group_colors = np.take_along_axis(per_tile_errors, palettes[attrs, None, :], axis=2).argmin(axis=2)
    selected = palettes[attrs[:, None], group_colors].ravel()

    side = isqrt(tile_count)
    grid = np.arange(tile_count).reshape(side, side)
    grid_colors = source_tiles[grid]
    x_weight = weight * edge_weights(grid_colors[:, :-1, :, -1], grid_colors[:, 1:, :, 0], source_tolerance)
    y_weight = weight * edge_weights(grid_colors[:-1, :, -1, :], grid_colors[1:, :, 0, :], source_tolerance)
    grid_groups = groups[grid]
    left, right = grid_groups[:, :-1, :, -1], grid_groups[:, 1:, :, 0]
    top, bottom = grid_groups[:-1, :, -1, :], grid_groups[1:, :, 0, :]
    color_difference = ((color_lab[:, None] - color_lab[None, :]) ** 2).sum(axis=-1)
    # Resolve the more visible false lines first when exact matches are impossible.
    seam_cost = color_difference + 2 * np.maximum(color_difference - 0.10 ** 2, 0)
    parity = np.indices((side, side)).sum(axis=0).ravel() % 2
    halves = tuple(np.flatnonzero(parity == member) for member in (0, 1))

    for _ in range(18):
        previous = selected.copy()
        for tiles in halves:
            totals = group_errors.copy()
            np.add.at(totals, left, x_weight[..., None] * seam_cost[selected[right]])
            np.add.at(totals, right, x_weight[..., None] * seam_cost[selected[left]])
            np.add.at(totals, top, y_weight[..., None] * seam_cost[selected[bottom]])
            np.add.at(totals, bottom, y_weight[..., None] * seam_cost[selected[top]])
            options = totals.reshape(per_tile_errors.shape)[tiles][..., palettes]
            choices = options.min(axis=-1).sum(axis=1).argmin(axis=-1)
            local = options[np.arange(len(tiles)), :, choices].argmin(axis=-1)
            attrs[tiles] = choices
            selected[positions[tiles]] = palettes[choices[:, None], local]
        if np.array_equal(previous, selected):
            break

    local = (selected[groups][..., None] == palettes[attrs, None, None, :]).argmax(axis=-1)
    return attrs, local
