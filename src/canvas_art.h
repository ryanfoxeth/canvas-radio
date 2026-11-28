#ifndef CANVAS_RADIO_CANVAS_ART_H
#define CANVAS_RADIO_CANVAS_ART_H

#include <stdint.h>

#include "canvases.h"

#define ART_TILES_PER_SIDE 16
#define ART_TILE_COUNT 256
#define ART_PALETTE_COUNT 7
#define ART_THUMBNAIL_TILE_COUNT (CANVAS_THUMBNAIL_SIDE * CANVAS_THUMBNAIL_SIDE)

typedef struct {
    uint16_t palettes[ART_PALETTE_COUNT * 4];
    uint8_t attributes[ART_TILE_COUNT];
    uint8_t tiles[ART_TILE_COUNT * 16];
    uint8_t thumbnail[ART_THUMBNAIL_TILE_COUNT * 16];
} CanvasArt;

typedef struct {
    CanvasInfo info;
    uint8_t bank;
    const CanvasArt *art;
    const uint8_t *thumbnail_attributes;
    const CanvasIndex *similar_indices;
    uint8_t similar_count;
} CanvasEntry;

typedef struct {
    uint8_t bank;
    const CanvasEntry *entries;
} CanvasCatalogPage;

extern const CanvasCatalogPage canvas_catalog[CANVAS_CATALOG_PAGE_COUNT];

#endif
