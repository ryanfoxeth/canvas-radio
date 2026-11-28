#ifndef CANVAS_RADIO_DETAIL_H
#define CANVAS_RADIO_DETAIL_H

#include <gb/gb.h>

#include "canvases.h"

/* The detail view borrows the second tilemap and the overview art slots.
 * Close restores the first tilemap with its art palettes still dark. */
uint8_t detail_show_fit(CanvasIndex index) BANKED;
uint8_t detail_open(CanvasIndex index, uint8_t artwork_hidden) BANKED;
void detail_pan(uint8_t buttons) BANKED;
void detail_zoom(int8_t direction) BANKED;
void detail_close(void) BANKED;

#endif
