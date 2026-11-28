#ifndef CANVAS_RADIO_INFO_H
#define CANVAS_RADIO_INFO_H

#include <gb/gb.h>

#include "canvases.h"

enum {
    INFO_ART,
    INFO_SOUND,
    INFO_FACTS,
    INFO_PAGE_COUNT
};

/* Compose the card and present it at VBlank. */
void info_draw(const CanvasInfo *info, const uint8_t *thumbnail_attributes, uint8_t page,
               uint8_t track) BANKED;
/* Detail can reuse the VRAM tiles that carry the larger type and icons. */
void info_restore_type(void) BANKED;
void info_draw_gallery_title(const char *title, uint8_t first_row) BANKED;

#endif
