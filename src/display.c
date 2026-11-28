#pragma bank 1

#include <gb/cgb.h>
#include <string.h>

#include "display.h"

static uint8_t upload_storage[DISPLAY_UPLOAD_BYTES + DISPLAY_TILE_BYTES - 1u];
uint8_t *window_tiles;
uint8_t *window_attributes;

/* Keep this entry point in the fixed bank so artwork can use it while
 * its source bank is mapped into ROM. */
void display_wait_vblank(void) NONBANKED {
    if (LCDC_REG & LCDCF_ON) {
        const uint8_t line = LY_REG;
        if (line < 144u || line > 145u) wait_vbl_done();
    }
}

uint8_t *display_upload_buffer(void) NONBANKED {
    return (uint8_t *)(((uint16_t)upload_storage + DISPLAY_TILE_BYTES - 1u) & 0xfff0u);
}

void display_prepare_window(uint8_t blank, uint8_t attributes) BANKED {
    window_tiles = display_upload_buffer();
    window_attributes = window_tiles + DISPLAY_MAP_BYTES;
    memset(window_tiles, blank, DISPLAY_MAP_BYTES);
    memset(window_attributes, attributes, DISPLAY_MAP_BYTES);
}

void display_copy_vram(const uint8_t *source, uint16_t destination, uint16_t bytes) NONBANKED {
    const uint16_t address = (uint16_t)source;

    HDMA1_REG = address >> 8;
    HDMA2_REG = (uint8_t)address;
    HDMA3_REG = destination >> 8;
    HDMA4_REG = (uint8_t)destination;
    HDMA5_REG = HDMA5F_MODE_GP | (bytes / DISPLAY_TILE_BYTES - 1u);
}

static void present_map(uint16_t address) {
    /* Both 36-block transfers fit inside one VBlank, so the screen
     * never shows new tile numbers with the previous screen's colors. */
    display_wait_vblank();
    VBK_REG = VBK_ATTRIBUTES;
    display_copy_vram(window_attributes, address, DISPLAY_MAP_BYTES);
    VBK_REG = VBK_TILES;
    display_copy_vram(window_tiles, address, DISPLAY_MAP_BYTES);
}

void display_present_gallery(void) BANKED {
    present_map(0x9800u);
}

void display_present_window(void) BANKED {
    present_map(0x9c00u);
}
