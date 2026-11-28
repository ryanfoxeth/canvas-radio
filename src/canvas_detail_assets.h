#ifndef CANVAS_RADIO_DETAIL_ASSETS_H
#define CANVAS_RADIO_DETAIL_ASSETS_H

#include <stdint.h>

#include "canvas_art.h"

#define CANVAS_DETAIL_BAND_ROWS 8u
#define CANVAS_DETAIL_MAX_BANDS 4u

typedef struct {
    const uint8_t *tiles;
    const uint8_t *attributes;
    uint8_t bank;
} CanvasDetailBand;

typedef struct {
    uint8_t tiles_per_side;
    uint16_t palettes[ART_PALETTE_COUNT * 4u];
    CanvasDetailBand bands[CANVAS_DETAIL_MAX_BANDS];
} CanvasDetailAsset;

typedef struct {
    uint8_t bank;
    const CanvasDetailAsset *assets;
} CanvasDetailPage;

#ifdef CANVAS_HAS_DETAIL
extern const CanvasDetailPage canvas_detail_pages[CANVAS_CATALOG_PAGE_COUNT];
#endif

#ifdef CANVAS_HAS_FIT
extern const CanvasDetailPage canvas_fit_pages[CANVAS_CATALOG_PAGE_COUNT];
#endif

#endif
