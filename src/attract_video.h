#ifndef CANVAS_RADIO_ATTRACT_VIDEO_H
#define CANVAS_RADIO_ATTRACT_VIDEO_H

#include <gb/gb.h>
#include <stdint.h>

#include "canvases.h"

typedef struct {
    const uint8_t *data;
    uint8_t bank;
} AttractVideoBlock;

typedef struct {
    AttractVideoBlock parts[2];
    uint8_t ticks;
} AttractVideoFrame;

typedef struct {
    uint8_t frame_count;
    uint8_t opening_ticks;
    AttractVideoBlock palette_map;
    AttractVideoBlock opening[2];
    const AttractVideoFrame *frames;
    uint8_t frame_bank;
    uint16_t day;
} AttractVideoClip;

#ifdef CANVAS_HAS_ATTRACT_VIDEO
extern const AttractVideoClip attract_video_clips[CANVAS_ATTRACT_CLIP_COUNT];
#endif

/* Owns both background maps and the shared upload buffer until Close. */
uint8_t attract_video_open(uint8_t clip, const uint8_t *font_tiles, uint8_t font_bank) BANKED;
/* Advance once per VBlank; after the last frame's interval, hold that frame. */
uint8_t attract_video_step(void) BANKED;
void attract_video_close(void) BANKED;

#endif
