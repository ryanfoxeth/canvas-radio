#ifndef CANVAS_RADIO_CANVASES_H
#define CANVAS_RADIO_CANVASES_H

#include <stdint.h>

#include "music.h"

#include "canvas_catalog.inc"

#define CANVAS_ARTISTS_UNKNOWN UINT16_MAX
#define CANVAS_TOTAL_UNKNOWN UINT32_MAX
#define CANVAS_SUBJECT_UNKNOWN UINT8_MAX
#define CANVAS_DATE_CAPACITY 12u
#define CANVAS_THUMBNAIL_FIRST_TILE 200
#define CANVAS_THUMBNAIL_SIDE 5
#define CANVAS_SWATCH_LIMIT 24

typedef uint16_t CanvasIndex;

typedef struct {
    uint16_t edge;        /* Mean adjacent RGB difference, in thousandths */
    uint16_t luma;        /* Mean weighted luma, in thousandths */
    uint16_t chroma;      /* Mean RGB channel range, in thousandths */
    uint16_t contrast;    /* Luma standard deviation, in thousandths */
    uint8_t hue_sector;   /* Dominant 30-degree HSV sector, starting at red */
} MusicFacts;

typedef struct {
    uint16_t day;
    const char *title;
    uint16_t artists;
    uint32_t placements;
    uint32_t minted;
    const uint16_t *palette;
    uint8_t palette_count;
    MusicProfile music;
    MusicFacts music_facts;
    const char *date;
    uint8_t subject;
    uint8_t alternate_track;
} CanvasInfo;

/* Metadata and thumbnail attributes live in a single WRAM cache. Their
 * addresses remain valid until a different canvas is selected. */
const CanvasInfo *canvas_get_info(CanvasIndex index);
uint8_t canvas_subject(CanvasIndex index);
const char *canvas_subject_name(uint8_t subject);
uint8_t canvas_similar_count(CanvasIndex index);
/* Return CANVAS_COUNT when the zero-based recommendation rank is missing. */
CanvasIndex canvas_similar_at(CanvasIndex index, uint8_t rank);
CanvasIndex canvas_index_for_day(uint16_t day);
enum {
    CANVAS_ART_HIDDEN,
    CANVAS_ART_DIM,
    CANVAS_ART_FULL
};
void canvas_init_art_map(void);
void canvas_load_art(CanvasIndex index);
void canvas_load_art_at_row(CanvasIndex index, uint8_t row);
void canvas_load_thumbnail(CanvasIndex index);
void canvas_set_art_brightness(CanvasIndex index, uint8_t brightness);
const uint8_t *canvas_get_thumbnail_attributes(CanvasIndex index);

#endif
