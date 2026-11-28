#include <gb/cgb.h>
#include <gb/gb.h>
#include <stddef.h>
#include <string.h>

#include "canvas_art.h"
#include "display.h"

/* The gallery uses signed BG tile IDs: 0 starts at 9000, and 128 at 8800. */
#define BG_TILE_ZERO 0x9000u
#define BG_TILE_128 0x8800u
#define ART_FIRST_HALF_BYTES (128u * DISPLAY_TILE_BYTES)
#define ART_NEXT_BLOCK_BYTES (ART_FIRST_HALF_BYTES - DISPLAY_UPLOAD_BYTES)
#define ART_LAST_BLOCK_BYTES (ART_TILE_COUNT * DISPLAY_TILE_BYTES - 2u * DISPLAY_UPLOAD_BYTES)
#define THUMBNAIL_VRAM (BG_TILE_128 + (CANVAS_THUMBNAIL_FIRST_TILE - 128u) * DISPLAY_TILE_BYTES)

static CanvasInfo selected_info;
static char selected_title[CANVAS_TITLE_CAPACITY];
static char selected_date[CANVAS_DATE_CAPACITY];
static uint16_t selected_swatches[CANVAS_SWATCH_LIMIT];
static uint8_t selected_thumbnail_attributes[ART_THUMBNAIL_TILE_COUNT];
static CanvasIndex selected_index = CANVAS_COUNT;
static uint8_t selected_bank;
static const CanvasArt *selected_art;
static const char *const subject_names[] = CANVAS_SUBJECT_NAMES;

/* The caller validates the index and restores its original ROM bank after using
 * the entry and any of its pointers. The page directory is in the fixed bank. */
static const CanvasEntry *read_entry(CanvasIndex index) {
    const CanvasCatalogPage *page = &canvas_catalog[index / CANVAS_CATALOG_PAGE_SIZE];
    SWITCH_ROM(page->bank);
    return &page->entries[index % CANVAS_CATALOG_PAGE_SIZE];
}

static uint8_t select_canvas(CanvasIndex index) {
    const CanvasEntry *entry;
    uint8_t previous_bank;

    if (index >= CANVAS_COUNT) {
        return 0u;
    }
    if (index == selected_index) {
        return 1u;
    }

    previous_bank = CURRENT_BANK;
    entry = read_entry(index);
    selected_info = entry->info;
    selected_bank = entry->bank;
    selected_art = entry->art;
    strcpy(selected_title, selected_info.title);
    strcpy(selected_date, selected_info.date);
    memcpy(selected_swatches, selected_info.palette,
           selected_info.palette_count * sizeof(*selected_swatches));
    memcpy(selected_thumbnail_attributes, entry->thumbnail_attributes,
           sizeof(selected_thumbnail_attributes));
    SWITCH_ROM(previous_bank);

    selected_info.title = selected_title;
    selected_info.date = selected_date;
    selected_info.palette = selected_swatches;
    selected_index = index;
    return 1u;
}

const CanvasInfo *canvas_get_info(CanvasIndex index) {
    return select_canvas(index) ? &selected_info : NULL;
}

uint8_t canvas_subject(CanvasIndex index) {
    uint8_t subject;
    uint8_t previous_bank;

    if (index >= CANVAS_COUNT) {
        return CANVAS_SUBJECT_UNKNOWN;
    }
    if (index == selected_index) {
        return selected_info.subject;
    }

    previous_bank = CURRENT_BANK;
    subject = read_entry(index)->info.subject;
    SWITCH_ROM(previous_bank);
    return subject;
}

const char *canvas_subject_name(uint8_t subject) {
#if CANVAS_SUBJECT_COUNT == 0u
    (void)subject;
    return subject_names[0];
#else
    if (subject >= CANVAS_SUBJECT_COUNT) {
        subject = CANVAS_SUBJECT_COUNT;
    }
    return subject_names[subject];
#endif
}

uint8_t canvas_similar_count(CanvasIndex index) {
    uint8_t count;
    uint8_t previous_bank;

    if (index >= CANVAS_COUNT) return 0u;

    previous_bank = CURRENT_BANK;
    count = read_entry(index)->similar_count;
    SWITCH_ROM(previous_bank);
    return count;
}

CanvasIndex canvas_similar_at(CanvasIndex index, uint8_t rank) {
    const CanvasEntry *entry;
    CanvasIndex result = CANVAS_COUNT;
    uint8_t previous_bank;

    if (index >= CANVAS_COUNT) return result;

    previous_bank = CURRENT_BANK;
    entry = read_entry(index);
    if (rank < entry->similar_count) result = entry->similar_indices[rank];
    SWITCH_ROM(previous_bank);
    return result;
}

CanvasIndex canvas_index_for_day(uint16_t day) {
    const uint8_t previous_bank = CURRENT_BANK;
    CanvasIndex low = 0u;
    CanvasIndex high = CANVAS_COUNT;

    while (low < high) {
        const CanvasIndex middle = low + (high - low) / 2u;
        const uint16_t candidate = read_entry(middle)->info.day;

        if (candidate == day) {
            SWITCH_ROM(previous_bank);
            return middle;
        }
        if (candidate < day) low = middle + 1u;
        else high = middle;
    }
    SWITCH_ROM(previous_bank);
    return CANVAS_COUNT;
}

void canvas_init_art_map(void) {
    uint8_t art_row[ART_TILES_PER_SIDE];

    VBK_REG = VBK_TILES;
    for (uint8_t row = 0; row < ART_TILES_PER_SIDE; ++row) {
        for (uint8_t column = 0; column < ART_TILES_PER_SIDE; ++column) {
            art_row[column] = row * ART_TILES_PER_SIDE + column;
        }
        set_bkg_tiles(0, 1 + row, ART_TILES_PER_SIDE, 1, art_row);
    }
}

void canvas_load_art_at_row(CanvasIndex index, uint8_t row) {
    uint8_t *const upload = display_upload_buffer();
    uint8_t previous_bank;

    if (!select_canvas(index)) {
        return;
    }

    previous_bank = CURRENT_BANK;
    SWITCH_ROM(selected_bank);

    /* Stage each set in WRAM so even the older, unaligned ROM artwork can use
     * a fast DMA upload. Each batch fits into its own VBlank. */
    memcpy(upload, selected_art->tiles, DISPLAY_UPLOAD_BYTES);
    display_wait_vblank();
    VBK_REG = VBK_TILES;
    display_copy_vram(upload, BG_TILE_ZERO, DISPLAY_UPLOAD_BYTES);

    memcpy(upload, selected_art->tiles + DISPLAY_UPLOAD_BYTES, DISPLAY_UPLOAD_BYTES);
    display_wait_vblank();
    display_copy_vram(upload, BG_TILE_ZERO + DISPLAY_UPLOAD_BYTES, ART_NEXT_BLOCK_BYTES);
    display_copy_vram(upload + ART_NEXT_BLOCK_BYTES, BG_TILE_128,
                      DISPLAY_UPLOAD_BYTES - ART_NEXT_BLOCK_BYTES);

    memcpy(upload, selected_art->tiles + 2u * DISPLAY_UPLOAD_BYTES, ART_LAST_BLOCK_BYTES);
    memcpy(upload + ART_LAST_BLOCK_BYTES, selected_art->thumbnail, sizeof(selected_art->thumbnail));
    display_wait_vblank();
    display_copy_vram(upload, BG_TILE_128 + ART_FIRST_HALF_BYTES - ART_LAST_BLOCK_BYTES, ART_LAST_BLOCK_BYTES);
    VBK_REG = VBK_ATTRIBUTES;
    display_copy_vram(upload + ART_LAST_BLOCK_BYTES, THUMBNAIL_VRAM, sizeof(selected_art->thumbnail));

    set_bkg_attributes(0u, row, ART_TILES_PER_SIDE, ART_TILES_PER_SIDE, selected_art->attributes);
    SWITCH_ROM(previous_bank);
}

void canvas_load_art(CanvasIndex index) {
    canvas_load_art_at_row(index, 1u);
}

void canvas_load_thumbnail(CanvasIndex index) {
    uint8_t *const upload = display_upload_buffer();
    const uint8_t previous_bank = CURRENT_BANK;

    if (!select_canvas(index)) return;
    SWITCH_ROM(selected_bank);
    memcpy(upload, selected_art->thumbnail, sizeof(selected_art->thumbnail));
    SWITCH_ROM(previous_bank);

    display_wait_vblank();
    VBK_REG = VBK_ATTRIBUTES;
    display_copy_vram(upload, THUMBNAIL_VRAM, sizeof(selected_art->thumbnail));
    VBK_REG = VBK_TILES;
}

void canvas_set_art_brightness(CanvasIndex index, uint8_t brightness) {
    const palette_color_t backdrop = GALLERY_BACKDROP;
    palette_color_t colors[ART_PALETTE_COUNT * 4u];
    uint8_t previous_bank;

    if (!select_canvas(index)) return;

    previous_bank = CURRENT_BANK;
    SWITCH_ROM(selected_bank);
    if (brightness == CANVAS_ART_FULL) {
        memcpy(colors, selected_art->palettes, sizeof(colors));
    } else {
        for (uint8_t i = 0u; i < ART_PALETTE_COUNT * 4u; ++i) {
            const palette_color_t color = selected_art->palettes[i];
            /* Average each packed 5-bit channel without carrying into its neighbor. */
            colors[i] = brightness == CANVAS_ART_HIDDEN ? backdrop :
                (color & backdrop) + (((color ^ backdrop) & 0x7bdeu) >> 1u);
        }
    }

    SWITCH_ROM(previous_bank);
    display_wait_vblank();
    set_bkg_palette(0, ART_PALETTE_COUNT, colors);
}

const uint8_t *canvas_get_thumbnail_attributes(CanvasIndex index) {
    return select_canvas(index) ? selected_thumbnail_attributes : NULL;
}
