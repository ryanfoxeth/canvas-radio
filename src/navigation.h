#ifndef CANVAS_RADIO_NAVIGATION_H
#define CANVAS_RADIO_NAVIGATION_H

#include <gb/gb.h>
#include <stdint.h>

enum {
    NAVIGATION_ORDERED,
    NAVIGATION_SHUFFLE,
    NAVIGATION_SAME_SUBJECT,
    NAVIGATION_SIMILAR,
    NAVIGATION_PLAYLIST_MODES
};

enum {
    NAVIGATION_BROWSER_DAY,
    NAVIGATION_BROWSER_SUBJECT,
    NAVIGATION_BROWSER_ALL,
    NAVIGATION_BROWSER_CHOICES
};

/* Draw into the Window using the shared Info type and palette. */
void navigation_draw_day(uint16_t value, uint16_t previous, uint16_t next) BANKED;
void navigation_draw_playlist(uint8_t mode, const char *subject, uint16_t matching_count,
                              uint8_t similar_count, uint8_t active, uint16_t bars) BANKED;
void navigation_draw_browser(uint8_t choice, const char *subject, uint16_t active_count) BANKED;
/* Restore the art palette while the window still covers the gallery. */
void navigation_draw_subjects(uint8_t choice, uint8_t active, const char *const *names,
                              const uint16_t *counts, uint8_t total_subjects) BANKED;
void navigation_restore_subject_palette(void) BANKED;

#endif
