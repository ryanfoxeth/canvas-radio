#pragma bank 255

#include "attract_video.h"

#ifdef CANVAS_HAS_ATTRACT_VIDEO

#include <gb/cgb.h>
#include <gbdk/zx0decompress.h>
#include <stdlib.h>
#include <string.h>

#include "display.h"
#define CANVAS_RADIO_FONT_IDS_ONLY
#include "font.h"

#define VIDEO_SIDE 12u
#define VIDEO_TILE_COUNT (VIDEO_SIDE * VIDEO_SIDE)
#define VIDEO_LEFT ((DISPLAY_COLUMNS - VIDEO_SIDE) / 2u)
#define VIDEO_TOP ((DISPLAY_ROWS - VIDEO_SIDE) / 2u)
#define VIDEO_FIRST_PATTERN 0x8010u
#define VIDEO_BORDER_PALETTE 7u
#define VIDEO_PALETTE_COUNT 7u
#define VIDEO_KEY_TAIL (VIDEO_TILE_COUNT * DISPLAY_TILE_BYTES - DISPLAY_UPLOAD_BYTES)
#define VIDEO_MAP_BYTES (DISPLAY_MAP_STRIDE * DISPLAY_MAP_STRIDE)
#define REPLAY_SWATCH_ROWS 12u
#define REPLAY_STRIP_TILES (2u * DISPLAY_COLUMNS)
#define REPLAY_STRIP_BYTES (REPLAY_STRIP_TILES * DISPLAY_TILE_BYTES)
#define REPLAY_REGULAR_CHARS 18u
#define REPLAY_COMPACT_CHARS 24u
#define REPLAY_FLIP_X 0x20u
#define REPLAY_FLIP_Y 0x40u
#define REPLAY_FONT_BYTES (UI_TILE_COUNT * DISPLAY_TILE_BYTES)

enum {
    REPLAY_BLANK = VIDEO_TILE_COUNT + 1u,
    REPLAY_FRAME_H,
    REPLAY_FRAME_V,
    REPLAY_FRAME_CORNER,
    REPLAY_CHIP_1,
    REPLAY_CHIP_2,
    REPLAY_CHIP_3,
    REPLAY_TITLE_FIRST,
    REPLAY_ARTISTS_FIRST = REPLAY_TITLE_FIRST + REPLAY_STRIP_TILES
};

#define REPLAY_ROW(low, high) (low), (high)
#define REPLAY_TINT(bits) REPLAY_ROW(0u, bits)
#define REPLAY_VIOLET(bits) REPLAY_ROW(bits, bits)
#define REPLAY_MASK(color) 0u, 0u, color(0x3cu), color(0x7eu), color(0x7eu), \
                           color(0x7eu), color(0x7eu), color(0x3cu), 0u, 0u
#define REPLAY_WHITE(bits) REPLAY_ROW(bits, 0u)

/* The frame and palette sprites live above the animation tile IDs. */
static const uint8_t replay_tiles[] = {
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    /* Frame tiles face down or right. The opposite sides use map flips. */
    0, 0, 0, 0, 0, 0, 0, 0, REPLAY_TINT(0xffu), REPLAY_VIOLET(0xffu),
    REPLAY_VIOLET(0xffu), REPLAY_TINT(0xffu),
    REPLAY_ROW(0x06u, 0x0fu), REPLAY_ROW(0x06u, 0x0fu), REPLAY_ROW(0x06u, 0x0fu),
    REPLAY_ROW(0x06u, 0x0fu), REPLAY_ROW(0x06u, 0x0fu), REPLAY_ROW(0x06u, 0x0fu),
    REPLAY_ROW(0x06u, 0x0fu), REPLAY_ROW(0x06u, 0x0fu),
    0, 0, 0, 0, 0, 0, 0, 0, REPLAY_TINT(0x07u), REPLAY_ROW(0x03u, 0x07u),
    REPLAY_ROW(0x07u, 0x0fu), REPLAY_ROW(0x06u, 0x0fu),
    REPLAY_MASK(REPLAY_WHITE), REPLAY_MASK(REPLAY_TINT), REPLAY_MASK(REPLAY_VIOLET),
};

#undef REPLAY_WHITE
#undef REPLAY_MASK
#undef REPLAY_VIOLET
#undef REPLAY_TINT
#undef REPLAY_ROW

static const uint8_t replay_ampersand[] = {0x30u, 0x48u, 0x50u, 0x20u, 0x54u, 0x48u, 0x34u};
static const palette_color_t replay_palette[] = {
    RGB(2, 2, 7), RGB(30, 30, 31), RGB(6, 5, 12), RGB(19, 7, 31)
};

typedef struct {
    palette_color_t colors[VIDEO_PALETTE_COUNT * 4u];
    uint8_t attributes[VIDEO_TILE_COUNT];
} VideoPaletteMap;

static const AttractVideoClip *video;
static AttractVideoFrame staged_frame;
static const uint8_t *patch_data;
static uint8_t stage_index;
static uint8_t stage_part;
static uint8_t stage_remaining;
static uint8_t frame_ready;
static uint8_t visible_bank;
static uint8_t ticks_left;
uint8_t attract_video_frame;

static void read_palette_map(const AttractVideoBlock *block, VideoPaletteMap *output) NONBANKED {
    const uint8_t previous_bank = CURRENT_BANK;
    SWITCH_ROM(block->bank);
    memcpy(output, block->data, sizeof(*output));
    SWITCH_ROM(previous_bank);
}

static void read_frame(uint8_t index) NONBANKED {
    const uint8_t previous_bank = CURRENT_BANK;
    SWITCH_ROM(video->frame_bank);
    staged_frame = video->frames[index];
    SWITCH_ROM(previous_bank);
}

static void decode_block(const AttractVideoBlock *block, uint8_t *output) NONBANKED {
    const uint8_t previous_bank = CURRENT_BANK;
    SWITCH_ROM(block->bank);
    zx0_decompress((void *)block->data, output);
    SWITCH_ROM(previous_bank);
}

static void read_replay_font(const uint8_t *font_tiles, uint8_t font_bank, uint8_t *output) NONBANKED {
    const uint8_t previous_bank = CURRENT_BANK;
    SWITCH_ROM(font_bank);
    memcpy(output, font_tiles, REPLAY_FONT_BYTES);
    SWITCH_ROM(previous_bank);
}

static void blackout(void) {
    palette_color_t black[32] = {0};

    display_wait_vblank();
    set_bkg_palette(0u, 8u, black);
    HIDE_WIN;
    HIDE_SPRITES;
}

static uint8_t replay_glyph(char letter) {
    if (letter >= 'a' && letter <= 'z') letter -= 'a' - 'A';
    if (letter >= 'A' && letter <= 'Z') return TILE_A + letter - 'A';
    if (letter >= '0' && letter <= '9') return TILE_0 + letter - '0';
    switch (letter) {
    case '#': return TILE_HASH;
    case '/': return TILE_SLASH;
    case '-': return TILE_DASH;
    case '.': return TILE_PERIOD;
    case ',': return TILE_COMMA;
    case '\'': return TILE_APOSTROPHE;
    case ':': return TILE_COLON;
    default: return TILE_BLANK;
    }
}

static void replay_label_line(uint8_t *pixels, const uint8_t *font, const char *text,
                              uint8_t length, uint8_t y, uint8_t height, uint8_t plane) {
    if (!length) return;
    static const uint8_t short_rows[] = {0u, 1u, 3u, 5u, 6u};
    const uint8_t pitch = length > REPLAY_REGULAR_CHARS ? 6u : 8u;
    const uint8_t width = (length - 1u) * pitch + 5u;
    uint8_t x = (DISPLAY_COLUMNS * 8u - width) / 2u - 1u;

    for (uint8_t i = 0u; i < length; ++i, x += pitch) {
        const char letter = text[i];
        const uint8_t *glyph = font + replay_glyph(letter) * DISPLAY_TILE_BYTES;
        const uint8_t shift = x & 7u;
        for (uint8_t line = 0u; line < height; ++line) {
            const uint8_t position = y + line;
            const uint8_t source = height == 7u ? line : short_rows[line];
            const uint8_t ink = letter == '&' ? replay_ampersand[source] : glyph[source * 2u];
            uint8_t *row = pixels + ((uint16_t)(position >> 3u) * DISPLAY_COLUMNS + (x >> 3u)) *
                                   DISPLAY_TILE_BYTES + (position & 7u) * 2u + plane;
            /* The violet header starts at color 3 and clears its high bit
             * for white. The navy footer starts at 0 and sets its low bit. */
            *row ^= ink >> shift;
            if (shift) row[DISPLAY_TILE_BYTES] ^= ink << (8u - shift);
        }
    }
}

static void replay_title_text(uint8_t *pixels, const uint8_t *font, const char *title) {
    const uint16_t length = strlen(title);
    if (length <= REPLAY_COMPACT_CHARS) {
        replay_label_line(pixels, font, title, (uint8_t)length, 4u, 7u, 1u);
        return;
    }

    /* Use two centered five-pixel lines for long titles, with the break
     * as close to the middle as possible while leaving room on both lines. */
    const uint16_t shown = length <= 2u * REPLAY_COMPACT_CHARS ? length : 2u * REPLAY_COMPACT_CHARS;
    const uint8_t middle = (uint8_t)(shown / 2u);
    uint8_t split = middle;
    uint8_t best_distance = REPLAY_COMPACT_CHARS;
    for (uint8_t i = (uint8_t)(shown - REPLAY_COMPACT_CHARS); i <= REPLAY_COMPACT_CHARS; ++i) {
        if (title[i] != ' ') continue;
        const uint8_t distance = i < middle ? middle - i : i - middle;
        if (distance < best_distance) {
            split = i;
            best_distance = distance;
        }
    }
    replay_label_line(pixels, font, title, split, 2u, 5u, 1u);
    title += split;
    if (*title == ' ') ++title;
    const uint16_t remainder = strlen(title);
    if (remainder > REPLAY_COMPACT_CHARS) {
        char shortened[REPLAY_COMPACT_CHARS + 1u];
        memcpy(shortened, title, REPLAY_COMPACT_CHARS - 3u);
        memcpy(shortened + REPLAY_COMPACT_CHARS - 3u, "...", 4u);
        replay_label_line(pixels, font, shortened, REPLAY_COMPACT_CHARS, 9u, 5u, 1u);
    } else {
        replay_label_line(pixels, font, title, (uint8_t)remainder, 9u, 5u, 1u);
    }
}

static void upload_replay_tiles(const uint8_t *font_tiles, uint8_t font_bank, const CanvasInfo *info) {
    uint8_t *const buffer = display_upload_buffer();
    uint8_t *const glyphs = buffer + REPLAY_STRIP_BYTES;
    char artists[14] = "ARTISTS --";
    if (info && info->artists != CANVAS_ARTISTS_UNKNOWN) {
        uitoa(info->artists, artists, 10u);
        strcpy(artists + strlen(artists), info->artists == 1u ? " ARTIST" : " ARTISTS");
    }

    memcpy(buffer, replay_tiles, sizeof(replay_tiles));
    display_wait_vblank();
    VBK_REG = VBK_TILES;
    display_copy_vram(buffer, 0x8000u + REPLAY_BLANK * DISPLAY_TILE_BYTES, sizeof(replay_tiles));

    read_replay_font(font_tiles, font_bank, glyphs);
    memset(buffer, 0xffu, REPLAY_STRIP_BYTES);
    replay_title_text(buffer, glyphs, info ? info->title : "BASEPAINT CANVAS");
    display_wait_vblank();
    display_copy_vram(buffer, 0x8000u + REPLAY_TITLE_FIRST * DISPLAY_TILE_BYTES, REPLAY_STRIP_BYTES);

    memset(buffer, 0u, REPLAY_STRIP_BYTES);
    replay_label_line(buffer, glyphs, artists, (uint8_t)strlen(artists), 4u, 7u, 0u);
    display_wait_vblank();
    display_copy_vram(buffer, 0x8000u + REPLAY_ARTISTS_FIRST * DISPLAY_TILE_BYTES, REPLAY_STRIP_BYTES);
}

static void replay_tile(uint8_t x, uint8_t y, uint8_t tile, uint8_t flags) {
    const uint16_t index = (uint16_t)y * DISPLAY_MAP_STRIDE + x;
    window_tiles[index] = tile;
    window_attributes[index] = VIDEO_BORDER_PALETTE | flags;
}

static void draw_replay_shell(void) {
    const uint8_t left = VIDEO_LEFT - 1u;
    const uint8_t right = VIDEO_LEFT + VIDEO_SIDE;
    const uint8_t top = VIDEO_TOP - 1u;
    const uint8_t bottom = VIDEO_TOP + VIDEO_SIDE;

    for (uint8_t i = 0u; i < REPLAY_STRIP_TILES; ++i) {
        const uint8_t row = i / DISPLAY_COLUMNS;
        const uint8_t column = i % DISPLAY_COLUMNS;
        replay_tile(column, row, REPLAY_TITLE_FIRST + i, 0u);
        replay_tile(column, DISPLAY_ROWS - 2u + row, REPLAY_ARTISTS_FIRST + i, 0u);
    }

    for (uint8_t row = VIDEO_TOP; row < bottom; ++row) {
        replay_tile(left, row, REPLAY_FRAME_V, 0u);
        replay_tile(right, row, REPLAY_FRAME_V, REPLAY_FLIP_X);
    }
    for (uint8_t column = VIDEO_LEFT; column < right; ++column) {
        replay_tile(column, top, REPLAY_FRAME_H, 0u);
        replay_tile(column, bottom, REPLAY_FRAME_H, REPLAY_FLIP_Y);
    }
    replay_tile(left, top, REPLAY_FRAME_CORNER, 0u);
    replay_tile(right, top, REPLAY_FRAME_CORNER, REPLAY_FLIP_X);
    replay_tile(left, bottom, REPLAY_FRAME_CORNER, REPLAY_FLIP_Y);
    replay_tile(right, bottom, REPLAY_FRAME_CORNER, REPLAY_FLIP_X | REPLAY_FLIP_Y);

}

static void setup_maps(const VideoPaletteMap *map) {
    const uint8_t *attrs = map->attributes;
    uint8_t tile = 1u;

    display_prepare_window(REPLAY_BLANK, VIDEO_BORDER_PALETTE);
    draw_replay_shell();
    for (uint8_t row = 0u; row < VIDEO_SIDE; ++row) {
        const uint16_t start = (uint16_t)(VIDEO_TOP + row) * DISPLAY_MAP_STRIDE + VIDEO_LEFT;
        for (uint8_t column = 0u; column < VIDEO_SIDE; ++column) {
            window_tiles[start + column] = tile++;
            window_attributes[start + column] = *attrs++;
        }
    }
    display_present_gallery();

    for (uint8_t row = 0u; row < VIDEO_SIDE; ++row) {
        uint8_t *row_attrs = window_attributes + (uint16_t)(VIDEO_TOP + row) * DISPLAY_MAP_STRIDE + VIDEO_LEFT;
        for (uint8_t column = 0u; column < VIDEO_SIDE; ++column) row_attrs[column] |= 0x08u;
    }
    display_present_window();
}

static void draw_replay_swatches(const CanvasInfo *info) {
    palette_color_t colors[32] = {0};
    const uint8_t count = info ? info->palette_count : 0u;
    const uint8_t rows = count > REPLAY_SWATCH_ROWS ? REPLAY_SWATCH_ROWS : count;
    const uint8_t start_x = count > REPLAY_SWATCH_ROWS ? 138u : 144u;
    const uint8_t start_y = VIDEO_TOP * 8u + (VIDEO_SIDE * 8u - rows * 7u) / 2u;
    uint8_t index;

    for (index = 0u; index < count; ++index) {
        colors[(index / 3u) * 4u + index % 3u + 1u] = info->palette[index];
        set_sprite_tile(index, REPLAY_CHIP_1 + index % 3u);
        set_sprite_prop(index, index / 3u);
        move_sprite(index, start_x + 8u + (index / REPLAY_SWATCH_ROWS) * 10u,
                    start_y + 16u + (index % REPLAY_SWATCH_ROWS) * 7u);
    }
    while (index < CANVAS_SWATCH_LIMIT) hide_sprite(index++);
    if (count) {
        display_wait_vblank();
        set_sprite_palette(0u, (count + 2u) / 3u, colors);
    }
}

static void upload_key_block(const AttractVideoBlock *block, uint16_t destination, uint16_t bytes) {
    uint8_t *const buffer = display_upload_buffer();

    decode_block(block, buffer);
    display_wait_vblank();
    VBK_REG = VBK_TILES;
    display_copy_vram(buffer, destination, bytes);
    display_wait_vblank();
    VBK_REG = VBK_ATTRIBUTES;
    display_copy_vram(buffer, destination, bytes);
    VBK_REG = VBK_TILES;
}

static void start_patch(uint8_t index) {
    read_frame(index);
    stage_index = index;
    stage_part = 0u;
    stage_remaining = 0u;
}

static void update_tile_bytes(void) {
    const uint8_t *data = patch_data;
    const uint8_t tile = *data++;
    uint16_t mask = *data++;
    mask |= (uint16_t)*data++ << 8u;

    if (mask == UINT16_MAX) {
        set_bkg_data(tile + 1u, 1u, data);
        data += DISPLAY_TILE_BYTES;
    } else {
        uint8_t *destination = (uint8_t *)(VIDEO_FIRST_PATTERN + (uint16_t)tile * DISPLAY_TILE_BYTES);
        while (mask) {
            if (mask & 1u) set_vram_byte(destination, *data++);
            ++destination;
            mask >>= 1u;
        }
    }
    patch_data = data;
    --stage_remaining;
}

static void prepare_next_frame(void) {
    uint8_t *const buffer = display_upload_buffer();

    /* Draw into the hidden tile bank. A new group can decode early in
     * the frame, and individual tile writes stop before the next VBlank. */
    VBK_REG = visible_bank ^ 1u;
    for (;;) {
        const uint8_t line = LY_REG;
        if (line >= 116u && line < 144u) break;
        if (stage_remaining) {
            update_tile_bytes();
        } else if (stage_part == 2u || !staged_frame.parts[stage_part].data) {
            if (stage_index == attract_video_frame) {
                frame_ready = 1u;
                break;
            }
            start_patch(attract_video_frame);
        } else {
            if (line >= 48u && line < 144u) break;
            decode_block(&staged_frame.parts[stage_part++], buffer);
            stage_remaining = buffer[0];
            patch_data = buffer + 1;
        }
    }
    VBK_REG = VBK_TILES;
}

uint8_t attract_video_open(uint8_t clip, const uint8_t *font_tiles, uint8_t font_bank) BANKED {
    if (clip >= CANVAS_ATTRACT_CLIP_COUNT || !attract_video_clips[clip].opening_ticks) return 0u;

    VideoPaletteMap map;
    video = &attract_video_clips[clip];
    blackout();
    LCDC_REG |= LCDCF_BG8000 | LCDCF_WIN9C00;
    LCDC_REG &= (uint8_t)~LCDCF_BG9C00;
    SHOW_BKG;
    move_bkg(0u, 0u);
    const CanvasInfo *info = canvas_get_info(canvas_index_for_day(video->day));
    upload_replay_tiles(font_tiles, font_bank, info);
    read_palette_map(&video->palette_map, &map);
    setup_maps(&map);
    upload_key_block(&video->opening[0], VIDEO_FIRST_PATTERN, DISPLAY_UPLOAD_BYTES);
    upload_key_block(&video->opening[1], VIDEO_FIRST_PATTERN + DISPLAY_UPLOAD_BYTES, VIDEO_KEY_TAIL);
    draw_replay_swatches(info);

    visible_bank = 0u;
    frame_ready = 0u;
    attract_video_frame = 0u;
    ticks_left = video->opening_ticks;
    if (video->frame_count) start_patch(0u);

    display_wait_vblank();
    set_bkg_palette(0u, VIDEO_PALETTE_COUNT, map.colors);
    set_bkg_palette(VIDEO_BORDER_PALETTE, 1u, replay_palette);
    SHOW_SPRITES;
    return 1u;
}

uint8_t attract_video_step(void) BANKED {
    if (!video) return 1u;
    if (ticks_left) --ticks_left;

    if (!ticks_left) {
        if (attract_video_frame == video->frame_count) return 1u;
        if (frame_ready) {
            const uint8_t line = LY_REG;
            if (line < 144u || line >= 152u) wait_vbl_done();
            LCDC_REG ^= LCDCF_BG9C00;
            visible_bank ^= 1u;
            ticks_left = staged_frame.ticks;
            ++attract_video_frame;
            frame_ready = 0u;
            if (attract_video_frame == video->frame_count) return 0u;

            /* The old screen is one frame behind. Replay the shown
             * delta there before preparing the following delta. */
            start_patch(attract_video_frame - 1u);
        }
    }

    if (attract_video_frame != video->frame_count && !frame_ready) prepare_next_frame();
    return 0u;
}

void attract_video_close(void) BANKED {
    if (!video) return;

    blackout();
    uint8_t *const buffer = display_upload_buffer();
    memset(buffer, 0, VIDEO_MAP_BYTES);
    display_wait_vblank();
    VBK_REG = VBK_TILES;
    display_copy_vram(buffer, 0x9800u, VIDEO_MAP_BYTES);
    display_copy_vram(buffer, 0x8000u, DISPLAY_TILE_BYTES);
    memset(buffer, VIDEO_BORDER_PALETTE, VIDEO_MAP_BYTES);
    display_wait_vblank();
    VBK_REG = VBK_ATTRIBUTES;
    display_copy_vram(buffer, 0x9800u, VIDEO_MAP_BYTES);
    VBK_REG = VBK_TILES;
    video = NULL;
}

#else

uint8_t attract_video_open(uint8_t clip, const uint8_t *font_tiles, uint8_t font_bank) BANKED {
    (void)clip;
    (void)font_tiles;
    (void)font_bank;
    return 0u;
}

uint8_t attract_video_step(void) BANKED {
    return 1u;
}

void attract_video_close(void) BANKED {
}

#endif
