#ifndef CANVAS_RADIO_GALLERY_TITLE_H
#define CANVAS_RADIO_GALLERY_TITLE_H

#include <gb/gb.h>

#include "canvases.h"

#define GALLERY_TITLE_ART_X 0u
#define GALLERY_TITLE_ART_Y 3u
#define GALLERY_TITLE_ART_TILES 14u

/* Load complete artwork into the gallery map in the hidden palette state. */
uint8_t gallery_title_load(CanvasIndex index) BANKED;
void gallery_title_brightness(uint8_t brightness) BANKED;

#ifdef CANVAS_HAS_GALLERY_TITLE
#define GALLERY_TITLE_CHUNK_COUNT 4u

typedef struct {
    const uint8_t *data;
    uint8_t bank;
} GalleryTitleChunk;

typedef struct {
    GalleryTitleChunk chunks[GALLERY_TITLE_CHUNK_COUNT];
} GalleryTitleEntry;

typedef struct {
    uint8_t bank;
    const GalleryTitleEntry *entries;
} GalleryTitlePage;

extern const GalleryTitlePage canvas_gallery_title_pages[CANVAS_CATALOG_PAGE_COUNT];
#endif

#endif
