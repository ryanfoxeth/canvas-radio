#pragma bank 1

#include <gb/cgb.h>
#include <gb/gb.h>
#include <stdlib.h>
#include <string.h>

#include "display.h"
#include "font.h"
#include "info.h"
#include "info_icons.h"

#define CARD_PALETTE 7u
#define CARD_ATTRIBUTES (0x08u | CARD_PALETTE)
#define X_FLIP 0x20u
#define Y_FLIP 0x40u
#define THUMB_X 2u
#define THUMB_Y 3u
#define TITLE_X 8u
#define TITLE_COLUMNS 11u
#define TITLE_TALL_LINES 3u
#define TITLE_LINES 7u

enum { MUSIC_ICON = INFO_ICON_FIRST_TILE + 12 };

#define INK(mask) mask, mask
static const uint8_t card_marks[] = {
    INK(0x01), INK(0x01), INK(0x01), INK(0x01), /* Frame side */
    INK(0x01), INK(0x01), INK(0x01), INK(0x01),
    INK(0), INK(0), INK(0), INK(0), /* Frame cap */
    INK(0), INK(0), INK(0), INK(0xff),
    INK(0), INK(0), INK(0), INK(0), /* Frame corner */
    INK(0), INK(0), INK(0), INK(0x01),
    INK(0), INK(0), INK(0), INK(0), /* Tab highlight */
    INK(0), INK(0), INK(0), INK(0xff),
    INK(0), INK(0x18), INK(0x0c), INK(0x7e), /* Mapping arrow */
    INK(0x0c), INK(0x18), INK(0), INK(0),
    0x60, 0, 0x64, 0, 0x08, 0, 0x10, 0, /* Percent */
    0x20, 0, 0x4c, 0, 0x0c, 0, 0, 0,
    0x38, 0, 0x44, 0, 0x04, 0, 0x08, 0, /* Question mark */
    0x10, 0, 0x00, 0, 0x10, 0, 0, 0,
    0x10, 0, 0x10, 0, 0x10, 0, 0x10, 0, /* Exclamation mark */
    0x10, 0, 0x00, 0, 0x10, 0, 0, 0,
    0x30, 0, 0x48, 0, 0x30, 0, 0x54, 0, /* Ampersand */
    0x48, 0, 0x48, 0, 0x34, 0, 0, 0,
    0x28, 0, 0x28, 0, 0x28, 0, 0x00, 0, /* Quotation mark */
    0x00, 0, 0x00, 0, 0x00, 0, 0, 0,
    0x00, 0, 0x10, 0, 0x10, 0, 0x7c, 0, /* Plus */
    0x10, 0, 0x10, 0, 0x00, 0, 0, 0,
};
#undef INK

static const uint8_t archive_punctuation[] = {
    0x08, 0, 0x10, 0, 0x20, 0, 0x20, 0, /* ( */
    0x20, 0, 0x10, 0, 0x08, 0, 0, 0,
    0x20, 0, 0x10, 0, 0x08, 0, 0x08, 0, /* ) */
    0x08, 0, 0x10, 0, 0x20, 0, 0, 0,
    0x38, 0, 0x44, 0, 0x5c, 0, 0x54, 0, /* @ */
    0x5c, 0, 0x40, 0, 0x3c, 0, 0, 0,
    0x00, 0, 0x00, 0, 0x7c, 0, 0x00, 0, /* = */
    0x7c, 0, 0x00, 0, 0x00, 0, 0, 0,
};

static uint8_t type_loaded;

static const char *const keys[] = {
    "C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"
};

static const char *const modes[] = {
    "MAJOR", "MINOR", "DORIAN", "MAJ PENTA"
};

static const char *const grooves[] = {
    "STRAIGHT", "SWUNG", "SYNCOPATED", "SPACIOUS"
};

static const char *const hues[] = {
    "RED", "ORANGE", "YELLOW", "LIME", "GREEN", "MINT",
    "CYAN", "AZURE", "BLUE", "VIOLET", "MAGENTA", "ROSE"
};

static uint8_t glyph(char ch) {
    if (ch >= 'a' && ch <= 'z') ch -= 'a' - 'A';
    if (ch >= 'A' && ch <= 'Z') return TILE_A + (ch - 'A');
    if (ch >= '0' && ch <= '9') return TILE_0 + (ch - '0');

    switch (ch) {
        case '#': return TILE_HASH;
        case '-': return TILE_DASH;
        case '.': return TILE_PERIOD;
        case ',': return TILE_COMMA;
        case '\'': return TILE_APOSTROPHE;
        case '/': return TILE_SLASH;
        case '%': return TILE_PERCENT;
        case ':': return TILE_COLON;
        case '?': return TILE_QUESTION;
        case '!': return TILE_EXCLAMATION;
        case '&': return TILE_AMPERSAND;
        case '"': return TILE_QUOTE;
        case '+': return TILE_PLUS;
        case '(': return TILE_PAREN_LEFT;
        case ')': return TILE_PAREN_RIGHT;
        case '@': return TILE_AT;
        case '=': return TILE_EQUALS;
        case '<': return TILE_LEFT;
        case '>': return TILE_RIGHT;
        default: return TILE_BLANK;
    }
}

static uint8_t title_line_length(const char *title, uint8_t columns) {
    uint8_t length = 0u;
    uint8_t last_space = 0u;

    while (length < columns && title[length]) {
        if (title[length] == ' ') last_space = length;
        ++length;
    }
    if (title[length] && title[length] != ' ' && last_space) return last_space;
    return length;
}

void info_draw_gallery_title(const char *title, uint8_t first_row) BANKED {
    uint8_t first[19] = {0};
    uint8_t second[16] = {0};
    const uint8_t first_length = title_line_length(title, sizeof(first));

    for (uint8_t i = 0u; i < first_length; ++i) first[i] = glyph(*title++);
    while (*title == ' ') ++title;

    uint8_t second_length = 0u;
    while (second_length < sizeof(second) && title[second_length]) {
        second[second_length] = glyph(title[second_length]);
        ++second_length;
    }
    if (title[second_length]) {
        second[13] = TILE_PERIOD;
        second[14] = TILE_PERIOD;
        second[15] = TILE_PERIOD;
    }
    display_wait_vblank();
    set_bkg_tiles(0u, first_row, sizeof(first), 1u, first);
    set_bkg_tiles(0u, first_row + 1u, sizeof(second), 1u, second);
}

static uint8_t tall_glyph(uint8_t tile) {
    if (tile >= TILE_A && tile < TILE_A + 26u) return TALL_A + (tile - TILE_A) * 2u;
    if (tile >= TILE_0 && tile < TILE_0 + 10u) return TALL_0 + (tile - TILE_0) * 2u;
    if (tile == TILE_APOSTROPHE) return TALL_APOSTROPHE;
    if (tile == TILE_COMMA) return TALL_COMMA;
    return TILE_BLANK;
}

static void upload_tall_glyph(uint8_t source, uint8_t target) {
    uint8_t tiles[32] = {0};
    const uint8_t *ink = ui_tiles + (uint16_t)source * 16u;

    /* Double the cap height, thicken the strokes, and give the right edge
     * a one-pixel shadow in the dark color of the shared UI palette. */
    for (uint8_t row = 0; row < 14u; ++row) {
        const uint8_t mask = ink[row & 0xfeu];
        const uint8_t stroke = mask | (mask >> 1);
        tiles[(row + 1u) * 2u] = stroke;
        tiles[(row + 1u) * 2u + 1u] = (stroke >> 1) & ~stroke;
    }
    set_bkg_data(target, 2u, tiles);
}

static void upload_panel_glyph(uint8_t source, uint8_t target) {
    uint8_t tile[16];
    const uint8_t *ink = ui_tiles + (uint16_t)source * 16u;

    for (uint8_t row = 0u; row < sizeof(tile); row += 2u) {
        tile[row] = ink[row];
        tile[row + 1u] = ~ink[row];
    }
    set_bkg_data(target, 1u, tile);
}

static void load_type(void) {
    if (type_loaded) return;

    VBK_REG = VBK_ATTRIBUTES;
    for (uint8_t tile = TILE_A; tile < TILE_A + 26u; ++tile) {
        upload_tall_glyph(tile, tall_glyph(tile));
    }
    for (uint8_t tile = TILE_0; tile < TILE_0 + 10u; ++tile) {
        upload_tall_glyph(tile, tall_glyph(tile));
    }
    upload_tall_glyph(TILE_APOSTROPHE, TALL_APOSTROPHE);
    upload_tall_glyph(TILE_COMMA, TALL_COMMA);
    upload_panel_glyph(TILE_BLANK, PANEL_BLANK);
    for (uint8_t tile = TILE_0; tile <= TILE_HASH; ++tile) {
        upload_panel_glyph(tile, PANEL_0 + tile - TILE_0);
    }
    set_bkg_data(FRAME_SIDE, sizeof(card_marks) / 16u, card_marks);
    set_bkg_data(TILE_PAREN_LEFT, sizeof(archive_punctuation) / 16u, archive_punctuation);
    set_bkg_data(INFO_ICON_FIRST_TILE, INFO_ICON_TILE_COUNT, info_icons);
    VBK_REG = VBK_TILES;
    type_loaded = 1u;
}

void info_restore_type(void) BANKED {
    type_loaded = 0u;
    load_type();
}

static palette_color_t artwork_accent(const CanvasInfo *info) {
    palette_color_t accent = RGB(14, 29, 22);
    uint8_t best = 0u;

    for (uint8_t i = 0u; i < info->palette_count; ++i) {
        const palette_color_t color = info->palette[i];
        const uint8_t red = color & 31u;
        const uint8_t green = (color >> 5) & 31u;
        const uint8_t blue = (color >> 10) & 31u;
        uint8_t light = red > green ? red : green;
        uint8_t dark = red < green ? red : green;
        uint8_t score;

        if (blue > light) light = blue;
        if (blue < dark) dark = blue;
        score = red + green + blue + (light - dark) * 3u;
        if (light >= 17u && score > best) {
            accent = color;
            best = score;
        }
    }
    return accent;
}

static void write_line(uint8_t x, uint8_t y, const char *text) {
    uint8_t *tile = window_tiles + y * DISPLAY_MAP_STRIDE + x;

    while (*text) *tile++ = glyph(*text++);
}

static void write_panel(uint8_t x, uint8_t y, const char *text) {
    uint8_t *tile = window_tiles + y * DISPLAY_MAP_STRIDE + x;

    while (*text) {
        const uint8_t small = glyph(*text++);
        *tile++ = small >= TILE_0 && small <= TILE_HASH ? PANEL_0 + small - TILE_0 : PANEL_BLANK;
    }
}

static void write_tall(uint8_t x, uint8_t y, const char *text, uint8_t length) {
    uint8_t *top = window_tiles + y * DISPLAY_MAP_STRIDE + x;
    uint8_t *bottom = top + DISPLAY_MAP_STRIDE;

    while (length--) {
        const uint8_t small_tile = glyph(*text++);
        const uint8_t large_tile = tall_glyph(small_tile);

        *top++ = large_tile ? large_tile : small_tile;
        *bottom++ = large_tile ? large_tile + 1u : TILE_BLANK;
    }
}

static void draw_rule(uint8_t x, uint8_t y, uint8_t width, uint8_t tile) {
    memset(window_tiles + y * DISPLAY_MAP_STRIDE + x, tile, width);
}

static void place(uint8_t x, uint8_t y, uint8_t tile, uint8_t attributes) {
    const uint16_t offset = y * DISPLAY_MAP_STRIDE + x;
    window_tiles[offset] = tile;
    window_attributes[offset] = attributes;
}

static void draw_icon(uint8_t x, uint8_t y, uint8_t first) {
    place(x, y, first, CARD_ATTRIBUTES);
    place(x + 1u, y, first + 1u, CARD_ATTRIBUTES);
    place(x, y + 1u, first + 2u, CARD_ATTRIBUTES);
    place(x + 1u, y + 1u, first + 3u, CARD_ATTRIBUTES);
}

static void draw_title(const char *title) {
    const char *lines[TITLE_LINES];
    uint8_t lengths[TITLE_LINES];
    uint8_t count = 0u;

    while (*title && count < TITLE_LINES) {
        while (*title == ' ') ++title;
        if (!*title) break;
        const uint8_t length = title_line_length(title, TITLE_COLUMNS);

        lines[count] = title;
        lengths[count++] = length;
        title += length;
    }
    if (count <= TITLE_TALL_LINES) {
        for (uint8_t i = 0u; i < count; ++i) {
            write_tall(TITLE_X, 6u - count + i * 2u, lines[i], lengths[i]);
        }
        return;
    }

    const uint8_t first_row = 2u + (TITLE_LINES - count) / 2u;
    for (uint8_t i = 0u; i < count; ++i) {
        char line[TITLE_COLUMNS + 1];
        uint8_t length = lengths[i];

        if (*title && i == count - 1u) {
            if (length > TITLE_COLUMNS - 3u) length = TITLE_COLUMNS - 3u;
            memcpy(line, lines[i], length);
            memcpy(line + length, "...", 4u);
        } else {
            memcpy(line, lines[i], length);
            line[length] = '\0';
        }
        write_line(TITLE_X, first_row + i, line);
    }
}

static void draw_thumb(const uint8_t *attributes) {
    const uint8_t right = THUMB_X + CANVAS_THUMBNAIL_SIDE;
    const uint8_t bottom = THUMB_Y + CANVAS_THUMBNAIL_SIDE;
    uint8_t tile = CANVAS_THUMBNAIL_FIRST_TILE;

    if (!attributes) return;

    place(THUMB_X - 1u, THUMB_Y - 1u, FRAME_CORNER, CARD_ATTRIBUTES);
    place(right, THUMB_Y - 1u, FRAME_CORNER, CARD_ATTRIBUTES | X_FLIP);
    place(THUMB_X - 1u, bottom, FRAME_CORNER, CARD_ATTRIBUTES | Y_FLIP);
    place(right, bottom, FRAME_CORNER, CARD_ATTRIBUTES | X_FLIP | Y_FLIP);
    for (uint8_t x = THUMB_X; x < right; ++x) {
        place(x, THUMB_Y - 1u, FRAME_CAP, CARD_ATTRIBUTES);
        place(x, bottom, FRAME_CAP, CARD_ATTRIBUTES | Y_FLIP);
    }
    for (uint8_t y = THUMB_Y; y < bottom; ++y) {
        place(THUMB_X - 1u, y, FRAME_SIDE, CARD_ATTRIBUTES);
        for (uint8_t x = THUMB_X; x < right; ++x) {
            place(x, y, tile++, *attributes++);
        }
        place(right, y, FRAME_SIDE, CARD_ATTRIBUTES | X_FLIP);
    }
}

static void format_count(char *grouped, uint32_t value) {
    char digits[11];
    uint8_t length;
    uint8_t out = 0u;

    ultoa(value, digits, 10);
    length = (uint8_t)strlen(digits);
    for (uint8_t i = 0u; i < length; ++i) {
        if (i && (length - i) % 3u == 0u) grouped[out++] = ',';
        grouped[out++] = digits[i];
    }
    grouped[out] = '\0';
}

static void stat_line(uint8_t y, const char *label, const char *value) {
    write_line(1u, y, label);
    write_line(19u - (uint8_t)strlen(value), y, value);
}

static void stat_count(uint8_t y, const char *label, uint32_t count) {
    char value[14];

    if (count == CANVAS_TOTAL_UNKNOWN) {
        stat_line(y, label, "--");
        return;
    }
    format_count(value, count);
    if (strlen(label) + strlen(value) > DISPLAY_COLUMNS - 3u) ultoa(count, value, 10);
    stat_line(y, label, value);
}

static void art_page(const CanvasInfo *info, const uint8_t *thumbnail_attributes) {
    char day[7] = "#";

    write_line(1u, 1u, info->date);
    ultoa(info->day, day + 1, 10);
    write_line(19u - (uint8_t)strlen(day), 1u, day);
    draw_title(info->title);
    draw_thumb(thumbnail_attributes);
    draw_rule(1u, 9u, 18u, TILE_RULE);

    stat_count(10u, "ARTISTS", info->artists == CANVAS_ARTISTS_UNKNOWN ?
               CANVAS_TOTAL_UNKNOWN : (uint32_t)info->artists);
    stat_count(12u, "MINTED", info->minted);
    stat_count(14u, info->placements != CANVAS_TOTAL_UNKNOWN && info->placements > 9999999UL ?
               "PIXELS" : "PLACEMENTS", info->placements);
}

static void tune_page(const CanvasInfo *info, uint8_t track) {
    const MusicProfile *music = music_track_profile(&info->music, track);
    const char *heading = "LIVE CHIPTUNE";
#ifdef CANVAS_HAS_ALTERNATE_MUSIC
    const uint8_t has_alternate = info->alternate_track != MUSIC_TRACK_GENERATED;
#endif
    char text[16];
    char voices[] = "2";

#ifdef CANVAS_HAS_ALTERNATE_MUSIC
    if (has_alternate) {
        heading = track == MUSIC_TRACK_GENERATED ? "GENERATED TUNE" : "PRYN BEAT 2";
    }
#endif
    write_line(1u, 1u, heading);
    draw_icon(4u, 4u, MUSIC_ICON);
    ultoa(music->tempo, text, 10);
    write_tall(7u, 4u, text, (uint8_t)strlen(text));
    write_line(11u, 5u, "BPM");
    draw_rule(1u, 7u, 18u, TILE_RULE);

    strcpy(text, keys[music->tonic % 12u]);
    strcat(text, " ");
    strcat(text, modes[music->mode & 3u]);
#ifdef CANVAS_HAS_ALTERNATE_MUSIC
    if (track != MUSIC_TRACK_GENERATED) stat_line(9u, "MIX", "KEYS/DRUMS");
    else
#endif
        stat_line(9u, "KEY", text);
    stat_line(11u, "GROOVE", grooves[music->groove & 3u]);
    if (music->density) ++voices[0];
    if (music->density >= 2u) ++voices[0];
    stat_line(13u, "VOICES", voices);
#ifdef CANVAS_HAS_ALTERNATE_MUSIC
    if (has_alternate) {
        write_line(1u, 15u, track == MUSIC_TRACK_GENERATED ? "A: BEAT 2" : "A: GENERATED");
    }
#endif
}

static void fact_score(uint8_t y, const char *label, uint16_t score) {
    char text[7];
    char *tail;

    ultoa(score / 10u, text, 10);
    tail = text + strlen(text);
    *tail++ = '.';
    *tail++ = '0' + score % 10u;
    *tail++ = '%';
    *tail = '\0';
    stat_line(y, label, text);
}

static void fact_result(uint8_t y, const char *result) {
    place(1u, y, FACT_ARROW, CARD_ATTRIBUTES);
    write_line(3u, y, result);
}

static void facts_page(const MusicFacts *facts) {
    write_line(1u, 1u, "HOW ART SETS SOUND");
    fact_score(3u, "EDGE DETAIL", facts->edge);
    fact_result(4u, "BPM/BEAT/LAYERS");
    fact_score(6u, "BRIGHTNESS", facts->luma);
    fact_score(7u, "CHROMA", facts->chroma);
    fact_result(8u, "SCALE/LEAD TONE");
    fact_score(10u, "CONTRAST", facts->contrast);
    fact_result(11u, "BASS/DRUM TONE");
    stat_line(13u, "MAIN HUE", hues[facts->hue_sector % 12u]);
    fact_result(14u, "ROOT NOTE");
}

static void draw_tabs(uint8_t page) {
    static const char *const labels[] = { "ART", "TUNE", "WHY" };
    static const uint8_t starts[] = { 1u, 7u, 14u };
    static const uint8_t widths[] = { 5u, 6u, 5u };

    if (page != INFO_ART) place(0u, 17u, TILE_LEFT, CARD_ATTRIBUTES);
    if (page != INFO_FACTS) place(19u, 17u, TILE_RIGHT, CARD_ATTRIBUTES);
    for (uint8_t tab = 0u; tab < INFO_PAGE_COUNT; ++tab) {
        if (tab == page) {
            draw_rule(starts[tab], 16u, widths[tab], TAB_RULE);
            draw_rule(starts[tab], 17u, widths[tab], PANEL_BLANK);
            write_panel(starts[tab] + 1u, 17u, labels[tab]);
        } else {
            write_line(starts[tab] + 1u, 17u, labels[tab]);
        }
    }
}

void info_draw(const CanvasInfo *info, const uint8_t *thumbnail_attributes, uint8_t page,
               uint8_t track) BANKED {
    palette_color_t colors[] = {
        GALLERY_BACKDROP, RGB(29, 30, 30), RGB(6, 11, 15), artwork_accent(info)
    };

    load_type();
    display_prepare_window(TILE_BLANK, CARD_ATTRIBUTES);

    switch (page) {
        case INFO_SOUND: tune_page(info, track); break;
        case INFO_FACTS: facts_page(&info->music_facts); break;
        default: art_page(info, thumbnail_attributes); page = INFO_ART; break;
    }
    draw_tabs(page);

    display_wait_vblank();
    set_bkg_palette(CARD_PALETTE, 1u, colors);
    display_present_window();
}
