#pragma bank 255

#include <gb/cgb.h>

#include "canvas_art.h"
#include "display.h"
#include "gallery_title.h"

#ifdef CANVAS_HAS_GALLERY_TITLE
#include <gbdk/zx0decompress.h>
#include <string.h>

#define TITLE_FIRST_BYTES DISPLAY_UPLOAD_BYTES
#define TITLE_SECOND_BYTES (32u * DISPLAY_TILE_BYTES)
#define TITLE_THIRD_BYTES (68u * DISPLAY_TILE_BYTES)
#define TITLE_COLOR_COUNT (ART_PALETTE_COUNT * 4u)

static palette_color_t title_palettes[TITLE_COLOR_COUNT];

static void read_title_entry(CanvasIndex index, GalleryTitleEntry *entry) NONBANKED {
    const GalleryTitlePage *page = &canvas_gallery_title_pages[index / CANVAS_CATALOG_PAGE_SIZE];
    const uint8_t previous_bank = CURRENT_BANK;

    SWITCH_ROM(page->bank);
    *entry = page->entries[index % CANVAS_CATALOG_PAGE_SIZE];
    SWITCH_ROM(previous_bank);
}

static void decode_title_chunk(const GalleryTitleChunk *chunk, uint8_t *output) NONBANKED {
    const uint8_t previous_bank = CURRENT_BANK;

    SWITCH_ROM(chunk->bank);
    zx0_decompress((void *)chunk->data, output);
    SWITCH_ROM(previous_bank);
}

void gallery_title_brightness(uint8_t brightness) BANKED {
    palette_color_t colors[TITLE_COLOR_COUNT];
    const palette_color_t backdrop = GALLERY_BACKDROP;

    if (brightness == CANVAS_ART_FULL) {
        display_wait_vblank();
        set_bkg_palette(0u, ART_PALETTE_COUNT, title_palettes);
        return;
    }
    for (uint8_t index = 0u; index < TITLE_COLOR_COUNT; ++index) {
        const palette_color_t color = title_palettes[index];
        colors[index] = brightness == CANVAS_ART_HIDDEN ? backdrop :
            (color & backdrop) + (((color ^ backdrop) & 0x7bdeu) >> 1u);
    }
    display_wait_vblank();
    set_bkg_palette(0u, ART_PALETTE_COUNT, colors);
}

uint8_t gallery_title_load(CanvasIndex index) BANKED {
    if (index >= CANVAS_COUNT) return 0u;

    GalleryTitleEntry entry;
    uint8_t *const upload = display_upload_buffer();
    uint8_t ids[GALLERY_TITLE_ART_TILES];
    uint8_t tile = 0u;

    read_title_entry(index, &entry);
    gallery_title_brightness(CANVAS_ART_HIDDEN);

    decode_title_chunk(&entry.chunks[0], upload);
    memcpy(title_palettes, upload, sizeof(title_palettes));
    set_bkg_attributes(GALLERY_TITLE_ART_X, GALLERY_TITLE_ART_Y,
                       GALLERY_TITLE_ART_TILES, GALLERY_TITLE_ART_TILES,
                       upload + sizeof(title_palettes));

    decode_title_chunk(&entry.chunks[1], upload);
    display_wait_vblank();
    display_copy_vram(upload, 0x9000u, TITLE_FIRST_BYTES);

    decode_title_chunk(&entry.chunks[2], upload);
    display_wait_vblank();
    display_copy_vram(upload, 0x9000u + TITLE_FIRST_BYTES, TITLE_SECOND_BYTES);

    decode_title_chunk(&entry.chunks[3], upload);
    display_wait_vblank();
    display_copy_vram(upload, 0x8800u, TITLE_THIRD_BYTES);

    for (uint8_t row = 0u; row < GALLERY_TITLE_ART_TILES; ++row) {
        for (uint8_t column = 0u; column < GALLERY_TITLE_ART_TILES; ++column) ids[column] = tile++;
        set_bkg_tiles(GALLERY_TITLE_ART_X, GALLERY_TITLE_ART_Y + row,
                      GALLERY_TITLE_ART_TILES, 1u, ids);
    }
    return 1u;
}

#else

uint8_t gallery_title_load(CanvasIndex index) BANKED {
    (void)index;
    return 0u;
}

void gallery_title_brightness(uint8_t brightness) BANKED {
    (void)brightness;
}

#endif
