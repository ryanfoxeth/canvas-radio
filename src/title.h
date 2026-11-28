#ifndef CANVAS_RADIO_TITLE_H
#define CANVAS_RADIO_TITLE_H

#include <gb/gb.h>
#include <stdint.h>

enum {
    TITLE_DROP,
    TITLE_MAIN,
    TITLE_OPTIONS,
    TITLE_CREDITS,
    TITLE_ATTRACT_VIDEO,
    TITLE_ATTRACT_HOLD,
    TITLE_ATTRACT_SCORES
};

extern uint8_t title_screen;
extern uint8_t title_selection;
extern uint8_t title_cover_offset;
extern uint8_t title_cover_count;
extern uint8_t title_attract_release;

void title_open(const uint16_t *bar_lengths, uint8_t length_count) BANKED;
uint8_t title_update(uint8_t buttons, uint8_t pressed, uint8_t repeated,
                     uint8_t *music_enabled, uint8_t *length_index) BANKED;
void title_leave(void) BANKED;

#endif
