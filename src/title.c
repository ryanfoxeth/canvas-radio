#pragma bank 255

#include <gb/cgb.h>
#include <stdlib.h>
#include <string.h>

#include "canvas_art.h"
#ifdef CANVAS_HAS_ATTRACT_VIDEO
#include "attract_video.h"
#endif
#include "credits.h"
#include "display.h"
#include "font.h"
#include "title.h"
#include "title_layout.h"

#define TITLE_BG_MAP 0x9800u
#define TITLE_BG_BYTES 1024u
#define TITLE_BG_DATA 0x8000u
#define TITLE_UI_PALETTE 6u
#define TITLE_LINE_PALETTE 7u
#define TITLE_START_PALETTE TITLE_LINE_PALETTE
#define TITLE_FONT_FIRST TITLE_LAYOUT_TILES
#define TITLE_COVER_TILES ART_THUMBNAIL_TILE_COUNT
#define TITLE_COVER_BYTES (TITLE_COVER_TILES * DISPLAY_TILE_BYTES)
#define TITLE_COVER_FIRST (TITLE_FONT_FIRST + UI_TILE_COUNT)
#define TITLE_LABEL_FIRST (TITLE_COVER_FIRST + 2u * TITLE_COVER_TILES)
#define TITLE_PICTURE_ROW 7u
#define TITLE_LABEL_ROW 12u
#define TITLE_DIVIDER_ROW 13u
#define TITLE_MENU_ROW 14u
#define TITLE_MENU_WITHOUT_COVERS_ROW 10u
#define TITLE_BLINK_FRAMES 5u
#define TITLE_BLINKS 3u
#define COVER_PALETTES 3u
#define COVER_LABEL_BYTES (DISPLAY_COLUMNS * DISPLAY_TILE_BYTES)

#ifdef CANVAS_CREDIT_COUNT
#define TITLE_OPTION_COUNT 3u
#else
#define TITLE_OPTION_COUNT 2u
#endif

typedef struct {
    palette_color_t colors[ART_PALETTE_COUNT * 4u];
    uint8_t pixels[TITLE_COVER_BYTES];
    uint8_t attributes[TITLE_COVER_TILES];
} TitleCover;

uint8_t title_screen;
uint8_t title_selection;
uint8_t title_cover_offset;
uint8_t title_cover_count;

#ifdef CANVAS_HAS_ATTRACT_VIDEO
/* A 4/4 bar at 120 BPM is two seconds. One LCD frame is 70,224 dots. */
#define ATTRACT_BARS(bars) ((uint16_t)(((bars) * 2UL * 4194304UL + 35112UL) / 70224UL))

uint8_t title_attract_clip;
uint8_t title_attract_release;
static uint16_t attract_phase_start;
static uint8_t attract_next_clip;

static uint16_t title_clock(void) {
    uint16_t frame;
    CRITICAL { frame = sys_time; }
    return frame;
}
#endif

static const uint16_t *title_bar_lengths;
static uint8_t title_length_count;
static uint8_t intro_phase;
static uint8_t intro_ticks;
static uint8_t start_pulse_frames;
static CanvasIndex cover_canvases[CANVAS_SUBJECT_COUNT + 1u];
static uint8_t cover_subjects[CANVAS_SUBJECT_COUNT + 1u];
static uint8_t cover_attributes[2][TITLE_COVER_TILES];

static const palette_color_t title_palettes[] = {
    RGB(1, 1, 1), RGB(30, 30, 31), RGB(13, 29, 31), RGB(18, 19, 22),
    RGB(1, 1, 1), RGB(30, 30, 31), RGB(13, 29, 31), RGB(5, 6, 9)
};
static const palette_color_t title_start_dim[] = {
    RGB(1, 1, 1), RGB(1, 1, 1), RGB(1, 1, 1), RGB(1, 1, 1)
};
static const palette_color_t title_blue[] = {
    RGB(0, 9, 28), RGB(30, 30, 31), RGB(13, 29, 31), RGB(18, 19, 22)
};
static const palette_color_t curtain_palette[] = {0, 0, 0, 0};
static const uint8_t drop_scroll[] = {42, 36, 31, 25, 18, 10, 2, 254, 0, 0};
static const uint8_t drop_hold[] = {18, 2, 3, 2, 3, 2, 3, 2, 3, 5};

/* Three-pixel glyphs keep both complete genre names beneath the covers. */
static const uint8_t small_letters[28][5] = {
    {2, 5, 7, 5, 5}, {6, 5, 6, 5, 6}, {3, 4, 4, 4, 3},
    {6, 5, 5, 5, 6}, {7, 4, 6, 4, 7}, {7, 4, 6, 4, 4},
    {3, 4, 5, 5, 3}, {5, 5, 7, 5, 5}, {7, 2, 2, 2, 7},
    {1, 1, 1, 5, 2}, {5, 5, 6, 5, 5}, {4, 4, 4, 4, 7},
    {5, 7, 7, 5, 5}, {5, 7, 7, 7, 5}, {2, 5, 5, 5, 2},
    {6, 5, 6, 4, 4}, {2, 5, 5, 6, 3}, {6, 5, 6, 5, 5},
    {3, 4, 2, 1, 6}, {7, 2, 2, 2, 2}, {5, 5, 5, 5, 7},
    {5, 5, 5, 5, 2}, {5, 5, 7, 7, 5}, {5, 5, 2, 5, 5},
    {5, 5, 2, 2, 2}, {7, 1, 2, 4, 7}, {2, 4, 3, 5, 3},
    {0, 0, 7, 0, 0}
};

static void upload_title_tiles(uint8_t first, const uint8_t *data, uint16_t count) {
    uint8_t *buffer = display_upload_buffer();
    uint16_t destination = TITLE_BG_DATA + (uint16_t)first * DISPLAY_TILE_BYTES;

    while (count) {
        const uint16_t chunk = count > DISPLAY_UPLOAD_BYTES ? DISPLAY_UPLOAD_BYTES : count;
        memcpy(buffer, data, chunk);
        display_wait_vblank();
        VBK_REG = VBK_TILES;
        display_copy_vram(buffer, destination, chunk);
        data += chunk;
        destination += chunk;
        count -= chunk;
    }
}

static void clear_title_bg(void) {
    uint8_t *buffer = display_upload_buffer();

    memset(buffer, TITLE_UI_PALETTE, TITLE_BG_BYTES);
    display_wait_vblank();
    VBK_REG = VBK_ATTRIBUTES;
    display_copy_vram(buffer, TITLE_BG_MAP, TITLE_BG_BYTES);
    memset(buffer, 0, TITLE_BG_BYTES);
    display_wait_vblank();
    VBK_REG = VBK_TILES;
    display_copy_vram(buffer, TITLE_BG_MAP, TITLE_BG_BYTES);
}

#if CANVAS_SUBJECT_COUNT > 0u
static void list_covers(void) {
    CanvasIndex first[CANVAS_SUBJECT_COUNT];
    static const char *const priority[] = {"Games", "Space & Sci-Fi"};
    static const uint16_t preferred_days[] = {171u, 688u};
    uint8_t preferred[2] = {CANVAS_SUBJECT_UNKNOWN, CANVAS_SUBJECT_UNKNOWN};

    for (uint8_t subject = 0; subject < CANVAS_SUBJECT_COUNT; ++subject) {
        first[subject] = CANVAS_COUNT;
    }
    for (CanvasIndex index = 0; index < CANVAS_COUNT; ++index) {
        const uint8_t subject = canvas_subject(index);
        if (subject < CANVAS_SUBJECT_COUNT && first[subject] == CANVAS_COUNT) {
            first[subject] = index;
        }
    }
    for (uint8_t i = 0; i < 2u; ++i) {
        for (uint8_t subject = 0; subject < CANVAS_SUBJECT_COUNT; ++subject) {
            if (first[subject] != CANVAS_COUNT && !strcmp(canvas_subject_name(subject), priority[i])) {
                const CanvasIndex replacement = canvas_index_for_day(preferred_days[i]);
                preferred[i] = subject;
                cover_subjects[title_cover_count] = subject;
                cover_canvases[title_cover_count++] = replacement != CANVAS_COUNT &&
                    canvas_subject(replacement) == subject ? replacement : first[subject];
                break;
            }
        }
    }
    for (uint8_t subject = 0; subject < CANVAS_SUBJECT_COUNT; ++subject) {
        if (first[subject] != CANVAS_COUNT && subject != preferred[0] && subject != preferred[1]) {
            cover_subjects[title_cover_count] = subject;
            cover_canvases[title_cover_count++] = first[subject];
        }
    }
}
#endif

/* Copy all banked pointers before changing ROM banks again. */
static void read_cover(CanvasIndex index, TitleCover *cover) NONBANKED {
    const CanvasCatalogPage *page = &canvas_catalog[index / CANVAS_CATALOG_PAGE_SIZE];
    const uint8_t original = CURRENT_BANK;
    const CanvasEntry *entry;
    const CanvasArt *art;
    uint8_t art_bank;

    SWITCH_ROM(page->bank);
    entry = &page->entries[index % CANVAS_CATALOG_PAGE_SIZE];
    art = entry->art;
    art_bank = entry->bank;
    memcpy(cover->attributes, entry->thumbnail_attributes, TITLE_COVER_TILES);
    SWITCH_ROM(art_bank);
    memcpy(cover->colors, art->palettes, sizeof(cover->colors));
    memcpy(cover->pixels, art->thumbnail, TITLE_COVER_BYTES);
    SWITCH_ROM(original);
}

static uint8_t color_distance(palette_color_t from, palette_color_t to) {
    uint8_t distance = 0;
    for (uint8_t component = 0; component < 3u; ++component) {
        const uint8_t left = from & 31u;
        const uint8_t right = to & 31u;
        const uint8_t gap = left > right ? left - right : right - left;
        distance += component == 1u ? gap * 2u : gap;
        from >>= 5;
        to >>= 5;
    }
    return distance;
}

static void cover_colors(const TitleCover *cover, palette_color_t *chosen, uint8_t *palette_map,
                         uint8_t *color_map) {
    uint8_t usage[ART_PALETTE_COUNT] = {0};
    uint8_t used = 0;

    for (uint8_t tile = 0; tile < TITLE_COVER_TILES; ++tile) {
        ++usage[cover->attributes[tile] & 7u];
    }
    for (uint8_t slot = 0; slot < COVER_PALETTES; ++slot) {
        uint8_t best = ART_PALETTE_COUNT;
        for (uint8_t source = 0; source < ART_PALETTE_COUNT; ++source) {
            if (!(used & (1u << source)) &&
                (best == ART_PALETTE_COUNT || usage[source] > usage[best])) {
                best = source;
            }
        }
        used |= 1u << best;
        memcpy(chosen + slot * 4u, cover->colors + best * 4u, 4u * sizeof(*chosen));
    }
    for (uint8_t source = 0; source < ART_PALETTE_COUNT; ++source) {
        uint16_t best_error = UINT16_MAX;
        for (uint8_t slot = 0; slot < COVER_PALETTES; ++slot) {
            uint8_t map[4];
            uint16_t error = 0;
            for (uint8_t color = 0; color < 4u; ++color) {
                uint8_t smallest = UINT8_MAX;
                for (uint8_t dest = 0; dest < 4u; ++dest) {
                    const uint8_t gap = color_distance(cover->colors[source * 4u + color],
                                                       chosen[slot * 4u + dest]);
                    if (gap < smallest) {
                        smallest = gap;
                        map[color] = dest;
                    }
                }
                error += smallest;
            }
            if (error < best_error) {
                best_error = error;
                palette_map[source] = slot;
                memcpy(color_map + source * 4u, map, 4u);
            }
        }
    }
}

static void prepare_cover(uint8_t position, uint8_t slot) {
    uint8_t *buffer = display_upload_buffer();
    TitleCover *cover = (TitleCover *)buffer;
    uint8_t *tiles = buffer + ((sizeof(*cover) + DISPLAY_TILE_BYTES - 1u) & 0xfff0u);
    palette_color_t chosen[COVER_PALETTES * 4u];
    uint8_t palette_map[ART_PALETTE_COUNT];
    uint8_t color_map[ART_PALETTE_COUNT * 4u];
    const uint8_t first = TITLE_COVER_FIRST + TITLE_COVER_TILES * slot;
    const uint8_t palette_base = COVER_PALETTES * slot;

    read_cover(cover_canvases[position], cover);
    cover_colors(cover, chosen, palette_map, color_map);
    for (uint8_t tile = 0; tile < TITLE_COVER_TILES; ++tile) {
        const uint8_t source = cover->attributes[tile] & 7u;
        const uint8_t *remap = color_map + source * 4u;
        const uint16_t base = (uint16_t)tile * DISPLAY_TILE_BYTES;
        cover_attributes[slot][tile] = palette_base + palette_map[source];
        for (uint8_t row = 0; row < DISPLAY_TILE_BYTES; row += 2u) {
            const uint8_t low = cover->pixels[base + row];
            const uint8_t high = cover->pixels[base + row + 1u];
            uint8_t new_low = 0, new_high = 0;
            for (uint8_t bit = 0x80u; bit; bit >>= 1) {
                const uint8_t color = remap[((low & bit) != 0) + 2u * ((high & bit) != 0)];
                if (color & 1u) new_low |= bit;
                if (color & 2u) new_high |= bit;
            }
            tiles[base + row] = new_low;
            tiles[base + row + 1u] = new_high;
        }
    }
    display_wait_vblank();
    VBK_REG = VBK_TILES;
    display_copy_vram(tiles, TITLE_BG_DATA + (uint16_t)first * DISPLAY_TILE_BYTES, TITLE_COVER_BYTES);
    set_bkg_palette(palette_base, COVER_PALETTES, chosen);
}

static void paint_label(uint8_t *tiles, const char *name, uint8_t center, uint8_t left, uint8_t right) {
    uint8_t count = (uint8_t)strlen(name);
    uint8_t x;
    if (count > (right - left) / 4u) count = (right - left) / 4u;
    x = center - count * 2u;
    if (x < left) x = left;
    if (x + count * 4u > right) x = right - count * 4u;
    for (uint8_t i = 0; i < count; ++i, x += 4u) {
        char c = name[i];
        const uint8_t *letter;
        if (c >= 'a' && c <= 'z') c -= 'a' - 'A';
        if (c >= 'A' && c <= 'Z') letter = small_letters[c - 'A'];
        else if (c == '&') letter = small_letters[26];
        else if (c == '-') letter = small_letters[27];
        else continue;
        for (uint8_t row = 0; row < 5u; ++row) {
            for (uint8_t bit = 0; bit < 3u; ++bit) {
                if (letter[row] & (4u >> bit)) {
                    const uint8_t px = x + bit;
                    tiles[(uint16_t)(px >> 3) * DISPLAY_TILE_BYTES + (row + 1u) * 2u] |= 0x80u >> (px & 7u);
                }
            }
        }
    }
}

static void prepare_covers(void) {
    uint8_t *labels;
    uint8_t first, second;

    if (!title_cover_count) return;
    first = title_cover_offset;
    second = first + 1u;
    if (second == title_cover_count) second = 0;
    prepare_cover(first, 0);
    if (title_cover_count > 1u) prepare_cover(second, 1u);
    labels = display_upload_buffer();
    memset(labels, 0, COVER_LABEL_BYTES);
    if (title_cover_count == 1u) {
        paint_label(labels, canvas_subject_name(cover_subjects[first]), 76u, 0, 160u);
    } else {
        paint_label(labels, canvas_subject_name(cover_subjects[first]), 52u, 0, 80u);
        paint_label(labels, canvas_subject_name(cover_subjects[second]), 108u, 80u, 160u);
    }
    display_wait_vblank();
    display_copy_vram(labels, TITLE_BG_DATA + TITLE_LABEL_FIRST * DISPLAY_TILE_BYTES, COVER_LABEL_BYTES);
}

static void compose_cover(uint8_t *tiles, uint8_t *attributes, uint8_t slot, uint8_t x) {
    const uint8_t first = TITLE_COVER_FIRST + TITLE_COVER_TILES * slot;
    for (uint8_t row = 0; row < CANVAS_THUMBNAIL_SIDE; ++row) {
        const uint16_t destination = (TITLE_PICTURE_ROW + row) * DISPLAY_MAP_STRIDE + x;
        const uint8_t source = row * CANVAS_THUMBNAIL_SIDE;
        for (uint8_t column = 0; column < CANVAS_THUMBNAIL_SIDE; ++column) {
            tiles[destination + column] = first + source + column;
        }
        memcpy(attributes + destination, cover_attributes[slot] + source, CANVAS_THUMBNAIL_SIDE);
    }
}

static void compose_title_logo(uint8_t *tiles, uint8_t *attributes) {
    memset(tiles, 0, DISPLAY_MAP_BYTES);
    memset(attributes, TITLE_UI_PALETTE, DISPLAY_MAP_BYTES);
    for (uint8_t row = 0; row < TITLE_LAYOUT_LOGO_ROWS; ++row) {
        memcpy(tiles + row * DISPLAY_MAP_STRIDE, title_layout_logo + row * DISPLAY_COLUMNS, DISPLAY_COLUMNS);
    }
}

static void present_title_map(const uint8_t *tiles, const uint8_t *attributes) {
    display_wait_vblank();
    VBK_REG = VBK_ATTRIBUTES;
    display_copy_vram(attributes, TITLE_BG_MAP, DISPLAY_MAP_BYTES);
    VBK_REG = VBK_TILES;
    display_copy_vram(tiles, TITLE_BG_MAP, DISPLAY_MAP_BYTES);
}

static void present_main_title(void) {
    uint8_t *tiles = display_upload_buffer();
    uint8_t *attributes = tiles + DISPLAY_MAP_BYTES;
    const uint8_t *menu = title_selection ? title_layout_options : title_layout_start;
    const uint8_t menu_row = title_cover_count ? TITLE_MENU_ROW : TITLE_MENU_WITHOUT_COVERS_ROW;

    compose_title_logo(tiles, attributes);
    for (uint8_t row = 0u; row < TITLE_LAYOUT_SUBTITLE_ROWS; ++row) {
        memcpy(tiles + (TITLE_LAYOUT_LOGO_ROWS + row) * DISPLAY_MAP_STRIDE,
               title_layout_subtitle + row * DISPLAY_COLUMNS, DISPLAY_COLUMNS);
    }
    for (uint8_t row = 0u; row < TITLE_LAYOUT_CHOICE_ROWS; ++row) {
        const uint16_t target = (menu_row + row) * DISPLAY_MAP_STRIDE;
        const uint16_t source = row * DISPLAY_COLUMNS;
        memcpy(tiles + target, menu + source, DISPLAY_COLUMNS);
        if (row < 2u) memset(attributes + target, TITLE_START_PALETTE, DISPLAY_COLUMNS);
    }
    if (title_cover_count) {
        compose_cover(tiles, attributes, 0, title_cover_count == 1u ? 7u : 4u);
        if (title_cover_count > 1u) compose_cover(tiles, attributes, 1u, 11u);
        for (uint8_t column = 0; column < DISPLAY_COLUMNS; ++column) {
            tiles[TITLE_LABEL_ROW * DISPLAY_MAP_STRIDE + column] = TITLE_LABEL_FIRST + column;
        }
        memcpy(tiles + TITLE_DIVIDER_ROW * DISPLAY_MAP_STRIDE, title_layout_divider, DISPLAY_COLUMNS);
    }
    present_title_map(tiles, attributes);
}

static void show_start_pulse(void) {
    const uint8_t bright = (start_pulse_frames / TITLE_BLINK_FRAMES) & 1u;
    const palette_color_t *colors = bright ? title_palettes + 4u : title_start_dim;
    display_wait_vblank();
    set_bkg_palette(TITLE_START_PALETTE, 1u, colors);
}

static void option_text(uint8_t *tiles, uint8_t x, uint8_t row, const char *text) {
    uint8_t *target = tiles + row * DISPLAY_MAP_STRIDE;
    while (*text && x < DISPLAY_COLUMNS) {
        const char c = *text++;
        uint8_t tile = TILE_BLANK;
        if (c >= 'A' && c <= 'Z') tile = TILE_A + c - 'A';
        else if (c >= '0' && c <= '9') tile = TILE_0 + c - '0';
        else if (c == '>') tile = TILE_RIGHT;
        else if (c == '<') tile = TILE_LEFT;
        else if (c == ':') tile = TILE_COLON;
        target[x++] = TITLE_FONT_FIRST + tile;
    }
}

static void show_options(uint8_t music, uint8_t length_index) {
    uint8_t *tiles = display_upload_buffer();
    uint8_t *attributes = tiles + DISPLAY_MAP_BYTES;
    char bars[6];
    const char *switch_text = music ? "ON" : "OFF";

    compose_title_logo(tiles, attributes);
    option_text(tiles, 6u, 6u, "OPTIONS");
    option_text(tiles, 1u, 8u, "MUSIC");
    option_text(tiles, 1u, 10u, "SLIDESHOW BARS");
    option_text(tiles, 1u, 13u, title_selection == 2u ? "A: OPEN" : "A OR < >: CHANGE");
    option_text(tiles, 1u, 16u, "B: BACK");
    option_text(tiles, 0u, 8u + title_selection * 2u, ">");
#ifdef CANVAS_CREDIT_COUNT
    option_text(tiles, 1u, 12u, "CREDITS");
#endif
    option_text(tiles, DISPLAY_COLUMNS - (uint8_t)strlen(switch_text) - 1u, 8u, switch_text);
    uitoa(title_bar_lengths[length_index], bars, 10);
    option_text(tiles, DISPLAY_COLUMNS - (uint8_t)strlen(bars) - 1u, 10u, bars);
    present_title_map(tiles, attributes);
}

static void reveal_title(void) {
    display_wait_vblank();
    set_bkg_palette(TITLE_UI_PALETTE, 2u, title_palettes);
    move_bkg(0, 0);
    present_main_title();
    title_screen = TITLE_MAIN;
#ifdef CANVAS_HAS_ATTRACT_VIDEO
    attract_phase_start = title_clock();
#endif
}

#ifdef CANVAS_HAS_ATTRACT_VIDEO
static void prepare_after_video(void) {
    attract_video_close();
    title_leave();
    LCDC_REG |= LCDCF_BG8000 | LCDCF_WIN9C00;
    LCDC_REG &= (uint8_t)~LCDCF_BG9C00;
    SHOW_BKG;
    move_bkg(0, 0);
    display_wait_vblank();
    set_bkg_palette(TITLE_UI_PALETTE, 2u, title_palettes);
}

static void dismiss_attract(uint8_t buttons) {
    title_attract_release = buttons != 0u;
    title_selection = 0u;
    if (title_screen != TITLE_ATTRACT_SCORES) prepare_after_video();
    else title_leave();
    upload_title_tiles(0u, title_layout_tile_data, sizeof(title_layout_tile_data));
    upload_title_tiles(TITLE_FONT_FIRST, ui_tiles, sizeof(ui_tiles));
    prepare_covers();
    reveal_title();
    display_wait_vblank();
    HIDE_WIN;
    attract_phase_start = title_clock();
}

static void update_attract(uint8_t buttons) {
    if (buttons) {
        dismiss_attract(buttons);
    } else if (title_screen == TITLE_ATTRACT_VIDEO) {
        if (attract_video_step()) {
            title_screen = TITLE_ATTRACT_HOLD;
            attract_phase_start = title_clock();
        }
    } else if (title_screen == TITLE_ATTRACT_HOLD) {
        if ((uint16_t)(title_clock() - attract_phase_start) >= ATTRACT_BARS(4u)) {
            prepare_after_video();
            credits_open_scores(TITLE_FONT_FIRST, ui_tiles, CURRENT_BANK, ATTRACT_BARS(8u));
            title_screen = TITLE_ATTRACT_SCORES;
            attract_phase_start = title_clock();
        }
    } else {
        const uint16_t elapsed = title_clock() - attract_phase_start;
        const uint16_t duration = ATTRACT_BARS(8u);
        if (elapsed >= duration) {
            dismiss_attract(0u);
        } else {
            credits_scroll_scores(elapsed);
        }
    }
}
#endif

void title_open(const uint16_t *bar_lengths, uint8_t length_count) BANKED {
    title_bar_lengths = bar_lengths;
    title_length_count = length_count;
    title_screen = TITLE_DROP;
    title_selection = 0;
    title_cover_offset = 0;
    title_cover_count = 0;
    intro_phase = 0;
    intro_ticks = drop_hold[0];
    start_pulse_frames = 0u;
#ifdef CANVAS_HAS_ATTRACT_VIDEO
    title_attract_release = 0u;
#endif
    HIDE_WIN;
    HIDE_SPRITES;
    LCDC_REG |= LCDCF_BG8000 | LCDCF_WIN9C00;
    LCDC_REG &= (uint8_t)~LCDCF_BG9C00;
    SHOW_BKG;
    move_bkg(0, drop_scroll[0]);
    display_wait_vblank();
    set_bkg_palette(TITLE_UI_PALETTE, 1u, title_blue);
    clear_title_bg();
    upload_title_tiles(0, title_layout_tile_data, sizeof(title_layout_tile_data));
    upload_title_tiles(TITLE_FONT_FIRST, ui_tiles, sizeof(ui_tiles));
    set_bkg_tiles(0, 0, DISPLAY_COLUMNS, TITLE_LAYOUT_LOGO_ROWS, title_layout_logo);
#if CANVAS_SUBJECT_COUNT > 0u
    list_covers();
    prepare_covers();
#endif
}

uint8_t title_update(uint8_t buttons, uint8_t pressed, uint8_t repeated,
                     uint8_t *music_enabled, uint8_t *length_index) BANKED {
    const uint8_t events = pressed | repeated;

    if (start_pulse_frames) {
        if (!--start_pulse_frames) return 1u;
        if (start_pulse_frames % TITLE_BLINK_FRAMES == 0u) show_start_pulse();
        return 0u;
    }

#ifdef CANVAS_HAS_ATTRACT_VIDEO
    if (title_screen >= TITLE_ATTRACT_VIDEO) {
        update_attract(buttons);
        return 0u;
    }
    if (title_attract_release) {
        title_attract_release = buttons != 0u;
        attract_phase_start = title_clock();
        return 0u;
    }
    if (title_screen == TITLE_MAIN) {
        const uint16_t now = title_clock();
        if (buttons) attract_phase_start = now;
        else if ((uint16_t)(now - attract_phase_start) >= ATTRACT_BARS(16u)) {
            title_attract_clip = attract_next_clip;
            if (attract_video_open(title_attract_clip, ui_tiles, CURRENT_BANK)) {
                if (++attract_next_clip == CANVAS_ATTRACT_CLIP_COUNT) attract_next_clip = 0u;
                title_screen = TITLE_ATTRACT_VIDEO;
                return 0u;
            }
            attract_phase_start = now;
        }
    }
#else
    (void)buttons;
#endif

    if (title_screen == TITLE_DROP) {
        if (pressed & (J_START | J_A)) {
            reveal_title();
        } else if (!--intro_ticks) {
            if (++intro_phase == sizeof(drop_scroll)) {
                reveal_title();
            } else {
                display_wait_vblank();
                move_bkg(0, drop_scroll[intro_phase]);
                if (intro_phase == sizeof(drop_scroll) - 1u) {
                    set_bkg_palette(TITLE_UI_PALETTE, 2u, title_palettes);
                }
                intro_ticks = drop_hold[intro_phase];
            }
        }
    } else if (title_screen == TITLE_MAIN) {
        if (pressed & (J_A | J_START)) {
            if (!title_selection) {
                start_pulse_frames = 2u * TITLE_BLINKS * TITLE_BLINK_FRAMES;
                show_start_pulse();
                return 0u;
            }
            title_selection = 0;
            show_options(*music_enabled, *length_index);
            title_screen = TITLE_OPTIONS;
        } else if (events & (J_UP | J_DOWN)) {
            title_selection ^= 1u;
            present_main_title();
        } else if (title_cover_count > 2u && (events & (J_LEFT | J_RIGHT))) {
            title_cover_offset = (title_cover_offset +
                ((events & J_LEFT) ? title_cover_count - 1u : 1u)) % title_cover_count;
            prepare_covers();
            present_main_title();
        }
    }
#ifdef CANVAS_CREDIT_COUNT
    else if (title_screen == TITLE_CREDITS) {
        if (credits_update(pressed, repeated)) {
            show_options(*music_enabled, *length_index);
            title_screen = TITLE_OPTIONS;
        }
    }
#endif
    else if (pressed & J_B) {
        title_selection = 1u;
        reveal_title();
    } else if (events & (J_UP | J_DOWN)) {
        title_selection = (title_selection + ((events & J_UP) ? TITLE_OPTION_COUNT - 1u : 1u))
                          % TITLE_OPTION_COUNT;
        show_options(*music_enabled, *length_index);
    } else if (events & (J_LEFT | J_RIGHT | J_A)) {
#ifdef CANVAS_CREDIT_COUNT
        if (title_selection == 2u) {
            if (pressed & J_A) {
                credits_open(TITLE_FONT_FIRST, TITLE_UI_PALETTE);
                title_screen = TITLE_CREDITS;
            }
            return 0u;
        }
#endif
        if (title_selection == 0) {
            *music_enabled ^= 1u;
        } else {
            *length_index = (*length_index + ((events & J_LEFT) ? title_length_count - 1u : 1u))
                            % title_length_count;
        }
        show_options(*music_enabled, *length_index);
    }
    return 0;
}

void title_leave(void) BANKED {
    uint8_t *buffer = display_upload_buffer();

    memset(buffer, 0, DISPLAY_TILE_BYTES);
    display_wait_vblank();
    set_bkg_palette(TITLE_LINE_PALETTE, 1u, curtain_palette);
    VBK_REG = VBK_ATTRIBUTES;
    display_copy_vram(buffer, 0x8000u, DISPLAY_TILE_BYTES);
    display_copy_vram(buffer, 0x9000u, DISPLAY_TILE_BYTES);
    display_prepare_window(0, 0x08u | TITLE_LINE_PALETTE);
    display_present_window();
    move_win(7u, 0);
    SHOW_WIN;
}
