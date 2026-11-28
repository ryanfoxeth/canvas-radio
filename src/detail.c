#pragma bank 1

#include <gb/cgb.h>
#include <string.h>

#include "canvas_detail_assets.h"
#include "detail.h"
#include "display.h"

#define TILE_BANK_BIT 0x08u
#define MARGIN_ATTRIBUTES (TILE_BANK_BIT | 7u)
#define OVERVIEW_SCROLL_X 251u
#define FIT_SCROLL_X 240u

static CanvasIndex detail_index = CANVAS_COUNT;
uint16_t detail_x;
uint16_t detail_y;
uint8_t detail_scale;

#ifdef CANVAS_HAS_DETAIL

#define FIT_TILES 18u
#define FULL_TILES 32u
#define CACHE_COLUMNS (DISPLAY_COLUMNS + 2u)
#define CACHE_ROWS (DISPLAY_ROWS + 2u)
#define SOURCE_STRIP_TILES ((CACHE_COLUMNS + 2u) / 2u)
#define FIRST_EXTRA_TILE 52u
#define OVERVIEW_DAY_TILE 96u
#define OVERVIEW_DAY_TILES 4u
#define PAN_STEP 2u

static CanvasDetailAsset detail_asset;
static uint8_t strip_ids[CACHE_COLUMNS];
static uint8_t strip_attrs[CACHE_COLUMNS];
static uint8_t source_tiles[SOURCE_STRIP_TILES * DISPLAY_TILE_BYTES];
static uint8_t source_attrs[SOURCE_STRIP_TILES];
static uint16_t fit_return_x;
static uint16_t fit_return_y;

/* Only fixed-bank code may change the ROM bank that holds this renderer. */
static void select_detail_asset(const CanvasDetailPage *pages, CanvasIndex index) NONBANKED {
    const CanvasDetailPage *page = &pages[index / CANVAS_CATALOG_PAGE_SIZE];
    const uint8_t previous_bank = CURRENT_BANK;

    SWITCH_ROM(page->bank);
    detail_asset = page->assets[index % CANVAS_CATALOG_PAGE_SIZE];
    SWITCH_ROM(previous_bank);
}

static void read_source_row(uint8_t x, uint8_t y, uint8_t width, uint8_t *pixels, uint8_t *attributes) NONBANKED {
    const CanvasDetailBand *band = &detail_asset.bands[y / CANVAS_DETAIL_BAND_ROWS];
    const uint16_t offset = (uint16_t)(y % CANVAS_DETAIL_BAND_ROWS) * detail_asset.tiles_per_side + x;
    const uint8_t previous_bank = CURRENT_BANK;

    SWITCH_ROM(band->bank);
    memcpy(pixels, band->tiles + offset * DISPLAY_TILE_BYTES, (uint16_t)width * DISPLAY_TILE_BYTES);
    memcpy(attributes, band->attributes + offset, width);
    SWITCH_ROM(previous_bank);
}

static void read_source_column(uint8_t x, uint8_t y, uint8_t height, uint8_t *pixels, uint8_t *attributes) NONBANKED {
    const CanvasDetailBand *band = &detail_asset.bands[y / CANVAS_DETAIL_BAND_ROWS];
    const uint8_t previous_bank = CURRENT_BANK;
    uint8_t line = y % CANVAS_DETAIL_BAND_ROWS;

    SWITCH_ROM(band->bank);
    for (uint8_t i = 0; i < height; ++i) {
        const uint16_t offset = (uint16_t)line * detail_asset.tiles_per_side + x;
        memcpy(pixels, band->tiles + offset * DISPLAY_TILE_BYTES, DISPLAY_TILE_BYTES);
        attributes[i] = band->attributes[offset];
        pixels += DISPLAY_TILE_BYTES;
        if (++line == CANVAS_DETAIL_BAND_ROWS && i + 1u < height) {
            line = 0;
            ++band;
            SWITCH_ROM(band->bank);
        }
    }
    SWITCH_ROM(previous_bank);
}

static const uint8_t doubled_nibbles[16] = {
    0x00u, 0x03u, 0x0cu, 0x0fu, 0x30u, 0x33u, 0x3cu, 0x3fu,
    0xc0u, 0xc3u, 0xccu, 0xcfu, 0xf0u, 0xf3u, 0xfcu, 0xffu
};

/* One 4×4 quadrant of the source tile becomes an 8×8 tile. Duplicate
 * each nibble's bits within its plane, then write the row twice. */
static void double_quadrant(const uint8_t *source, uint8_t *pixels, uint8_t x, uint8_t y) {
    if (y & 1u) source += 8u;
    for (uint8_t row = 4u; row; --row) {
        uint8_t low = *source++;
        uint8_t high = *source++;
        if (!(x & 1u)) {
            low >>= 4u;
            high >>= 4u;
        }
        low = doubled_nibbles[low & 15u];
        high = doubled_nibbles[high & 15u];
        *pixels++ = low;
        *pixels++ = high;
        *pixels++ = low;
        *pixels++ = high;
    }
}

static void read_detail_row(uint8_t x, uint8_t y, uint8_t width, uint8_t *pixels) {
    if (detail_scale != 2u) {
        read_source_row(x, y, width, pixels, strip_attrs);
        return;
    }

    const uint8_t first = x >> 1u;
    const uint8_t count = ((x & 1u) + width + 1u) >> 1u;
    read_source_row(first, y >> 1u, count, source_tiles, source_attrs);
    for (uint8_t i = 0u; i < width; ++i, ++x) {
        const uint8_t slot = (x >> 1u) - first;
        double_quadrant(source_tiles + (uint16_t)slot * DISPLAY_TILE_BYTES, pixels, x, y);
        strip_attrs[i] = source_attrs[slot];
        pixels += DISPLAY_TILE_BYTES;
    }
}

static void read_detail_column(uint8_t x, uint8_t y, uint8_t *pixels) {
    if (detail_scale != 2u) {
        read_source_column(x, y, CACHE_ROWS, pixels, strip_attrs);
        return;
    }

    const uint8_t first = y >> 1u;
    const uint8_t count = ((y & 1u) + CACHE_ROWS + 1u) >> 1u;
    read_source_column(x >> 1u, first, count, source_tiles, source_attrs);
    for (uint8_t i = 0u; i < CACHE_ROWS; ++i, ++y) {
        const uint8_t slot = (y >> 1u) - first;
        double_quadrant(source_tiles + (uint16_t)slot * DISPLAY_TILE_BYTES, pixels, x, y);
        strip_attrs[i] = source_attrs[slot];
        pixels += DISPLAY_TILE_BYTES;
    }
}

static uint8_t tile_id(uint16_t slot) {
    if (slot < 256u) return (uint8_t)slot;
    uint8_t id = (uint8_t)slot + FIRST_EXTRA_TILE;
    if (id >= OVERVIEW_DAY_TILE) id += OVERVIEW_DAY_TILES;
    return id;
}

static uint8_t tile_vram_bank(uint16_t slot) {
    return slot >= 256u ? VBK_BANK_1 : VBK_BANK_0;
}

static void set_strip_cell(uint8_t i, uint16_t slot) {
    strip_ids[i] = tile_id(slot);
    if (slot >= 256u) strip_attrs[i] |= TILE_BANK_BIT;
}

/* The Window always selects 9C00. Its API leaves 9800 untouched even while
 * the gallery background is on screen during the initial transfer. */
static void write_strip_map(uint8_t x, uint8_t y, uint8_t width, uint8_t height) {
    /* At 2× the world is up to 64 tiles wide. Each live strip is narrower
     * than the hardware's 32-tile map, so map coordinates wrap cleanly. */
    x &= DISPLAY_MAP_STRIDE - 1u;
    y &= DISPLAY_MAP_STRIDE - 1u;
    VBK_REG = VBK_ATTRIBUTES;
    set_win_tiles(x, y, width, height, strip_attrs);
    VBK_REG = VBK_TILES;
    set_win_tiles(x, y, width, height, strip_ids);
}

static void upload_run(uint16_t slot, uint8_t count, const uint8_t *pixels, uint8_t in_vblank) {
    while (count) {
        const uint8_t id = tile_id(slot);
        uint8_t available = 128u - (id & 127u);
        const uint8_t bank = tile_vram_bank(slot);
        if (bank == VBK_BANK_1 && id < OVERVIEW_DAY_TILE) available = OVERVIEW_DAY_TILE - id;
        const uint8_t length = count < available ? count : available;
        const uint16_t bytes = (uint16_t)length * DISPLAY_TILE_BYTES;

        VBK_REG = bank;
        if (in_vblank) {
            const uint16_t address = (id < 128u ? 0x9000u : 0x8800u) + (uint16_t)(id & 127u) * DISPLAY_TILE_BYTES;
            display_copy_vram(pixels, address, bytes);
        } else {
            set_bkg_data(id, length, pixels);
        }
        count -= length;
        slot += length;
        pixels += bytes;
    }
    VBK_REG = VBK_TILES;
}

static uint8_t cache_start(uint16_t camera, uint8_t length, uint8_t world_side) {
    uint8_t left = camera >> 3u;
    if (left) --left;
    const uint8_t last = world_side - length;
    return left < last ? left : last;
}

static uint8_t cache_coordinate(uint8_t world, uint8_t length) {
    while (world >= length) world -= length;
    return world;
}

static uint8_t world_side(void) {
    return detail_scale == 2u ? detail_asset.tiles_per_side * 2u : detail_asset.tiles_per_side;
}

static uint16_t pan_limit(uint8_t side, uint8_t viewport) {
    return side > viewport ? (uint16_t)(side - viewport) * 8u : 0u;
}

/* Walk the slots in VRAM order and upload up to 96 per VBlank. The source
 * rectangle can wrap within the cache, but the VRAM upload stays linear. */
static void load_initial_tiles(void) {
    const uint8_t side = world_side();
    const uint8_t fit = side == FIT_TILES;
    const uint8_t cache_width = fit ? FIT_TILES : CACHE_COLUMNS;
    const uint8_t cache_height = fit ? FIT_TILES : CACHE_ROWS;
    const uint8_t first_x = fit ? 0u : cache_start(detail_x, CACHE_COLUMNS, side);
    const uint8_t first_y = fit ? 0u : cache_start(detail_y, CACHE_ROWS, side);
    const uint8_t first_slot_x = cache_coordinate(first_x, cache_width);
    const uint8_t first_slot_y = cache_coordinate(first_y, cache_height);
    uint8_t *const pixels = display_upload_buffer();
    uint8_t slot_x = 0u;
    uint8_t slot_y = 0u;
    uint16_t slot = 0u;

    while (slot_y < cache_height) {
        uint8_t count = 0u;
        while (slot_y < cache_height && count < DISPLAY_UPLOAD_BYTES / DISPLAY_TILE_BYTES) {
            uint8_t x = first_x - first_slot_x + slot_x;
            uint8_t y = first_y - first_slot_y + slot_y;
            uint8_t width = cache_width - slot_x;
            uint8_t remaining = DISPLAY_UPLOAD_BYTES / DISPLAY_TILE_BYTES - count;

            if (slot_x < first_slot_x) {
                x += cache_width;
                width = first_slot_x - slot_x;
            }
            if (slot_y < first_slot_y) y += cache_height;
            if (width > remaining) width = remaining;
            read_detail_row(x, y, width, pixels + (uint16_t)count * DISPLAY_TILE_BYTES);
            for (uint8_t i = 0; i < width; ++i) set_strip_cell(i, slot + count + i);
            write_strip_map(x + fit, y, width, 1u);
            count += width;
            slot_x += width;
            if (slot_x == cache_width) {
                slot_x = 0u;
                ++slot_y;
            }
        }
        display_wait_vblank();
        upload_run(slot, count, pixels, 1u);
        slot += count;
    }
}

static void load_incoming_row(uint8_t x, uint8_t y) {
    uint8_t *const pixels = display_upload_buffer();
    const uint16_t first_slot = (uint16_t)cache_coordinate(y, CACHE_ROWS) * CACHE_COLUMNS;
    const uint8_t start = cache_coordinate(x, CACHE_COLUMNS);
    const uint8_t first_length = CACHE_COLUMNS - start;

    read_detail_row(x, y, CACHE_COLUMNS, pixels);
    upload_run(first_slot + start, first_length, pixels, 0u);
    if (start) upload_run(first_slot, start, pixels + (uint16_t)first_length * DISPLAY_TILE_BYTES, 0u);
    for (uint8_t i = 0; i < CACHE_COLUMNS; ++i) {
        set_strip_cell(i, first_slot + cache_coordinate(x + i, CACHE_COLUMNS));
    }
    write_strip_map(x, y, CACHE_COLUMNS, 1u);
}

static void load_incoming_column(uint8_t x, uint8_t y) {
    uint8_t *pixels = display_upload_buffer();
    const uint8_t slot_x = cache_coordinate(x, CACHE_COLUMNS);

    read_detail_column(x, y, pixels);
    for (uint8_t i = 0; i < CACHE_ROWS; ++i) {
        const uint16_t slot = (uint16_t)cache_coordinate(y + i, CACHE_ROWS) * CACHE_COLUMNS + slot_x;
        VBK_REG = tile_vram_bank(slot);
        set_bkg_data(tile_id(slot), 1u, pixels);
        set_strip_cell(i, slot);
        pixels += DISPLAY_TILE_BYTES;
    }
    write_strip_map(x, y, 1u, CACHE_ROWS);
}

static void set_native_brightness(uint8_t brightness) {
    palette_color_t colors[ART_PALETTE_COUNT * 4u];
    const palette_color_t backdrop = GALLERY_BACKDROP;

    if (brightness == CANVAS_ART_FULL) {
        display_wait_vblank();
        set_bkg_palette(0u, ART_PALETTE_COUNT, detail_asset.palettes);
        return;
    }
    for (uint8_t i = 0; i < ART_PALETTE_COUNT * 4u; ++i) {
        const palette_color_t color = detail_asset.palettes[i];
        colors[i] = brightness == CANVAS_ART_HIDDEN ? backdrop :
            (color & backdrop) + (((color ^ backdrop) & 0x7bdeu) >> 1u);
    }
    display_wait_vblank();
    set_bkg_palette(0u, ART_PALETTE_COUNT, colors);
}

#endif

static uint8_t uses_overview_fit(void) {
#ifdef CANVAS_HAS_DETAIL
    return detail_scale == 0u && detail_asset.tiles_per_side != FIT_TILES;
#else
    return 1u;
#endif
}

static void set_detail_brightness(uint8_t brightness) {
#ifdef CANVAS_HAS_DETAIL
    if (!uses_overview_fit()) {
        set_native_brightness(brightness);
        return;
    }
#endif
    canvas_set_art_brightness(detail_index, brightness);
}

static void fade_detail_out(void) {
    set_detail_brightness(CANVAS_ART_DIM);
    wait_vbl_done();
    set_detail_brightness(CANVAS_ART_HIDDEN);
}

static void fill_margin(uint8_t x, uint8_t y, uint8_t width, uint8_t height) {
    VBK_REG = VBK_ATTRIBUTES;
    fill_win_rect(x, y, width, height, MARGIN_ATTRIBUTES);
    VBK_REG = VBK_TILES;
    fill_win_rect(x, y, width, height, 0u);
}

static void show_detail_map(void) {
    display_wait_vblank();
    move_bkg((uint8_t)detail_x, (uint8_t)detail_y);
    LCDC_REG |= LCDCF_BG9C00;
}

static void present_detail(void) {
    if (uses_overview_fit()) {
        /* From the gallery, clear the old Window before showing it as BG.
         * The regular overview loader then fills this map's art region. */
        if (!(LCDC_REG & LCDCF_BG9C00)) {
            fill_margin(0u, 0u, DISPLAY_MAP_STRIDE, DISPLAY_ROWS);
            show_detail_map();
        }
        canvas_init_art_map();
        canvas_load_art(detail_index);
        fill_margin(30u, 0u, 2u, DISPLAY_ROWS);
        fill_margin(16u, 0u, 2u, DISPLAY_ROWS);
        fill_margin(0u, 0u, 16u, 1u);
        fill_margin(0u, DISPLAY_ROWS - 1u, 16u, 1u);
    }
#ifdef CANVAS_HAS_DETAIL
    else {
        if (world_side() == FIT_TILES) {
            fill_margin(0u, 0u, 1u, DISPLAY_ROWS);
            fill_margin(DISPLAY_COLUMNS - 1u, 0u, 1u, DISPLAY_ROWS);
        }
        load_initial_tiles();
    }
#endif

    show_detail_map();
    set_detail_brightness(CANVAS_ART_DIM);
    wait_vbl_done();
    set_detail_brightness(CANVAS_ART_FULL);
}

static void prepare_fit_view(void) {
    detail_scale = 0u;
#if defined(CANVAS_HAS_DETAIL) && defined(CANVAS_HAS_FIT)
    if (detail_asset.tiles_per_side != FIT_TILES) {
        select_detail_asset(canvas_fit_pages, detail_index);
        if (detail_asset.tiles_per_side != FIT_TILES) select_detail_asset(canvas_detail_pages, detail_index);
    }
#endif
    detail_x = uses_overview_fit() ? FIT_SCROLL_X : 0u;
    detail_y = 0u;
}

uint8_t detail_show_fit(CanvasIndex index) BANKED {
    if (index >= CANVAS_COUNT) return 0u;

    if (detail_index != CANVAS_COUNT) {
        fade_detail_out();
    } else {
        canvas_set_art_brightness(index, CANVAS_ART_HIDDEN);
    }
    HIDE_SPRITES;
    HIDE_WIN;

    detail_index = index;
#ifdef CANVAS_HAS_DETAIL
    select_detail_asset(canvas_detail_pages, detail_index);
    fit_return_x = pan_limit(detail_asset.tiles_per_side, DISPLAY_COLUMNS) / 2u;
    fit_return_y = pan_limit(detail_asset.tiles_per_side, DISPLAY_ROWS) / 2u;
#endif
    prepare_fit_view();
    present_detail();
    return 1u;
}

#ifdef CANVAS_HAS_DETAIL

uint8_t detail_open(CanvasIndex index, uint8_t artwork_hidden) BANKED {
    if (index >= CANVAS_COUNT) return 0u;
    const uint8_t had_detail = detail_index != CANVAS_COUNT;

    if (had_detail && !artwork_hidden) fade_detail_out();
    select_detail_asset(canvas_detail_pages, index);
    if (detail_asset.tiles_per_side != FIT_TILES && detail_asset.tiles_per_side != FULL_TILES) return 0u;

    if (!had_detail || artwork_hidden) {
        if (!artwork_hidden) {
            canvas_set_art_brightness(index, CANVAS_ART_DIM);
            wait_vbl_done();
        }
        canvas_set_art_brightness(index, CANVAS_ART_HIDDEN);
    }
    HIDE_SPRITES;
    HIDE_WIN;

    detail_index = index;
    detail_scale = 1u;
    detail_x = pan_limit(world_side(), DISPLAY_COLUMNS) / 2u;
    detail_y = pan_limit(world_side(), DISPLAY_ROWS) / 2u;
    present_detail();
    return 1u;
}

static uint16_t centered_scroll(uint16_t center, uint8_t viewport, uint8_t side) {
    const uint16_t half_view = (uint16_t)viewport * 4u;
    const uint16_t limit = pan_limit(side, viewport);
    const uint16_t scroll = center > half_view ? center - half_view : 0u;

    /* Even pixel positions leave a full offscreen edge during 2px pans. */
    return scroll < limit ? scroll & (uint16_t)~1u : limit;
}

void detail_zoom(int8_t direction) BANKED {
    if (!direction || detail_index == CANVAS_COUNT) return;
    if (direction > 0 && detail_scale == 2u) return;
    if (direction < 0 && (detail_scale == 0u || (detail_scale == 1u && detail_asset.tiles_per_side == FIT_TILES))) return;

    fade_detail_out();
    if (detail_scale == 0u) {
#ifdef CANVAS_HAS_FIT
        select_detail_asset(canvas_detail_pages, detail_index);
#endif
        detail_scale = 1u;
        detail_x = fit_return_x;
        detail_y = fit_return_y;
    } else if (detail_scale == 1u && direction < 0) {
        fit_return_x = detail_x;
        fit_return_y = detail_y;
        prepare_fit_view();
    } else {
        uint16_t center_x = detail_x + (uint16_t)DISPLAY_COLUMNS * 4u;
        uint16_t center_y = detail_y + (uint16_t)DISPLAY_ROWS * 4u;
        if (detail_scale == 1u) {
            if (detail_asset.tiles_per_side == FIT_TILES) center_x = (uint16_t)FIT_TILES * 4u;
            detail_scale = 2u;
            center_x *= 2u;
            center_y *= 2u;
        } else {
            detail_scale = 1u;
            center_x /= 2u;
            center_y /= 2u;
        }
        const uint8_t side = world_side();
        detail_x = centered_scroll(center_x, DISPLAY_COLUMNS, side);
        detail_y = centered_scroll(center_y, DISPLAY_ROWS, side);
    }
    present_detail();
}

void detail_pan(uint8_t buttons) BANKED {
    const uint8_t side = world_side();
    if (detail_index == CANVAS_COUNT || !detail_scale || side <= FIT_TILES) return;
    if (!(buttons & (J_LEFT | J_RIGHT | J_UP | J_DOWN))) return;

    const uint16_t previous_x = detail_x;
    const uint16_t previous_y = detail_y;
    uint16_t x = previous_x;
    uint16_t y = previous_y;
    const uint8_t horizontal = buttons & (J_LEFT | J_RIGHT);
    const uint8_t vertical = buttons & (J_UP | J_DOWN);

    if (horizontal == J_LEFT && x) x -= PAN_STEP;
    if (horizontal == J_RIGHT && x < pan_limit(side, DISPLAY_COLUMNS)) x += PAN_STEP;
    if (vertical == J_UP && y) y -= PAN_STEP;
    if (vertical == J_DOWN && y < pan_limit(side, DISPLAY_ROWS)) y += PAN_STEP;
    if (x == previous_x && y == previous_y) return;

    /* A two-register scroll change fits later in VBlank than a DMA batch. */
    const uint8_t line = LY_REG;
    if (line < 144u || line >= 152u) wait_vbl_done();
    move_bkg((uint8_t)x, (uint8_t)y);
    detail_x = x;
    detail_y = y;

    /* Both viewports are still covered by the old cache at a two-pixel
     * step. Reuse its off-screen edge now to prepare the following step. */
    const uint8_t old_x = cache_start(previous_x, CACHE_COLUMNS, side);
    const uint8_t old_y = cache_start(previous_y, CACHE_ROWS, side);
    const uint8_t new_x = cache_start(x, CACHE_COLUMNS, side);
    const uint8_t new_y = cache_start(y, CACHE_ROWS, side);
    if (new_x != old_x) load_incoming_column(new_x > old_x ? new_x + CACHE_COLUMNS - 1u : new_x, old_y);
    if (new_y != old_y) load_incoming_row(new_x, new_y > old_y ? new_y + CACHE_ROWS - 1u : new_y);
}

#else

uint8_t detail_open(CanvasIndex index, uint8_t artwork_hidden) BANKED {
    (void)index;
    (void)artwork_hidden;
    return 0u;
}

void detail_pan(uint8_t buttons) BANKED {
    (void)buttons;
}

void detail_zoom(int8_t direction) BANKED {
    (void)direction;
}

#endif

void detail_close(void) BANKED {
    if (detail_index == CANVAS_COUNT) return;

    fade_detail_out();
    display_wait_vblank();
    LCDC_REG &= (uint8_t)~LCDCF_BG9C00;
    move_bkg(OVERVIEW_SCROLL_X, 0u);
    detail_index = CANVAS_COUNT;
}
