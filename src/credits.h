#ifndef CANVAS_RADIO_CREDITS_H
#define CANVAS_RADIO_CREDITS_H

#include <gb/gb.h>

#include "canvases.h"

#ifdef CANVAS_CREDIT_COUNT
#define CREDIT_PAGE_SIZE 16u
#define CREDIT_NAME_LIMIT 36u
#define CREDIT_WALLET_BYTES 8u
#define CREDIT_PAGE_COUNT ((CANVAS_CREDIT_COUNT + CREDIT_PAGE_SIZE - 1u) / CREDIT_PAGE_SIZE)

typedef struct {
    const uint8_t *records;
    uint8_t bank;
} CreditPage;

extern const CreditPage canvas_credit_pages[CREDIT_PAGE_COUNT];

void credits_open(uint8_t font_first, uint8_t palette) BANKED;
uint8_t credits_update(uint8_t pressed, uint8_t repeated) BANKED;
#ifdef CANVAS_HAS_ATTRACT_VIDEO
#define CREDITS_SCORE_COUNT (CANVAS_CREDIT_COUNT < 10u ? CANVAS_CREDIT_COUNT : 10u)
void credits_open_scores(uint8_t font_first, const uint8_t *font, uint8_t font_bank,
                         uint16_t duration) BANKED;
void credits_scroll_scores(uint16_t elapsed) BANKED;
#endif
#endif

#endif
