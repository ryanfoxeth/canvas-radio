#include <gb/cgb.h>
#include <gb/gb.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

#include "basepaint_subjects.h"
#include "canvases.h"
#include "detail.h"
#include "display.h"
#include "font.h"
#include "info.h"
#include "music.h"
#include "navigation.h"
#include "title.h"

#ifdef CANVAS_HAS_GALLERY_TITLE
#include "gallery_title.h"
#endif

#define ART_INSET 5u
#define SIDEBAR_X 16
#define SIDEBAR_START_PX (SIDEBAR_X * 8u + ART_INSET)
#define SIDEBAR_WIDTH_PX (DISPLAY_COLUMNS * 8u - SIDEBAR_START_PX)
#define DAY_TILE_START 96u
#define DAY_TILE_COUNT 4u
#define DAY_GLYPH_ROWS 6u
#define DAY_GLYPH_STEP 5u
#define UI_PALETTE 7
#define UI_ATTRIBUTES (0x08 | UI_PALETTE)
#define SWATCH_ROWS 8u
#define SWATCH_STEP 12u
#define SWATCH_TOP 34u
#define SWATCH_COLUMN_STEP 9u
#define SWATCH_MAX 24u
#define WINDOW_STEPS 7
#define DIRECTION_REPEAT_DELAY 18u
#define DIRECTION_REPEAT_PERIOD 5u
#define RETURN_TITLE_CHORD (J_START | J_SELECT)
#ifdef CANVAS_HAS_GALLERY_TITLE
#define TITLE_FIRST_ROW 1u
#else
#define TITLE_FIRST_ROW 0u
#endif

enum {
    OVERLAY_NONE,
    OVERLAY_INFO,
    OVERLAY_DAY,
    OVERLAY_PLAYLIST,
    OVERLAY_BROWSER,
    OVERLAY_SUBJECTS
};

enum {
    GALLERY_DEFAULT,
    GALLERY_TITLE,
    GALLERY_FULL,
    GALLERY_HIDDEN
};

CanvasIndex gallery_index;
uint8_t gallery_mode;
uint8_t slideshow_active;
uint8_t info_active;
uint8_t info_page;
uint8_t overlay;
uint8_t detail_active;
uint8_t title_active = 1u;
uint8_t music_enabled = 1u;
uint8_t playlist_mode;
CanvasIndex queued_canvas;
uint32_t day_value;
CanvasIndex day_choice;
uint8_t gallery_subject = CANVAS_SUBJECT_UNKNOWN;
CanvasIndex gallery_scope_count = CANVAS_COUNT;

static uint8_t browser_choice;
static uint8_t subject_choice;
static uint8_t day_direction;
static uint8_t day_hold;
static uint8_t day_repeat;
static uint8_t filter_pending;
static uint8_t filter_target;
static uint8_t playlist_choice;
uint8_t playlist_length;
static uint8_t playlist_length_choice;
static uint8_t playlist_subject;
static uint16_t playlist_peers;
static uint8_t playlist_similar_count;
static CanvasIndex jump_target = CANVAS_COUNT;
static uint8_t start_playlist_on_close;
static uint8_t window_step;
static uint8_t cover_gallery;
static uint8_t rendered_mode = GALLERY_HIDDEN;
static uint8_t frame_mode = GALLERY_HIDDEN;
static CanvasIndex shuffle_order[CANVAS_COUNT];
static CanvasIndex shuffle_position;
static uint16_t shuffle_rng = 0x76b9u;
static CanvasIndex similar_anchor;
static uint8_t similar_position;
static uint8_t alternate_choices[(CANVAS_COUNT + 7u) / 8u];

static const char *const browser_subject_names[] = BASEPAINT_SUBJECT_NAMES;
#define BROWSER_SUBJECT_COUNT (sizeof(browser_subject_names) / sizeof(browser_subject_names[0]))
static uint8_t browser_subject_ids[BROWSER_SUBJECT_COUNT];
static CanvasIndex browser_subject_counts[BROWSER_SUBJECT_COUNT];

static const uint16_t playlist_lengths[] = {4u, 8u, 16u, 32u, 64u, 128u, 256u};
#define PLAYLIST_LENGTH_COUNT (sizeof(playlist_lengths) / sizeof(playlist_lengths[0]))

static const palette_color_t ui_palette[] = {
    GALLERY_BACKDROP, RGB(29, 30, 30), RGB(6, 11, 15), RGB(14, 29, 22)
};

/* The Game Boy window register is seven pixels ahead of the visible edge. */
static const uint8_t window_x[] = {167, 155, 135, 109, 79, 49, 23, 7};

static const uint8_t day_glyphs[10][DAY_GLYPH_ROWS] = {
    {6, 9, 9, 9, 9, 6}, {2, 6, 2, 2, 2, 7}, {6, 9, 1, 2, 4, 15},
    {14, 1, 6, 1, 9, 6}, {2, 6, 10, 15, 2, 2}, {15, 8, 14, 1, 9, 6},
    {6, 8, 14, 9, 9, 6}, {15, 1, 2, 4, 4, 4}, {6, 9, 6, 9, 9, 6},
    {6, 9, 9, 7, 1, 6},
};

#define SOLID_TILE(a, b) a, b, a, b, a, b, a, b, a, b, a, b, a, b, a, b
static const uint8_t swatch_tiles[] = {
    SOLID_TILE(0xff, 0), SOLID_TILE(0, 0xff), SOLID_TILE(0xff, 0xff)
};
#undef SOLID_TILE

static void draw_day(uint16_t day) {
    static const uint8_t day_tiles[DAY_TILE_COUNT] = {
        DAY_TILE_START, DAY_TILE_START + 1, DAY_TILE_START + 2, DAY_TILE_START + 3
    };
    uint8_t pixels[DAY_TILE_COUNT * 16] = {0};
    uint8_t digits[5];
    uint8_t count = 0;
    uint8_t left;
    uint8_t row;

    do {
        digits[count++] = day % 10;
        day /= 10;
    } while (day);

    left = (SIDEBAR_WIDTH_PX + 1u - count * DAY_GLYPH_STEP) / 2u;
    for (row = 0; row < DAY_GLYPH_ROWS; ++row) {
        uint8_t column = left;
        uint8_t digit = count;
        while (digit) {
            const uint8_t glyph = day_glyphs[digits[--digit]][row];
            uint8_t bit;
            for (bit = 0; bit < 4; ++bit) {
                const uint8_t x = column + bit;
                if (glyph & (8u >> bit)) {
                    pixels[(x / 8u) * 16u + (row + 1u) * 2u] |= 0x80u >> (x % 8u);
                }
            }
            column += DAY_GLYPH_STEP;
        }
    }

    VBK_REG = VBK_ATTRIBUTES;
    set_bkg_data(DAY_TILE_START, DAY_TILE_COUNT, pixels);
    VBK_REG = VBK_TILES;
    set_bkg_tiles(SIDEBAR_X, 2, DAY_TILE_COUNT, 1, day_tiles);
}

static void place_swatch(uint8_t sprite, uint8_t color, uint8_t x, uint8_t y) {
    set_sprite_tile(sprite, color % 3);
    set_sprite_prop(sprite, color / 3);
    move_sprite(sprite, x + 8, y + 16);
}

static void draw_swatches(const CanvasInfo *info) {
    palette_color_t colors[8 * 4] = {0};
    const uint8_t count = info->palette_count < SWATCH_MAX ? info->palette_count : SWATCH_MAX;
    const uint8_t columns = (count + SWATCH_ROWS - 1u) / SWATCH_ROWS;
    const uint8_t width = columns <= 1 ? 16u : 8u + (columns - 1u) * SWATCH_COLUMN_STEP;
    const uint8_t start_x = SIDEBAR_START_PX + (SIDEBAR_WIDTH_PX + 1u - width) / 2u;
    uint8_t sprite = 0;
    uint8_t i;

    for (i = 0; i < count; ++i) {
        colors[(i / 3) * 4 + (i % 3) + 1] = info->palette[i];
    }
    if (count) set_sprite_palette(0, (count + 2) / 3, colors);

    for (i = 0; i < count; ++i) {
        const uint8_t y = SWATCH_TOP + (i % SWATCH_ROWS) * SWATCH_STEP;
        if (columns == 1) {
            place_swatch(sprite++, i, start_x, y);
            place_swatch(sprite++, i, start_x + 8u, y);
        } else {
            const uint8_t x = start_x + (i / SWATCH_ROWS) * SWATCH_COLUMN_STEP;
            place_swatch(sprite++, i, x, y);
        }
    }
    while (sprite < SWATCH_MAX) hide_sprite(sprite++);
}

static void prepare_gallery_map(uint8_t mode) {
    if (frame_mode == mode) return;

    display_prepare_window(TILE_BLANK, UI_ATTRIBUTES);
    if (mode == GALLERY_DEFAULT
#ifndef CANVAS_HAS_GALLERY_TITLE
        || mode == GALLERY_TITLE
#endif
    ) {
        const uint8_t top = mode == GALLERY_DEFAULT ? 1u : 2u;
        uint8_t *tiles = window_tiles + (uint16_t)top * DISPLAY_MAP_STRIDE;
        uint8_t *attributes = window_attributes + (uint16_t)top * DISPLAY_MAP_STRIDE;
        uint8_t tile = 0u;

        for (uint8_t row = 0u; row < SIDEBAR_X; ++row) {
            for (uint8_t column = 0u; column < SIDEBAR_X; ++column) tiles[column] = tile++;
            memset(attributes, 0, SIDEBAR_X);
            tiles += DISPLAY_MAP_STRIDE;
            attributes += DISPLAY_MAP_STRIDE;
        }
    }
    display_present_gallery();
    frame_mode = mode;
}

static void init_gallery_frame(void) {
    frame_mode = UINT8_MAX;
    LCDC_REG |= LCDCF_WIN9C00;
    LCDC_REG &= (uint8_t)~(LCDCF_BG9C00 | LCDCF_BG8000);
    VBK_REG = VBK_ATTRIBUTES;
    set_bkg_data(0, UI_TILE_COUNT, ui_tiles);
    VBK_REG = VBK_TILES;
    display_wait_vblank();
    set_bkg_palette(UI_PALETTE, 1, ui_palette);
    set_sprite_data(0, sizeof(swatch_tiles) / 16, swatch_tiles);
    /* The blank map edge wraps onto the screen as the left margin. */
    move_bkg(256u - ART_INSET, 0);
}

static void gallery_brightness(CanvasIndex index, uint8_t mode, uint8_t brightness) {
#ifdef CANVAS_HAS_GALLERY_TITLE
    if (mode == GALLERY_TITLE) {
        gallery_title_brightness(brightness);
        return;
    }
#else
    (void)mode;
#endif
    canvas_set_art_brightness(index, brightness);
}

static void hide_gallery_canvas(void) {
    if (rendered_mode == GALLERY_FULL) {
        detail_close();
        info_restore_type();
    } else if (rendered_mode != GALLERY_HIDDEN) {
        gallery_brightness(gallery_index, rendered_mode, CANVAS_ART_DIM);
        wait_vbl_done();
        gallery_brightness(gallery_index, rendered_mode, CANVAS_ART_HIDDEN);
    }
    rendered_mode = GALLERY_HIDDEN;
}

static void show_canvas(CanvasIndex index) {
    if (gallery_mode == GALLERY_FULL) {
        if (rendered_mode != GALLERY_FULL) {
            hide_gallery_canvas();
            HIDE_SPRITES;
            prepare_gallery_map(GALLERY_HIDDEN);
        }
        detail_show_fit(index);
    } else {
        hide_gallery_canvas();
        prepare_gallery_map(gallery_mode);
        if (gallery_mode == GALLERY_TITLE) {
#ifdef CANVAS_HAS_GALLERY_TITLE
            gallery_title_load(index);
#else
            canvas_load_art_at_row(index, 2u);
#endif
            info_draw_gallery_title(canvas_get_info(index)->title, TITLE_FIRST_ROW);
        } else {
            canvas_load_art(index);
        }
        const CanvasInfo *info = canvas_get_info(index);
        draw_day(info->day);
        display_wait_vblank();
        draw_swatches(info);
        SHOW_SPRITES;
        gallery_brightness(index, gallery_mode, CANVAS_ART_DIM);
        wait_vbl_done();
        gallery_brightness(index, gallery_mode, CANVAS_ART_FULL);
    }
    gallery_index = index;
    rendered_mode = gallery_mode;
}

static CanvasIndex next_index(CanvasIndex index) {
    ++index;
    return index == CANVAS_COUNT ? 0u : index;
}

static uint8_t in_gallery_scope(CanvasIndex index) {
    return index < CANVAS_COUNT &&
           (gallery_subject == CANVAS_SUBJECT_UNKNOWN || canvas_subject(index) == gallery_subject);
}

static CanvasIndex next_visible(uint8_t backward) {
    CanvasIndex index = gallery_index;

    do {
        index = backward ? (index == 0 ? CANVAS_COUNT - 1u : index - 1u) : next_index(index);
    } while (index != gallery_index && !in_gallery_scope(index));
    return index;
}

static CanvasIndex next_in_subject(uint8_t subject) {
    if (subject == CANVAS_SUBJECT_UNKNOWN) return CANVAS_COUNT;
    for (CanvasIndex index = next_index(gallery_index); index != gallery_index; index = next_index(index)) {
        if (canvas_subject(index) == subject) return index;
    }
    return CANVAS_COUNT;
}

static uint8_t browser_subject_index(uint8_t subject) {
    if (subject != CANVAS_SUBJECT_UNKNOWN) {
        for (uint8_t i = 0; i < BROWSER_SUBJECT_COUNT; ++i) {
            if (browser_subject_ids[i] == subject) return i;
        }
    }
    return UINT8_MAX;
}

static void init_browser_subjects(void) {
    memset(browser_subject_counts, 0, sizeof(browser_subject_counts));
    for (uint8_t i = 0; i < BROWSER_SUBJECT_COUNT; ++i) {
        browser_subject_ids[i] = CANVAS_SUBJECT_UNKNOWN;
#if CANVAS_SUBJECT_COUNT > 0u
        for (uint8_t subject = 0; subject < CANVAS_SUBJECT_COUNT; ++subject) {
            if (!strcmp(browser_subject_names[i], canvas_subject_name(subject))) {
                browser_subject_ids[i] = subject;
                break;
            }
        }
#endif
    }
    for (CanvasIndex i = 0; i < CANVAS_COUNT; ++i) {
        const uint8_t index = browser_subject_index(canvas_subject(i));
        if (index != UINT8_MAX) ++browser_subject_counts[index];
    }
}

static CanvasIndex count_subject(uint8_t subject) {
    const uint8_t index_in_browser = browser_subject_index(subject);
    CanvasIndex count = 0u;

    if (index_in_browser != UINT8_MAX) return browser_subject_counts[index_in_browser];
    if (subject == CANVAS_SUBJECT_UNKNOWN) return count;
    for (CanvasIndex index = 0; index < CANVAS_COUNT; ++index) {
        if (canvas_subject(index) == subject) ++count;
    }
    return count;
}

static uint8_t count_visible_similar(CanvasIndex index) {
    const uint8_t total = canvas_similar_count(index);
    uint8_t count = 0u;

    if (gallery_subject == CANVAS_SUBJECT_UNKNOWN) return total;
    for (uint8_t rank = 0; rank < total; ++rank) {
        if (in_gallery_scope(canvas_similar_at(index, rank))) ++count;
    }
    return count;
}

static CanvasIndex draw_random_index(CanvasIndex count) {
    const uint16_t low_bit = shuffle_rng & 1u;
    shuffle_rng >>= 1;
    if (low_bit) shuffle_rng ^= 0xb400u;
    return shuffle_rng % count;
}

static void reset_shuffle(uint8_t anchor_current) {
    const CanvasIndex start = anchor_current != 0u;
    CanvasIndex length = start;

    if (anchor_current) shuffle_order[0] = gallery_index;
    for (CanvasIndex index = 0; index < CANVAS_COUNT; ++index) {
        if (in_gallery_scope(index) && (!anchor_current || index != gallery_index)) {
            shuffle_order[length++] = index;
        }
    }
    for (CanvasIndex i = length; i > start + 1u;) {
        const CanvasIndex other = start + draw_random_index(i - start);
        --i;
        const CanvasIndex saved = shuffle_order[i];
        shuffle_order[i] = shuffle_order[other];
        shuffle_order[other] = saved;
    }
    if (!anchor_current && length > 1u && shuffle_order[0] == gallery_index) {
        const CanvasIndex other = 1u + draw_random_index(length - 1u);
        shuffle_order[0] = shuffle_order[other];
        shuffle_order[other] = gallery_index;
    }
    shuffle_position = start;
}

static void stop_playlist(void) {
    slideshow_active = 0;
    music_queue_cancel();
}

static uint8_t selected_track(CanvasIndex index, const CanvasInfo *info) {
    const uint8_t mask = 1u << (index & 7u);
    return (alternate_choices[index / 8u] & mask) ? info->alternate_track : MUSIC_TRACK_GENERATED;
}

static void play_canvas_music(CanvasIndex index) {
    const CanvasInfo *info = canvas_get_info(index);
    music_play_track(&info->music, selected_track(index, info));
}

static void anchor_playlist(void) {
    if (playlist_mode == NAVIGATION_SHUFFLE) {
        reset_shuffle(1);
    } else if (playlist_mode == NAVIGATION_SIMILAR) {
        similar_anchor = gallery_index;
        similar_position = 0;
    }
}

static CanvasIndex next_visible_similar(void) {
    const uint8_t total = canvas_similar_count(similar_anchor);

    for (uint8_t tried = 0; tried < total; ++tried) {
        const CanvasIndex index = canvas_similar_at(similar_anchor, similar_position++);
        if (similar_position == total) similar_position = 0;
        if (in_gallery_scope(index)) return index;
    }
    return CANVAS_COUNT;
}

static void queue_next_canvas(void) {
    CanvasIndex index;
    const CanvasInfo *info;

    if (!slideshow_active) return;
    if (playlist_mode == NAVIGATION_SHUFFLE) {
        if (gallery_scope_count <= 1u) return;
        if (shuffle_position == gallery_scope_count) reset_shuffle(0);
        index = shuffle_order[shuffle_position++];
    } else if (playlist_mode == NAVIGATION_SAME_SUBJECT) {
        index = next_in_subject(canvas_subject(gallery_index));
    } else if (playlist_mode == NAVIGATION_SIMILAR) {
        index = next_visible_similar();
    } else {
        index = next_visible(0);
    }
    if (index == CANVAS_COUNT) {
        stop_playlist();
        return;
    }
    if (index == gallery_index) return;
    queued_canvas = index;
    info = canvas_get_info(index);
    music_queue_track(&info->music, selected_track(index, info), playlist_lengths[playlist_length]);
}

static void apply_music_transition(void) {
    if (!music_take_transition()) return;
    show_canvas(queued_canvas);
    queue_next_canvas();
}

static void browse_to(CanvasIndex index) {
    play_canvas_music(index);
    show_canvas(index);
    if (slideshow_active) anchor_playlist();
    queue_next_canvas();
}

static void draw_info_page(uint8_t page) {
    const CanvasInfo *info = canvas_get_info(gallery_index);
    info_page = page;
    info_draw(info, canvas_get_thumbnail_attributes(gallery_index), info_page,
              selected_track(gallery_index, info));
}

static void start_gallery(void) {
    title_leave();
    init_gallery_frame();
    info_restore_type();
    init_browser_subjects();
    music_set_enabled(music_enabled);
    play_canvas_music(0u);
    canvas_set_art_brightness(0u, CANVAS_ART_HIDDEN);
    show_canvas(0u);
    display_wait_vblank();
    HIDE_WIN;
    move_win(window_x[0], 0u);
    if (gallery_mode != GALLERY_FULL) {
        SHOW_SPRITES;
        draw_info_page(INFO_ART);
    }
    title_active = 0u;
}

static void return_to_title(void) {
    music_stop();
    music_queue_pause(0u);
    slideshow_active = 0u;
    queued_canvas = CANVAS_COUNT;

    if (detail_active || rendered_mode == GALLERY_FULL) detail_close();
    detail_active = 0u;
    rendered_mode = GALLERY_HIDDEN;
    overlay = OVERLAY_NONE;
    info_active = 0u;
    info_page = INFO_ART;
    window_step = 0u;
    cover_gallery = 0u;
    jump_target = CANVAS_COUNT;
    filter_pending = 0u;
    start_playlist_on_close = 0u;
    gallery_index = 0u;
    gallery_subject = CANVAS_SUBJECT_UNKNOWN;
    gallery_scope_count = CANVAS_COUNT;

    display_wait_vblank();
    HIDE_SPRITES;
    title_leave();

    /* Clear the old background behind the curtain, including the rows
     * exposed by the title drop. Keep the LCD running throughout. */
    const uint16_t map_bytes = DISPLAY_MAP_STRIDE * DISPLAY_MAP_STRIDE;
    uint8_t *const blank = display_upload_buffer();
    memset(blank, 0, map_bytes);
    display_wait_vblank();
    VBK_REG = VBK_TILES;
    display_copy_vram(blank, 0x9800u, map_bytes);
    display_copy_vram(blank, 0x8000u, DISPLAY_TILE_BYTES);
    memset(blank, UI_ATTRIBUTES, map_bytes);
    display_wait_vblank();
    VBK_REG = VBK_ATTRIBUTES;
    display_copy_vram(blank, 0x9800u, map_bytes);
    VBK_REG = VBK_TILES;

    title_open(playlist_lengths, PLAYLIST_LENGTH_COUNT);
    title_active = 1u;
}

static void toggle_tune(void) {
    const CanvasInfo *info = canvas_get_info(gallery_index);

    if (info->alternate_track == MUSIC_TRACK_GENERATED) return;
    alternate_choices[gallery_index / 8u] ^= 1u << (gallery_index & 7u);
    music_audition_track(&info->music, selected_track(gallery_index, info));
    draw_info_page(INFO_SOUND);
}

static void move_info_page(uint8_t pressed) {
    if ((pressed & J_LEFT) && info_page > INFO_ART) {
        draw_info_page(info_page - 1);
    } else if ((pressed & (J_RIGHT | J_DOWN)) && info_page + 1 < INFO_PAGE_COUNT) {
        draw_info_page(info_page + 1);
    }
}

static void draw_day_picker(void) {
    const uint16_t previous = day_choice > 0u ? canvas_get_info(day_choice - 1u)->day : 0u;
    const uint16_t next = day_choice + 1u < CANVAS_COUNT ? canvas_get_info(day_choice + 1u)->day : 0u;

    navigation_draw_day(day_value, previous, next);
}

static void draw_browser(void) {
    const char *subject = gallery_subject == CANVAS_SUBJECT_UNKNOWN ? NULL : canvas_subject_name(gallery_subject);

    navigation_draw_browser(browser_choice, subject, gallery_scope_count);
    navigation_restore_subject_palette();
}

static void draw_subject_picker(void) {
    navigation_draw_subjects(subject_choice, browser_subject_index(gallery_subject),
                             browser_subject_names, browser_subject_counts, BROWSER_SUBJECT_COUNT);
}

static void return_to_browser(void) {
    overlay = OVERLAY_BROWSER;
    draw_browser();
}

static void draw_playlist_picker(void) {
    navigation_draw_playlist(playlist_choice, canvas_subject_name(playlist_subject),
                             playlist_peers, playlist_similar_count, slideshow_active,
                             playlist_lengths[playlist_length_choice]);
}

static void open_overlay(uint8_t target) {
    /* Honor a downbeat that landed just before the overlay paused the queue. */
    music_queue_pause(1);
    apply_music_transition();
    cover_gallery = gallery_mode != GALLERY_DEFAULT;
    if (cover_gallery) {
        hide_gallery_canvas();
        HIDE_SPRITES;
        prepare_gallery_map(GALLERY_HIDDEN);
    }
    overlay = target;
    info_active = target == OVERLAY_INFO;

    if (target == OVERLAY_INFO) {
        if (cover_gallery) canvas_load_thumbnail(gallery_index);
        draw_info_page(INFO_ART);
    } else if (target == OVERLAY_BROWSER) {
        browser_choice = NAVIGATION_BROWSER_DAY;
        draw_browser();
    } else {
        CanvasIndex subject_count;
        playlist_choice = playlist_mode;
        playlist_length_choice = playlist_length;
        playlist_subject = canvas_subject(gallery_index);
        subject_count = count_subject(playlist_subject);
        playlist_peers = subject_count ? subject_count - 1u : 0u;
        playlist_similar_count = count_visible_similar(gallery_index);
        draw_playlist_picker();
    }
    if (cover_gallery) {
        display_wait_vblank();
        move_win(window_x[WINDOW_STEPS], 0u);
        SHOW_WIN;
        window_step = WINDOW_STEPS;
        if (target == OVERLAY_INFO) canvas_set_art_brightness(gallery_index, CANVAS_ART_FULL);
    }
}

static void close_overlay(void) {
    if (overlay == OVERLAY_SUBJECTS) draw_browser();
    overlay = OVERLAY_NONE;
    info_active = 0;
}

static void choose_gallery_scope(uint8_t subject) {
    filter_target = subject;
    filter_pending = 1;
    close_overlay();
}

static void update_browser(uint8_t pressed) {
    if (pressed & (J_B | J_START)) {
        close_overlay();
    } else if (pressed & J_A) {
        if (browser_choice == NAVIGATION_BROWSER_DAY) {
            overlay = OVERLAY_DAY;
            day_choice = gallery_index;
            day_value = canvas_get_info(day_choice)->day;
            day_direction = 0u;
            day_hold = 0u;
            day_repeat = 0u;
            draw_day_picker();
        } else if (browser_choice == NAVIGATION_BROWSER_SUBJECT) {
            const uint8_t choice = browser_subject_index(canvas_subject(gallery_index));
            subject_choice = choice == UINT8_MAX ? 0u : choice;
            overlay = OVERLAY_SUBJECTS;
            draw_subject_picker();
        } else {
            choose_gallery_scope(CANVAS_SUBJECT_UNKNOWN);
        }
    } else if (pressed & (J_UP | J_DOWN)) {
        browser_choice = (browser_choice + ((pressed & J_UP) ? NAVIGATION_BROWSER_CHOICES - 1u : 1u)) %
                         NAVIGATION_BROWSER_CHOICES;
        draw_browser();
    }
}

static void update_subject_picker(uint8_t pressed) {
    if (pressed & J_START) {
        close_overlay();
    } else if (pressed & J_B) {
        return_to_browser();
    } else if (pressed & J_A) {
        if (browser_subject_counts[subject_choice]) choose_gallery_scope(browser_subject_ids[subject_choice]);
    } else if (pressed & (J_UP | J_DOWN | J_LEFT | J_RIGHT)) {
        subject_choice = (subject_choice +
                         ((pressed & (J_UP | J_LEFT)) ? BROWSER_SUBJECT_COUNT - 1u : 1u)) % BROWSER_SUBJECT_COUNT;
        draw_subject_picker();
    }
}

static void move_day_picker(uint8_t direction) {
    CanvasIndex next;
    uint8_t stride = 1u;

    if (direction != J_LEFT && direction != J_RIGHT) {
        day_direction = 0u;
        return;
    }
    if (direction != day_direction) {
        day_direction = direction;
        day_hold = 0u;
        day_repeat = 18u;
    } else {
        if (day_hold != UINT8_MAX) ++day_hold;
        if (--day_repeat) return;
        if (day_hold < 36u) {
            day_repeat = 7u;
        } else if (day_hold < 72u) {
            day_repeat = 4u;
        } else if (day_hold < 120u) {
            day_repeat = 3u;
            stride = 2u;
        } else {
            day_repeat = 2u;
            stride = day_hold < 180u ? 4u : 8u;
        }
    }

    if (direction == J_LEFT) {
        next = day_choice >= stride ? day_choice - stride : 0u;
    } else {
        const CanvasIndex room = CANVAS_COUNT - 1u - day_choice;
        next = day_choice + (room < stride ? room : stride);
    }
    if (next != day_choice) {
        day_choice = next;
        day_value = canvas_get_info(next)->day;
        draw_day_picker();
    }
}

static void update_day_picker(uint8_t pressed, uint8_t buttons) {
    if (pressed & J_START) {
        close_overlay();
    } else if (pressed & J_B) {
        return_to_browser();
    } else if (pressed & J_A) {
        if (day_choice != gallery_index) jump_target = day_choice;
        close_overlay();
    } else {
        move_day_picker(buttons & (J_LEFT | J_RIGHT));
    }
}

static void update_playlist_picker(uint8_t pressed) {
    if (pressed & J_B) {
        close_overlay();
    } else if (pressed & J_A) {
        if (playlist_choice == NAVIGATION_SAME_SUBJECT && !playlist_peers) return;
        if (playlist_choice == NAVIGATION_SIMILAR && !playlist_similar_count) return;
        start_playlist_on_close = 1;
        close_overlay();
    } else if (pressed & (J_UP | J_DOWN)) {
        playlist_choice = (playlist_choice + ((pressed & J_UP) ? NAVIGATION_PLAYLIST_MODES - 1u : 1u)) %
                          NAVIGATION_PLAYLIST_MODES;
        draw_playlist_picker();
    } else if (pressed & (J_LEFT | J_RIGHT)) {
        playlist_length_choice = (playlist_length_choice +
                                  ((pressed & J_LEFT) ? PLAYLIST_LENGTH_COUNT - 1u : 1u)) %
                                  PLAYLIST_LENGTH_COUNT;
        draw_playlist_picker();
    }
}

static void apply_gallery_scope(uint8_t subject) {
    CanvasIndex count;

    if (subject == gallery_subject) return;
    count = subject == CANVAS_SUBJECT_UNKNOWN ? CANVAS_COUNT : count_subject(subject);
    if (!count) return;
    gallery_subject = subject;
    gallery_scope_count = count;
    if (!in_gallery_scope(gallery_index)) {
        CanvasIndex first = 0;
        while (!in_gallery_scope(first)) ++first;
        browse_to(first);
    } else if (slideshow_active) {
        music_queue_cancel();
        anchor_playlist();
        queue_next_canvas();
    }
}

static void finish_overlay(void) {
    if (jump_target != CANVAS_COUNT) {
        if (!in_gallery_scope(jump_target)) {
            gallery_subject = CANVAS_SUBJECT_UNKNOWN;
            gallery_scope_count = CANVAS_COUNT;
        }
        browse_to(jump_target);
        jump_target = CANVAS_COUNT;
    } else if (filter_pending) {
        filter_pending = 0;
        apply_gallery_scope(filter_target);
    } else if (start_playlist_on_close) {
        start_playlist_on_close = 0;
        playlist_mode = playlist_choice;
        playlist_length = playlist_length_choice;
        slideshow_active = 1;
        play_canvas_music(gallery_index);
        if (playlist_mode == NAVIGATION_SHUFFLE) {
            shuffle_rng ^= (uint16_t)DIV_REG << 8;
            shuffle_rng |= 1u;
        }
        anchor_playlist();
        queue_next_canvas();
    }
    if (rendered_mode != gallery_mode) show_canvas(gallery_index);
    music_queue_pause(0);
}

static void animate_overlay(void) {
    if (cover_gallery && !overlay) {
        display_wait_vblank();
        HIDE_WIN;
        window_step = 0u;
        cover_gallery = 0u;
        canvas_set_art_brightness(gallery_index, CANVAS_ART_HIDDEN);
        finish_overlay();
    } else if (overlay && window_step < WINDOW_STEPS) {
        if (window_step == 0) {
            HIDE_SPRITES;
            SHOW_WIN;
        }
        move_win(window_x[++window_step], 0);
    } else if (!overlay && window_step) {
        move_win(window_x[--window_step], 0);
        if (window_step == 0) {
            HIDE_WIN;
            SHOW_SPRITES;
            finish_overlay();
        }
    }
}

static void open_detail(void) {
    music_queue_pause(1u);
    apply_music_transition();
    const uint8_t artwork_hidden = gallery_mode == GALLERY_TITLE;
    if (artwork_hidden) {
        hide_gallery_canvas();
        HIDE_SPRITES;
        prepare_gallery_map(GALLERY_HIDDEN);
    }
    detail_active = detail_open(gallery_index, artwork_hidden);
    if (!detail_active) {
        if (artwork_hidden) show_canvas(gallery_index);
        music_queue_pause(0u);
    }
}

static void update_detail(uint8_t pressed, uint8_t buttons) {
    if (pressed & J_B) {
        detail_close();
        rendered_mode = GALLERY_HIDDEN;
        if (gallery_mode != GALLERY_FULL) info_restore_type();
        show_canvas(gallery_index);
        detail_active = 0u;
        music_queue_pause(0u);
    } else if (pressed & J_A) {
        detail_zoom(1);
    } else if (pressed & J_SELECT) {
        detail_zoom(-1);
    } else {
        detail_pan(buttons);
    }
}

static void update_gallery(uint8_t pressed, uint8_t repeated) {
    const uint8_t browse = (pressed ? pressed : repeated) & (J_LEFT | J_RIGHT);

    if (browse) {
        const CanvasIndex target = next_visible(browse & J_LEFT);
        if (target != gallery_index) browse_to(target);
    } else if (pressed & J_UP) {
        if (gallery_mode == GALLERY_FULL) {
            open_overlay(OVERLAY_INFO);
        } else {
            ++gallery_mode;
            show_canvas(gallery_index);
        }
    } else if (pressed & J_SELECT) {
        open_overlay(OVERLAY_INFO);
    } else if (pressed & J_START) {
        open_overlay(OVERLAY_BROWSER);
    } else if (pressed & J_A) {
        open_overlay(OVERLAY_PLAYLIST);
    } else if ((pressed & J_B) && slideshow_active) {
        stop_playlist();
    } else if (pressed & J_DOWN) {
        open_detail();
    }
}

static uint8_t repeat_directions(uint8_t buttons, uint8_t pressed) {
    static const uint8_t directions[] = {J_UP, J_DOWN, J_LEFT, J_RIGHT};
    static uint8_t countdown[sizeof(directions)];
    uint8_t repeated = 0u;

    for (uint8_t i = 0u; i < sizeof(directions); ++i) {
        const uint8_t direction = directions[i];
        if (!(buttons & direction)) {
            countdown[i] = 0u;
        } else if (pressed & direction) {
            countdown[i] = DIRECTION_REPEAT_DELAY;
        } else if (countdown[i] && !--countdown[i]) {
            repeated |= direction;
            countdown[i] = DIRECTION_REPEAT_PERIOD;
        }
    }
    return repeated;
}

void main(void) {
    uint8_t last_buttons = 0;
    uint8_t title_chord_held = 0u;

    cpu_fast();
    DISPLAY_OFF;
    SPRITES_8x8;
    HIDE_SPRITES;
    HIDE_WIN;
    SHOW_BKG;
    music_init();
    title_open(playlist_lengths, PLAYLIST_LENGTH_COUNT);
    DISPLAY_ON;

    while (1) {
        uint8_t buttons;
        uint8_t pressed;
        uint8_t repeated;

        wait_vbl_done();
        buttons = joypad();
        pressed = buttons & ~last_buttons;
        last_buttons = buttons;
        if (!title_chord_held && (buttons & RETURN_TITLE_CHORD) == RETURN_TITLE_CHORD
#ifdef CANVAS_HAS_ATTRACT_VIDEO
            && (!title_active || (title_screen < TITLE_ATTRACT_VIDEO && !title_attract_release))
#endif
        ) {
            title_chord_held = 1u;
            return_to_title();
            continue;
        }
        if (title_chord_held) {
            /* Keep the title animation running while consuming the entire
             * chord, even if the two buttons are released separately. */
            title_chord_held = (buttons & RETURN_TITLE_CHORD) != 0u;
            buttons = pressed = 0u;
        }
        repeated = repeat_directions(buttons, pressed);

        if (title_active) {
            if (title_update(buttons, pressed, repeated, &music_enabled, &playlist_length)) start_gallery();
            continue;
        }
        if (detail_active) {
            update_detail(pressed, buttons);
            continue;
        }
        apply_music_transition();

        if (window_step == WINDOW_STEPS) {
            const uint8_t menu_pressed = pressed | repeated;
            if (overlay == OVERLAY_INFO) {
                if (pressed & J_UP) {
                    gallery_mode = GALLERY_DEFAULT;
                    close_overlay();
                } else if (pressed & (J_SELECT | J_B)) close_overlay();
                else if ((pressed & J_A) && info_page == INFO_SOUND) toggle_tune();
                else move_info_page(menu_pressed);
            } else if (overlay == OVERLAY_DAY) {
                update_day_picker(pressed, buttons);
            } else if (overlay == OVERLAY_PLAYLIST) {
                update_playlist_picker(menu_pressed);
            } else if (overlay == OVERLAY_BROWSER) {
                update_browser(menu_pressed);
            } else if (overlay == OVERLAY_SUBJECTS) {
                update_subject_picker(menu_pressed);
            }
        } else if (window_step == 0) {
            update_gallery(pressed, repeated);
        }
        animate_overlay();
    }
}
