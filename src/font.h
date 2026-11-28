#ifndef CANVAS_RADIO_FONT_H
#define CANVAS_RADIO_FONT_H

/* 5x7 glyphs and the info card's divider. */
#define GLYPH(a, b, c, d, e, f, g) \
    (a) << 2, 0, (b) << 2, 0, (c) << 2, 0, (d) << 2, 0, \
    (e) << 2, 0, (f) << 2, 0, (g) << 2, 0, 0, 0
#define RAIL(low, high) low, high, low, high, low, high, low, high, \
                        low, high, low, high, low, high, low, high

enum {
    TILE_BLANK,
    TILE_RAIL,
    TILE_RAIL_ACTIVE,
    TILE_DOT_ACTIVE,
    TILE_DOT,
    TILE_0,
    TILE_A = TILE_0 + 10,
    TILE_HASH = TILE_A + 26,
    TILE_COLON,
    TILE_SLASH,
    TILE_LEFT,
    TILE_RIGHT,
    TILE_DASH,
    TILE_PERIOD,
    TILE_APOSTROPHE,
    TILE_COMMA,
    TILE_RULE,
    UI_TILE_COUNT
};

/* Additional Window tiles uploaded by the Info renderer. */
enum {
    PANEL_BLANK = 52,
    PANEL_0,
    TILE_PAREN_LEFT = 90,
    TILE_PAREN_RIGHT,
    TILE_AT,
    TILE_EQUALS,
    TALL_A = 112,
    TALL_0 = TALL_A + 26 * 2,
    TALL_APOSTROPHE = TALL_0 + 10 * 2,
    TALL_COMMA = TALL_APOSTROPHE + 2,
    FRAME_SIDE = TALL_COMMA + 2,
    FRAME_CAP,
    FRAME_CORNER,
    TAB_RULE,
    FACT_ARROW,
    TILE_PERCENT,
    TILE_QUESTION,
    TILE_EXCLAMATION,
    TILE_AMPERSAND,
    TILE_QUOTE,
    TILE_PLUS
};

#ifndef CANVAS_RADIO_FONT_IDS_ONLY
static const uint8_t ui_tiles[] = {
    GLYPH(0, 0, 0, 0, 0, 0, 0),
    RAIL(0x00, 0x18), RAIL(0x18, 0x18),
    0, 0, 0, 0, 0x18, 0x18, 0x3c, 0x3c,
    0x3c, 0x3c, 0x18, 0x18, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0x18, 0, 0x3c,
    0, 0x3c, 0, 0x18, 0, 0, 0, 0,

    GLYPH(14, 17, 19, 21, 25, 17, 14), /* 0 */
    GLYPH(4, 12, 4, 4, 4, 4, 14),
    GLYPH(14, 17, 1, 2, 4, 8, 31),
    GLYPH(30, 1, 1, 14, 1, 1, 30),
    GLYPH(2, 6, 10, 18, 31, 2, 2),
    GLYPH(31, 16, 16, 30, 1, 1, 30),
    GLYPH(14, 16, 16, 30, 17, 17, 14),
    GLYPH(31, 1, 2, 4, 8, 8, 8),
    GLYPH(14, 17, 17, 14, 17, 17, 14),
    GLYPH(14, 17, 17, 15, 1, 1, 14),

    GLYPH(14, 17, 17, 31, 17, 17, 17), /* A */
    GLYPH(30, 17, 17, 30, 17, 17, 30),
    GLYPH(14, 17, 16, 16, 16, 17, 14),
    GLYPH(30, 17, 17, 17, 17, 17, 30),
    GLYPH(31, 16, 16, 30, 16, 16, 31),
    GLYPH(31, 16, 16, 30, 16, 16, 16),
    GLYPH(14, 17, 16, 23, 17, 17, 15),
    GLYPH(17, 17, 17, 31, 17, 17, 17),
    GLYPH(14, 4, 4, 4, 4, 4, 14),
    GLYPH(7, 2, 2, 2, 2, 18, 12),
    GLYPH(17, 18, 20, 24, 20, 18, 17),
    GLYPH(16, 16, 16, 16, 16, 16, 31),
    GLYPH(17, 27, 21, 21, 17, 17, 17),
    GLYPH(17, 25, 21, 19, 17, 17, 17),
    GLYPH(14, 17, 17, 17, 17, 17, 14),
    GLYPH(30, 17, 17, 30, 16, 16, 16),
    GLYPH(14, 17, 17, 17, 21, 18, 13),
    GLYPH(30, 17, 17, 30, 20, 18, 17),
    GLYPH(15, 16, 16, 14, 1, 1, 30),
    GLYPH(31, 4, 4, 4, 4, 4, 4),
    GLYPH(17, 17, 17, 17, 17, 17, 14),
    GLYPH(17, 17, 17, 17, 17, 10, 4),
    GLYPH(17, 17, 17, 21, 21, 21, 10),
    GLYPH(17, 17, 10, 4, 10, 17, 17),
    GLYPH(17, 17, 10, 4, 4, 4, 4),
    GLYPH(31, 1, 2, 4, 8, 16, 31),

    GLYPH(10, 10, 31, 10, 31, 10, 10), /* # */
    GLYPH(0, 12, 12, 0, 12, 12, 0),   /* : */
    GLYPH(1, 1, 2, 4, 8, 16, 16),    /* / */
    GLYPH(2, 4, 8, 16, 8, 4, 2),     /* < */
    GLYPH(8, 4, 2, 1, 2, 4, 8),      /* > */
    GLYPH(0, 0, 0, 14, 0, 0, 0),     /* - */
    GLYPH(0, 0, 0, 0, 0, 12, 12),    /* . */
    GLYPH(12, 12, 8, 0, 0, 0, 0),    /* ' */
    GLYPH(0, 0, 0, 0, 4, 4, 8),      /* , */
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0xff, 0, 0, 0, 0, 0, 0
};
#endif

#undef RAIL
#undef GLYPH
#endif
