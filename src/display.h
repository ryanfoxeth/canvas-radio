#ifndef CANVAS_RADIO_DISPLAY_H
#define CANVAS_RADIO_DISPLAY_H

#include <gb/gb.h>
#include <stdint.h>

#define GALLERY_BACKDROP RGB(2, 3, 6)
#define DISPLAY_COLUMNS 20u
#define DISPLAY_ROWS 18u
#define DISPLAY_MAP_STRIDE 32u
#define DISPLAY_MAP_BYTES (DISPLAY_MAP_STRIDE * DISPLAY_ROWS)
#define DISPLAY_TILE_BYTES 16u
#define DISPLAY_UPLOAD_BYTES (96u * DISPLAY_TILE_BYTES)

extern uint8_t *window_tiles;
extern uint8_t *window_attributes;

void display_wait_vblank(void);
/* The buffer can be reused for art uploads when no Window is being composed. */
uint8_t *display_upload_buffer(void);
/* Copy aligned data during VBlank or while the LCD is off. */
void display_copy_vram(const uint8_t *source, uint16_t destination, uint16_t bytes);
void display_prepare_window(uint8_t blank, uint8_t attributes) BANKED;
void display_present_gallery(void) BANKED;
void display_present_window(void) BANKED;

#endif
