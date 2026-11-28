#pragma bank 1

#include <gb/cgb.h>
#include <gb/gb.h>
#include <stdlib.h>
#include <string.h>

#define CANVAS_RADIO_FONT_IDS_ONLY
#include "canvases.h"
#include "display.h"
#include "font.h"
#include "navigation.h"

#define MENU_LEFT 1u
#define MENU_RIGHT 19u
#define MENU_WIDTH (MENU_RIGHT - MENU_LEFT)
#define MENU_ATTRIBUTES (VBK_ATTRIBUTES << 3 | 7u)
#define DAY_TOP_ROW 7u
#define SUBJECT_FIRST_ROW 4u
#define SUBJECT_VISIBLE 8u
#define SUBJECT_DIM_PALETTE 6u
#define SUBJECT_DIM_ATTRIBUTES (VBK_ATTRIBUTES << 3 | SUBJECT_DIM_PALETTE)

static palette_color_t saved_subject_palette[4];
static uint8_t subject_palette_saved;

static uint8_t glyph(char ch, uint8_t panel) {
    uint8_t tile;

    if (ch >= 'a' && ch <= 'z') ch -= 'a' - 'A';
    if (ch >= 'A' && ch <= 'Z') {
        tile = TILE_A + (ch - 'A');
    } else if (ch >= '0' && ch <= '9') {
        tile = TILE_0 + (ch - '0');
    } else if (ch == '#') {
        tile = TILE_HASH;
    } else {
        if (panel) return PANEL_BLANK;
        switch (ch) {
            case '-': return TILE_DASH;
            case '/': return TILE_SLASH;
            case '<': return TILE_LEFT;
            case '>': return TILE_RIGHT;
            case ':': return TILE_COLON;
            case '.': return TILE_PERIOD;
            case ',': return TILE_COMMA;
            case '\'': return TILE_APOSTROPHE;
            case '&': return TILE_AMPERSAND;
            default: return TILE_BLANK;
        }
    }
    return panel ? PANEL_0 + tile - TILE_0 : tile;
}

static uint8_t write_text(uint8_t x, uint8_t y, const char *text, uint8_t panel) {
    uint8_t *row = window_tiles + y * DISPLAY_MAP_STRIDE;

    while (*text && x < MENU_RIGHT) {
        row[x++] = glyph(*text++, panel);
    }
    return x;
}

static void fill_row(uint8_t x, uint8_t y, uint8_t width, uint8_t tile) {
    memset(window_tiles + y * DISPLAY_MAP_STRIDE + x, tile, width);
}

static void begin_menu(const char *title) {
    display_prepare_window(TILE_BLANK, MENU_ATTRIBUTES);
    write_text(MENU_LEFT, 1u, title, 0u);
    fill_row(MENU_LEFT, 2u, MENU_WIDTH, TILE_RULE);
}

void navigation_draw_day(uint16_t value, uint16_t previous, uint16_t next) BANKED {
    char digits[6];
    uint8_t width;
    uint8_t left;

    begin_menu("JUMP TO DAY");
    ultoa(value, digits, 10);
    width = (uint8_t)strlen(digits);
    left = (DISPLAY_COLUMNS - width) / 2u;
    for (uint8_t i = 0u; i < width; ++i) {
        const uint8_t tile = TALL_0 + (digits[i] - '0') * 2u;
        const uint16_t offset = DAY_TOP_ROW * DISPLAY_MAP_STRIDE + left + i;
        window_tiles[offset] = tile;
        window_tiles[offset + DISPLAY_MAP_STRIDE] = tile + 1u;
    }
    fill_row(left - 1u, 9u, width + 2u, TAB_RULE);
    if (previous) {
        ultoa(previous, digits, 10);
        write_text(1u, 8u, "<", 0u);
        write_text(7u - (uint8_t)strlen(digits), 8u, digits, 0u);
    }
    if (next) {
        ultoa(next, digits, 10);
        write_text(13u, 8u, digits, 0u);
        write_text(18u, 8u, ">", 0u);
    }
    write_text(3u, 13u, "HOLD < > TO SCAN", 0u);
    write_text(MENU_LEFT, 17u, "A: JUMP    B: BACK", 0u);
    display_present_window();
}

static void write_count(uint8_t x, uint8_t row, uint16_t count,
                        const char *one, const char *many, const char *empty) {
    if (count) {
        char digits[6];

        ultoa(count, digits, 10);
        x = write_text(x, row, digits, 0u);
        write_text(x, row, count == 1u ? one : many, 0u);
    } else {
        write_text(x, row, empty, 0u);
    }
}

static void write_choice(uint8_t row, const char *text, uint8_t selected) {
    if (selected) {
        fill_row(MENU_LEFT, row - 1u, MENU_WIDTH, TAB_RULE);
        fill_row(MENU_LEFT, row, MENU_WIDTH, PANEL_BLANK);
    }
    write_text(2u, row, text, selected);
}

void navigation_draw_playlist(uint8_t mode, const char *subject, uint16_t matching_count,
                              uint8_t similar_count, uint8_t active, uint16_t bars) BANKED {
    static const char *const choices[] = { "ORDERED", "SHUFFLE", "SAME SUBJECT", "SIMILAR CANVASES" };
    char bars_text[6];

    begin_menu("PLAYLIST");
    if (active) write_text(12u, 1u, "PLAYING", 0u);

    for (uint8_t choice = 0u; choice < NAVIGATION_PLAYLIST_MODES; ++choice) {
        write_choice(4u + choice * 2u, choices[choice], choice == mode);
    }

    fill_row(MENU_LEFT, 11u, MENU_WIDTH, TILE_RULE);
    if (mode == NAVIGATION_SAME_SUBJECT) {
        if (subject && *subject) write_text(MENU_LEFT, 12u, subject, 0u);
        write_count(MENU_LEFT, 13u, matching_count, " MATCHING DAY", " MATCHING DAYS", "NO OTHER DAYS");
    } else if (mode == NAVIGATION_SIMILAR) {
        write_text(MENU_LEFT, 12u, "BASEPAINT PICKS", 0u);
        write_count(MENU_LEFT, 13u, similar_count, " INCLUDED DAY", " INCLUDED DAYS", "NO INCLUDED DAYS");
    }

    ultoa(bars, bars_text, 10);
    write_text(MENU_LEFT, 14u, "UP/DOWN: MODE", 0u);
    write_text(MENU_LEFT, 15u, "BARS <", 0u);
    write_text(12u - (uint8_t)strlen(bars_text), 15u, bars_text, 0u);
    write_text(13u, 15u, ">", 0u);
    write_text(MENU_LEFT, 17u, "A: PLAY    B: BACK", 0u);
    display_present_window();
}

void navigation_draw_browser(uint8_t choice, const char *subject, uint16_t active_count) BANKED {
    static const char *const choices[] = { "JUMP TO DAY", "BROWSE BY SUBJECT", "ALL CANVASES" };

    begin_menu("GALLERY BROWSER");
    for (uint8_t i = 0u; i < NAVIGATION_BROWSER_CHOICES; ++i) {
        write_choice(4u + i * 2u, choices[i], i == choice);
    }

    fill_row(MENU_LEFT, 11u, MENU_WIDTH, TILE_RULE);
    write_text(MENU_LEFT, 12u, subject && *subject ? subject : "ALL CANVASES", 0u);
    write_count(MENU_LEFT, 13u, active_count, " CANVAS", " CANVASES", "NO CANVASES");
    write_text(MENU_LEFT, 15u, "UP/DOWN: CHOOSE", 0u);
    write_text(MENU_LEFT, 17u, "A: SELECT  B: BACK", 0u);
    display_present_window();
}

static void load_subject_palette(void) {
    static const palette_color_t dim_colors[] = {
        RGB(2, 3, 6), RGB(14, 14, 14), RGB(6, 11, 15), RGB(14, 14, 14)
    };

    if (subject_palette_saved) return;

    display_wait_vblank();
    for (uint8_t color = 0u; color < 4u; ++color) {
        const uint8_t offset = SUBJECT_DIM_PALETTE * 8u + color * 2u;
        uint8_t low;

        BCPS_REG = offset;
        low = BCPD_REG;
        BCPS_REG = offset + 1u;
        saved_subject_palette[color] = ((uint16_t)BCPD_REG << 8) | low;
    }
    set_bkg_palette(SUBJECT_DIM_PALETTE, 1u, dim_colors);
    subject_palette_saved = 1u;
}

void navigation_restore_subject_palette(void) BANKED {
    if (subject_palette_saved) {
        display_wait_vblank();
        set_bkg_palette(SUBJECT_DIM_PALETTE, 1u, saved_subject_palette);
        subject_palette_saved = 0u;
    }
}

void navigation_draw_subjects(uint8_t choice, uint8_t active, const char *const *names,
                              const uint16_t *counts, uint8_t total_subjects) BANKED {
    char digits[4];
    uint8_t first = 0u;
    uint8_t visible = total_subjects;
    uint8_t x;
    uint8_t needs_dim_palette = 0u;

    begin_menu("BROWSE BY SUBJECT");
    if (!total_subjects || !names || !counts) {
        write_text(MENU_LEFT, 7u, "NO SUBJECTS", 0u);
        write_text(12u, 17u, "B: BACK", 0u);
        display_present_window();
        return;
    }

    if (choice >= total_subjects) choice = total_subjects - 1u;
    if (visible > SUBJECT_VISIBLE) {
        const uint8_t center = SUBJECT_VISIBLE / 2u - 1u;
        const uint8_t last = total_subjects - SUBJECT_VISIBLE;

        visible = SUBJECT_VISIBLE;
        if (choice > center) first = choice - center;
        if (first > last) first = last;
    }
    for (uint8_t position = 0u; position < visible; ++position) {
        const uint8_t subject = first + position;
        const uint8_t row = SUBJECT_FIRST_ROW + position;

        if (subject == choice) window_tiles[row * DISPLAY_MAP_STRIDE] = FACT_ARROW;
        if (subject == active) window_tiles[row * DISPLAY_MAP_STRIDE + MENU_RIGHT] = TILE_DOT_ACTIVE;
        write_text(MENU_LEFT, row, names[subject], 0u);
        if (!counts[subject]) {
            needs_dim_palette = 1u;
            memset(window_attributes + row * DISPLAY_MAP_STRIDE + MENU_LEFT, SUBJECT_DIM_ATTRIBUTES, MENU_WIDTH);
        }
    }

    fill_row(MENU_LEFT, 12u, MENU_WIDTH, TILE_RULE);
    ultoa((uint16_t)choice + 1u, digits, 10);
    x = write_text(MENU_LEFT, 13u, digits, 0u);
    x = write_text(x, 13u, "/", 0u);
    ultoa(total_subjects, digits, 10);
    x = write_text(x, 13u, digits, 0u);
    if (counts[choice]) {
        write_count(x + 1u, 13u, counts[choice], " CANVAS", " CANVASES", "");
    } else {
        write_text(x, 13u, " UNAVAILABLE", 0u);
    }
    if (choice == active) write_text(MENU_LEFT, 14u, "ACTIVE FILTER", 0u);
    if (total_subjects > 1u) write_text(MENU_LEFT, 15u, "UP/DOWN: SCROLL", 0u);
    write_text(MENU_LEFT, 17u, counts[choice] ? "A: APPLY   B: BACK" : "           B: BACK", 0u);
    if (needs_dim_palette) load_subject_palette();
    display_present_window();
}
