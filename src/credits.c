#pragma bank 255

#include "credits.h"

#ifdef CANVAS_CREDIT_COUNT
#include <gb/cgb.h>
#include <stdlib.h>
#include <string.h>

#include "display.h"
#define CANVAS_RADIO_FONT_IDS_ONLY
#include "font.h"

#define CREDIT_FIRST_ROW 4u
#define CREDIT_ROWS 10u
#define CREDIT_LABEL_X 7u
#define CREDIT_LABEL_WIDTH 12u
#define CREDIT_SYMBOL_FIRST 240u

typedef struct {
    uint32_t pixels;
    uint8_t name_length;
    uint8_t identity[CREDIT_NAME_LIMIT + 1u];
} Credit;

static uint16_t credit_selection;
static uint16_t credit_top;
static uint8_t credit_details;
static uint8_t credit_font;
static uint8_t credit_palette;

/* @, _, &, and + for artist handles. */
static const uint8_t credit_symbols[] = {
    0x38, 0, 0x44, 0, 0x5c, 0, 0x54, 0, 0x5c, 0, 0x40, 0, 0x3c, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0x7c, 0, 0, 0,
    0x30, 0, 0x48, 0, 0x30, 0, 0x54, 0, 0x48, 0, 0x54, 0, 0x28, 0, 0, 0,
    0, 0, 0x10, 0, 0x10, 0, 0x7c, 0, 0x10, 0, 0x10, 0, 0, 0, 0, 0
};

/* A credit page starts with a little-endian pixel total. Subsequent records
 * may store unsigned differences from the preceding artist's score.
 * A zero length selects the first and last four bytes of a wallet address. */
static void read_credit(uint16_t rank, Credit *credit) NONBANKED {
    const CreditPage *page = &canvas_credit_pages[rank / CREDIT_PAGE_SIZE];
    const uint8_t previous_bank = CURRENT_BANK;
    const uint8_t *record = page->records;

    SWITCH_ROM(page->bank);
#ifdef CANVAS_HAS_CREDIT_DELTAS
    memcpy(&credit->pixels, record, sizeof(credit->pixels));
    record += sizeof(credit->pixels);
    for (uint8_t i = rank % CREDIT_PAGE_SIZE; i; --i) {
        const uint8_t length = *record++;
        record += length ? length : CREDIT_WALLET_BYTES;
        uint8_t byte = *record++;
        uint32_t difference = byte & 127u;
        for (uint8_t shift = 7u; byte & 128u; shift += 7u) {
            byte = *record++;
            difference |= (uint32_t)(byte & 127u) << shift;
        }
        credit->pixels -= difference;
    }
#else
    for (uint8_t i = rank % CREDIT_PAGE_SIZE; i; --i) {
        const uint8_t length = record[4];
        record += 5u + (length ? length : CREDIT_WALLET_BYTES);
    }
    memcpy(&credit->pixels, record, sizeof(credit->pixels));
    record += sizeof(credit->pixels);
#endif
    credit->name_length = *record++;
    const uint8_t length = credit->name_length ? credit->name_length : CREDIT_WALLET_BYTES;
    memcpy(credit->identity, record, length);
    credit->identity[length] = '\0';
    SWITCH_ROM(previous_bank);
}

static uint8_t credit_glyph(char c) {
    if (c >= 'A' && c <= 'Z') return credit_font + TILE_A + c - 'A';
    if (c >= '0' && c <= '9') return credit_font + TILE_0 + c - '0';
    switch (c) {
        case '.': return credit_font + TILE_PERIOD;
        case '-': return credit_font + TILE_DASH;
        case '\'': return credit_font + TILE_APOSTROPHE;
        case '#': return credit_font + TILE_HASH;
        case '<': return credit_font + TILE_LEFT;
        case '>': return credit_font + TILE_RIGHT;
        case '@': return CREDIT_SYMBOL_FIRST;
        case '_': return CREDIT_SYMBOL_FIRST + 1u;
        case '&': return CREDIT_SYMBOL_FIRST + 2u;
        case '+': return CREDIT_SYMBOL_FIRST + 3u;
        default: return credit_font + TILE_BLANK;
    }
}

static void print_text(uint8_t x, uint8_t y, const char *text, uint8_t length) {
    uint8_t *tiles = window_tiles + (uint16_t)y * DISPLAY_MAP_STRIDE + x;

    while (length-- && *text) *tiles++ = credit_glyph(*text++);
}

static void print_number(uint8_t x, uint8_t y, uint32_t value) {
    char digits[11];
    ultoa(value, digits, 10);
    print_text(x, y, digits, 10u);
}

static void credit_rule(uint8_t y) {
    memset(window_tiles + (uint16_t)y * DISPLAY_MAP_STRIDE + 1u, credit_font + TILE_RULE, 18u);
}

static void wallet_hex(const Credit *credit, char *text, uint8_t first, uint8_t end) {
    static const char digits[] = "0123456789ABCDEF";

    while (first < end) {
        const uint8_t octet = credit->identity[first++];
        *text++ = digits[octet >> 4u];
        *text++ = digits[octet & 15u];
    }
    *text = '\0';
}

static void draw_list(void) {
    Credit credit;
    uint32_t selected_pixels = 0u;
    char label[CREDIT_LABEL_WIDTH + 1u];
    char rank[6];

    print_text(1u, 1u, "BASEPAINT CREDITS", 18u);
    print_number(1u, 2u, CANVAS_CREDIT_COUNT);
    print_text(7u, 2u, "ARTISTS", 7u);
    credit_rule(3u);
    for (uint8_t row = 0; row < CREDIT_ROWS && credit_top + row < CANVAS_CREDIT_COUNT; ++row) {
        const uint16_t index = credit_top + row;
        const uint8_t y = CREDIT_FIRST_ROW + row;

        read_credit(index, &credit);
        uitoa(index + 1u, rank, 10);
        print_text(6u - (uint8_t)strlen(rank), y, rank, 5u);
        if (credit.name_length > CREDIT_LABEL_WIDTH) {
            memcpy(label, credit.identity, CREDIT_LABEL_WIDTH - 1u);
            label[CREDIT_LABEL_WIDTH - 1u] = '.';
            label[CREDIT_LABEL_WIDTH] = '\0';
        } else if (credit.name_length) {
            memcpy(label, credit.identity, credit.name_length + 1u);
        } else {
            memcpy(label, "0X", 2u);
            wallet_hex(&credit, label + 2u, 0u, 2u);
            memcpy(label + 6u, "..", 2u);
            wallet_hex(&credit, label + 8u, 6u, 8u);
        }
        print_text(CREDIT_LABEL_X, y, label, CREDIT_LABEL_WIDTH);
        if (index == credit_selection) {
            selected_pixels = credit.pixels;
            print_text(0u, y, ">", 1u);
        }
    }
    credit_rule(14u);
    print_text(1u, 15u, "PIXELS", 6u);
    print_number(8u, 15u, selected_pixels);
    print_text(1u, 16u, "<> PAGE", 7u);
    print_text(1u, 17u, "A INFO       B BACK", 19u);
}

static void draw_details(void) {
    Credit credit;
    char identity[19];

    read_credit(credit_selection, &credit);
    print_text(1u, 1u, "BASEPAINT ARTIST", 18u);
    print_text(1u, 3u, "RANK", 4u);
    print_number(6u, 3u, (uint32_t)credit_selection + 1u);
    credit_rule(4u);
    if (credit.name_length) {
        print_text(1u, 6u, (const char *)credit.identity, 18u);
        if (credit.name_length > 18u) print_text(1u, 7u, (const char *)credit.identity + 18u, 18u);
    } else {
        memcpy(identity, "0X", 2u);
        wallet_hex(&credit, identity + 2u, 0u, 4u);
        print_text(1u, 6u, identity, 10u);
        memcpy(identity, "..", 2u);
        wallet_hex(&credit, identity + 2u, 4u, 8u);
        print_text(1u, 7u, identity, 10u);
    }
    print_text(1u, 11u, "PIXELS PLACED", 18u);
    print_number(1u, 12u, credit.pixels);
    print_text(1u, 17u, "B BACK", 6u);
}

static void draw_credits(void) {
    display_prepare_window(credit_font + TILE_BLANK, credit_palette);
    if (credit_details) draw_details();
    else draw_list();
    display_present_gallery();
}

void credits_open(uint8_t font_first, uint8_t palette) BANKED {
    credit_selection = 0u;
    credit_top = 0u;
    credit_details = 0u;
    credit_font = font_first;
    credit_palette = palette;
    VBK_REG = VBK_TILES;
    set_bkg_data(CREDIT_SYMBOL_FIRST, sizeof(credit_symbols) / DISPLAY_TILE_BYTES, credit_symbols);
    draw_credits();
}

uint8_t credits_update(uint8_t pressed, uint8_t repeated) BANKED {
    if (pressed & J_B) {
        if (!credit_details) return 1u;
        credit_details = 0u;
    } else if (pressed & J_A) {
        credit_details ^= 1u;
    } else if (!credit_details) {
        const uint8_t events = pressed | repeated;
        const uint8_t page_turn = events & (J_LEFT | J_RIGHT);
        const uint8_t step = page_turn ? CREDIT_ROWS : 1u;
        uint16_t next = credit_selection;
        if (events & (J_UP | J_LEFT)) next = next >= step ? next - step : 0u;
        else if (events & (J_DOWN | J_RIGHT)) {
            next += (CANVAS_CREDIT_COUNT - 1u - next < step) ? CANVAS_CREDIT_COUNT - 1u - next : step;
        }
        if (next == credit_selection) return 0u;
        if (page_turn) {
            const uint16_t row = credit_selection - credit_top;
            const uint16_t top = next >= row ? next - row : 0u;
            const uint16_t last_top = CANVAS_CREDIT_COUNT > CREDIT_ROWS ? CANVAS_CREDIT_COUNT - CREDIT_ROWS : 0u;
            credit_top = top < last_top ? top : last_top;
        }
        credit_selection = next;
        if (next < credit_top) credit_top = next;
        else if (next - credit_top >= CREDIT_ROWS) credit_top = next - CREDIT_ROWS + 1u;
    } else {
        return 0u;
    }
    draw_credits();
    return 0u;
}

#ifdef CANVAS_HAS_ATTRACT_VIDEO
enum {
    SCORE_GRID_TILE,
    SCORE_BLANK_TILE,
    SCORE_TOP_CORNER,
    SCORE_SIDE_TILE,
    SCORE_BOTTOM_CORNER,
    SCORE_CHIP_ONE_TOP,
    SCORE_CHIP_ONE_BOTTOM,
    SCORE_CHIP_TWO_TOP,
    SCORE_CHIP_TWO_BOTTOM
};

enum {
    SCORE_GRID_PALETTE,
    SCORE_HEADER_PALETTE,
    SCORE_CARD_PALETTE,
    SCORE_TOTAL_PALETTE,
    SCORE_RANK_PALETTE,
    SCORE_SWATCH_PALETTE
};

#define SCORE_NAME_WIDTH 18u
#define SCORE_TEXT_LEFT 1u
#define SCORE_HEADER_ROWS 2u
#define SCORE_RANK_ROWS 2u
#define SCORE_TOTAL_ROWS 2u
#define SCORE_GAP_ROWS 1u
#define SCORE_CARD_FIXED_ROWS (SCORE_RANK_ROWS + SCORE_TOTAL_ROWS + SCORE_GAP_ROWS)
#define SCORE_FOOTER_Y 132u
#define SCORE_ENTRY_ROWS ((SCORE_FOOTER_Y + 7u) / 8u)
#define SCORE_BG_MAP 0x9800u
#define SCORE_MAP_ROWS 32u
#define SCORE_END_HOLD 75u
#define SCORE_FLIP_X 0x20u
#define SCORE_FONT_BANK 0x08u
#define SCORE_FONT_FIRST 1u /* Tile 0 is reserved for the title curtain. */
#define SCORE_LETTERS (TILE_COMMA - TILE_0 + 1u)
#define SCORE_GLYPHS (SCORE_LETTERS + sizeof(credit_symbols) / DISPLAY_TILE_BYTES)
#define SCORE_SLICE_BYTES (SCORE_GLYPHS * DISPLAY_TILE_BYTES)

static uint8_t score_card_rows[CREDITS_SCORE_COUNT + 1u];
static uint16_t score_offset;
static uint16_t score_distance;
static uint16_t score_next_frame;
static uint16_t score_frame_step;
static uint16_t score_frame_remainder;
static uint16_t score_frame_error;
static uint8_t score_last_row;

static const palette_color_t score_palettes[] = {
    RGB(3, 4, 10), RGB(24, 26, 30), RGB(5, 6, 14), RGB(12, 13, 20),
    RGB(17, 5, 28), RGB(31, 31, 31), RGB(21, 8, 31), RGB(9, 5, 19),
    RGB(30, 29, 31), RGB(6, 4, 12), RGB(23, 21, 27), RGB(4, 5, 12),
    RGB(25, 24, 29), RGB(9, 6, 16), RGB(19, 18, 24), RGB(4, 5, 12),
    RGB(8, 5, 18), RGB(25, 31, 17), RGB(16, 11, 28), RGB(4, 5, 12),
    RGB(17, 5, 28), RGB(31, 15, 23), RGB(14, 26, 31), RGB(24, 31, 13)
};

/* All chrome is 8-pixel artwork, using the same tile grid as the text. */
static const uint8_t score_tiles[] = {
    0, 0xf0, 0, 0xf0, 0, 0xf0, 0, 0xf0, 0, 0x0f, 0, 0x0f, 0, 0x0f, 0, 0x0f,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0xf0, 0xf0, 0xe0, 0xef, 0xc0, 0xd0, 0xc0, 0xd0, 0xc0, 0xd0, 0xc0, 0xd0, 0xc0, 0xd0, 0xc0, 0xd0,
    0xc0, 0xd0, 0xc0, 0xd0, 0xc0, 0xd0, 0xc0, 0xd0, 0xc0, 0xd0, 0xc0, 0xd0, 0xc0, 0xd0, 0xc0, 0xd0,
    0xc0, 0xd0, 0xc0, 0xd0, 0xc0, 0xd0, 0xc0, 0xd0, 0xc0, 0xdf, 0xe0, 0xe0, 0xf0, 0xf0, 0xff, 0xff,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0x38, 0, 0x7c, 0, 0x7c, 0,
    0x7c, 0, 0x7c, 0, 0x38, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0x38, 0, 0x7c, 0, 0x7c,
    0, 0x7c, 0, 0x7c, 0, 0x38, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
};

enum {
    SCORE_TEXT_TOP,
    SCORE_TEXT_BOTTOM,
    SCORE_WRAP_BOTTOM,
    SCORE_FOOTER_TEXT
};

static uint8_t score_glyph(char letter) {
    const uint8_t tile = letter == ',' ? credit_font + TILE_COMMA : credit_glyph(letter);
    if (tile == credit_font + TILE_BLANK) return UINT8_MAX;
    return tile >= CREDIT_SYMBOL_FIRST ?
        SCORE_LETTERS + tile - CREDIT_SYMBOL_FIRST : tile - credit_font - TILE_0;
}

static void score_text(uint8_t x, uint8_t row, const char *text, uint8_t length, uint8_t slice) {
    const uint16_t offset = (uint16_t)row * DISPLAY_MAP_STRIDE + x;
    uint8_t *tiles = window_tiles + offset;
    uint8_t *attributes = window_attributes + offset;
    const uint8_t first = SCORE_FONT_FIRST + slice * SCORE_GLYPHS;

    for (uint8_t i = 0u; i < length && text[i]; ++i) {
        const uint8_t glyph = score_glyph(text[i]);
        if (glyph == UINT8_MAX) continue;
        tiles[i] = first + glyph;
        attributes[i] |= SCORE_FONT_BANK;
    }
}

static void score_frame_row(uint8_t row, uint8_t palette, uint8_t edge, uint8_t fill) {
    uint8_t *tiles = window_tiles + (uint16_t)row * DISPLAY_MAP_STRIDE;
    uint8_t *attributes = window_attributes + (uint16_t)row * DISPLAY_MAP_STRIDE;
    memset(tiles + 1u, fill, DISPLAY_COLUMNS - 2u);
    memset(attributes, palette, DISPLAY_COLUMNS);
    tiles[0] = tiles[DISPLAY_COLUMNS - 1u] = edge;
    attributes[DISPLAY_COLUMNS - 1u] |= SCORE_FLIP_X;
}

static void score_swatch(uint8_t x, uint8_t y, uint8_t tile) {
    const uint16_t offset = (uint16_t)y * DISPLAY_MAP_STRIDE + x;
    window_tiles[offset] = tile;
    window_attributes[offset] = SCORE_SWATCH_PALETTE;
}

static uint8_t score_name_break(const char *name, uint8_t length) {
    if (length <= SCORE_NAME_WIDTH) return length;

    const uint8_t middle = length / 2u;
    uint8_t split = SCORE_NAME_WIDTH;
    uint8_t best_distance = CREDIT_NAME_LIMIT;
    for (uint8_t i = length - SCORE_NAME_WIDTH; i <= SCORE_NAME_WIDTH; ++i) {
        if (name[i - 1u] != '.' && name[i - 1u] != '-' && name[i - 1u] != ' ') continue;
        const uint8_t distance = i > middle ? i - middle : middle - i;
        if (distance < best_distance) {
            split = i;
            best_distance = distance;
        }
    }
    return split;
}

static void score_total(uint8_t row, uint32_t pixels, uint8_t slice) {
    char digits[11];
    char formatted[14];
    ultoa(pixels, digits, 10);
    const uint8_t length = (uint8_t)strlen(digits);
    uint8_t count = 0u;

    for (uint8_t i = 0u; i < length; ++i) {
        if (i && (length - i) % 3u == 0u) formatted[count++] = ',';
        formatted[count++] = digits[i];
    }
    formatted[count] = '\0';
    const uint8_t x = DISPLAY_COLUMNS - 1u - count;
    score_text(SCORE_TEXT_LEFT, row, x > 6u ? "PIXELS" : "PX", 6u, slice);
    score_text(x, row, formatted, count, slice);
}

static void score_name_lines(const Credit *credit, char lines[2][SCORE_NAME_WIDTH + 1u]) {
    memset(lines, 0, 2u * sizeof(*lines));
    if (credit->name_length) {
        const char *name = (const char *)credit->identity;
        const uint8_t split = score_name_break(name, credit->name_length);
        memcpy(lines[0], name, split);
        strcpy(lines[1], name + split);
    } else {
        memcpy(lines[0], "0X", 2u);
        memcpy(lines[1], "..", 2u);
        wallet_hex(credit, lines[0] + 2u, 0u, 4u);
        wallet_hex(credit, lines[1] + 2u, 4u, 8u);
    }
}

static uint8_t score_wrap_tile(uint8_t rank) {
    return sizeof(score_tiles) / DISPLAY_TILE_BYTES + rank * SCORE_NAME_WIDTH;
}

static uint8_t score_name_wraps(uint8_t rank) {
    return score_card_rows[rank + 1u] - score_card_rows[rank] == SCORE_CARD_FIXED_ROWS + 3u;
}

static void score_identity(uint8_t row, uint8_t rank, uint8_t part) {
    if (part == 1u && score_name_wraps(rank)) {
        uint8_t *tiles = window_tiles + (uint16_t)row * DISPLAY_MAP_STRIDE + SCORE_TEXT_LEFT;
        uint8_t tile = score_wrap_tile(rank);
        for (uint8_t i = 0u; i < SCORE_NAME_WIDTH; ++i) tiles[i] = tile++;
        return;
    }

    Credit credit;
    char lines[2][SCORE_NAME_WIDTH + 1u];
    read_credit(rank, &credit);
    score_name_lines(&credit, lines);
    score_text(SCORE_TEXT_LEFT, row, lines[part == 2u], SCORE_NAME_WIDTH, part);
}

static void score_row(uint8_t row, uint8_t content_row) {
    const uint16_t offset = (uint16_t)row * DISPLAY_MAP_STRIDE;
    memset(window_tiles + offset, SCORE_GRID_TILE, DISPLAY_MAP_STRIDE);
    memset(window_attributes + offset, SCORE_GRID_PALETTE, DISPLAY_MAP_STRIDE);
    /* The header enters below the viewport, above the fixed exit prompt. */
    if (content_row < SCORE_ENTRY_ROWS) return;
    content_row -= SCORE_ENTRY_ROWS;
    if (content_row < SCORE_HEADER_ROWS) {
        score_frame_row(row, SCORE_HEADER_PALETTE, SCORE_BLANK_TILE, SCORE_BLANK_TILE);
        score_text(SCORE_TEXT_LEFT, row, "BASEPAINT TOP 10", 16u, content_row);
        score_swatch(17u, row, SCORE_CHIP_ONE_TOP + content_row);
        score_swatch(18u, row, SCORE_CHIP_TWO_TOP + content_row);
        return;
    }
    if (content_row >= score_card_rows[CREDITS_SCORE_COUNT]) return;

    uint8_t rank = 0u;
    while (content_row >= score_card_rows[rank + 1u]) ++rank;
    const uint8_t card_row = content_row - score_card_rows[rank];
    const uint8_t total_start = score_card_rows[rank + 1u] - score_card_rows[rank] - SCORE_TOTAL_ROWS - SCORE_GAP_ROWS;
    if (card_row < SCORE_RANK_ROWS) {
        char badge[4] = "#";
        score_frame_row(row, SCORE_RANK_PALETTE, card_row ? SCORE_SIDE_TILE : SCORE_TOP_CORNER, SCORE_BLANK_TILE);
        uitoa(rank + 1u, badge + 1u, 10);
        score_text(SCORE_TEXT_LEFT, row, badge, 3u, card_row);
    } else if (card_row < total_start) {
        score_frame_row(row, SCORE_CARD_PALETTE, SCORE_SIDE_TILE, SCORE_BLANK_TILE);
        score_identity(row, rank, card_row - SCORE_RANK_ROWS);
    } else if (card_row < total_start + SCORE_TOTAL_ROWS) {
        Credit credit;
        const uint8_t slice = card_row - total_start;
        score_frame_row(row, SCORE_TOTAL_PALETTE, slice ? SCORE_BOTTOM_CORNER : SCORE_SIDE_TILE, SCORE_BLANK_TILE);
        read_credit(rank, &credit);
        score_total(row, credit.pixels, slice);
    }
}

static void read_score_font(uint8_t *output, const uint8_t *font, uint8_t bank) NONBANKED {
    const uint8_t previous_bank = CURRENT_BANK;
    SWITCH_ROM(bank);
    memcpy(output, font + TILE_0 * DISPLAY_TILE_BYTES, SCORE_LETTERS * DISPLAY_TILE_BYTES);
    SWITCH_ROM(previous_bank);
}

static const uint8_t *score_glyph_data(const uint8_t *letters, uint8_t glyph) {
    return glyph < SCORE_LETTERS ? letters + (uint16_t)glyph * DISPLAY_TILE_BYTES :
        credit_symbols + (uint16_t)(glyph - SCORE_LETTERS) * DISPLAY_TILE_BYTES;
}

static void score_upload_wrapped_row(uint8_t *buffer, const uint8_t *letters, uint8_t rank) {
    Credit credit;
    char lines[2][SCORE_NAME_WIDTH + 1u];
    read_credit(rank, &credit);
    score_name_lines(&credit, lines);

    /* A wrapped name shares one tile row. Its first line ends at pixel 2
     * in this row, and the second line starts at pixel 6. */
    memset(buffer, 0, SCORE_NAME_WIDTH * DISPLAY_TILE_BYTES);
    for (uint8_t i = 0u; i < SCORE_NAME_WIDTH; ++i) {
        uint8_t *tile = buffer + (uint16_t)i * DISPLAY_TILE_BYTES;
        uint8_t glyph = score_glyph(lines[0][i]);
        if (glyph != UINT8_MAX) memcpy(tile, score_glyph_data(letters, glyph) + 8u, 6u);
        glyph = score_glyph(lines[1][i]);
        if (glyph != UINT8_MAX) memcpy(tile + 12u, score_glyph_data(letters, glyph), 4u);
    }
    display_wait_vblank();
    display_copy_vram(buffer, 0x8000u + (uint16_t)score_wrap_tile(rank) * DISPLAY_TILE_BYTES,
                      SCORE_NAME_WIDTH * DISPLAY_TILE_BYTES);
}

static void score_upload_art(const uint8_t *font, uint8_t font_bank) {
    static const struct {
        uint8_t destination, source, bytes;
    } slices[] = {
        {8u, 0u, 8u}, {0u, 8u, 8u}, {0u, 4u, 12u}, {2u, 0u, 14u}
    };
    uint8_t *buffer = display_upload_buffer();

    memcpy(buffer, score_tiles, sizeof(score_tiles));
    display_wait_vblank();
    set_bkg_palette(SCORE_GRID_PALETTE, sizeof(score_palettes) / (4u * sizeof(palette_color_t)), score_palettes);
    VBK_REG = VBK_TILES;
    display_copy_vram(buffer, 0x8000u, sizeof(score_tiles));

    /* Bank 1 holds the reusable glyph slices for lines starting at pixels
     * 4 and 14, plus the eight-pixel tiles used in the fixed footer. */
    uint8_t *letters = buffer + SCORE_SLICE_BYTES;
    read_score_font(letters, font, font_bank);
    for (uint8_t slice = SCORE_TEXT_TOP; slice <= SCORE_FOOTER_TEXT; ++slice) {
        memset(buffer, 0, SCORE_SLICE_BYTES);
        for (uint8_t i = 0u; i < SCORE_GLYPHS; ++i) {
            const uint8_t *glyph = score_glyph_data(letters, i);
            uint8_t *out = buffer + (uint16_t)i * DISPLAY_TILE_BYTES;
            memcpy(out + slices[slice].destination, glyph + slices[slice].source, slices[slice].bytes);
        }
        display_wait_vblank();
        VBK_REG = VBK_ATTRIBUTES;
        const uint16_t destination = 0x8000u + SCORE_FONT_FIRST * DISPLAY_TILE_BYTES +
                                     (uint16_t)slice * SCORE_SLICE_BYTES;
        display_copy_vram(buffer, destination, SCORE_SLICE_BYTES);
    }
    VBK_REG = VBK_TILES;
    for (uint8_t rank = 0u; rank < CREDITS_SCORE_COUNT; ++rank) {
        if (score_name_wraps(rank)) score_upload_wrapped_row(buffer, letters, rank);
    }
}

static void score_schedule_pixel(void) {
    score_next_frame += score_frame_step;
    score_frame_error += score_frame_remainder;
    if (score_frame_error >= score_distance) {
        score_frame_error -= score_distance;
        ++score_next_frame;
    }
}

void credits_open_scores(uint8_t font_first, const uint8_t *font, uint8_t font_bank,
                         uint16_t duration) BANKED {
    credit_font = font_first;
    score_offset = 0u;
    score_last_row = DISPLAY_ROWS - 1u;
    score_card_rows[0] = SCORE_HEADER_ROWS;
    for (uint8_t rank = 0u; rank < CREDITS_SCORE_COUNT; ++rank) {
        Credit credit;
        read_credit(rank, &credit);
        const uint8_t name_rows = !credit.name_length || credit.name_length > SCORE_NAME_WIDTH ? 3u : 2u;
        score_card_rows[rank + 1u] = score_card_rows[rank] + SCORE_CARD_FIXED_ROWS + name_rows;
    }
    const uint16_t height = (uint16_t)(SCORE_ENTRY_ROWS + score_card_rows[CREDITS_SCORE_COUNT]) * 8u;
    score_distance = height - SCORE_FOOTER_Y;
    const uint16_t scroll_frames = duration - SCORE_END_HOLD;
    score_frame_step = scroll_frames / score_distance;
    score_frame_remainder = scroll_frames % score_distance;
    /* Carry the fractional interval forward so each pixel has a deadline
     * without having to multiply or divide inside the display update. */
    score_frame_error = score_distance - 1u;
    score_next_frame = 0u;
    score_schedule_pixel();

    score_upload_art(font, font_bank);
    display_prepare_window(SCORE_GRID_TILE, SCORE_GRID_PALETTE);
    for (uint8_t row = 0u; row < DISPLAY_ROWS; ++row) {
        score_row(row, row);
    }
    display_present_gallery();
    display_prepare_window(SCORE_BLANK_TILE, SCORE_GRID_PALETTE);
    score_text(SCORE_TEXT_LEFT, 0u, "ANY BUTTON TO EXIT", 18u, SCORE_FOOTER_TEXT);
    display_present_window();
    move_win(7u, SCORE_FOOTER_Y);
}

void credits_scroll_scores(uint16_t elapsed) BANKED {
    const uint16_t offset = score_offset + 1u;
    if (offset > score_distance || elapsed < score_next_frame) return;

    /* A slow frame can delay a pixel, but it cannot skip one. Keep an
     * extra row ready as the 32-row background map wraps. */
    const uint8_t last = (uint8_t)(offset >> 3u) + DISPLAY_ROWS - 1u;
    const uint8_t new_row = last > score_last_row;
    if (new_row) score_row(0u, last);
    const uint8_t line = LY_REG;
    if (line < 144u || line >= 152u) wait_vbl_done();
    if (new_row) {
        const uint16_t destination = SCORE_BG_MAP + (uint16_t)(last % SCORE_MAP_ROWS) * DISPLAY_MAP_STRIDE;
        VBK_REG = VBK_ATTRIBUTES;
        display_copy_vram(window_attributes, destination, DISPLAY_MAP_STRIDE);
        VBK_REG = VBK_TILES;
        display_copy_vram(window_tiles, destination, DISPLAY_MAP_STRIDE);
        score_last_row = last;
    }
    move_bkg(0u, (uint8_t)offset);
    score_offset = offset;
    score_schedule_pixel();
}
#endif
#endif
