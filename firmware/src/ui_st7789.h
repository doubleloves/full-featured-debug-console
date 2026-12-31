/*
 * ui_st7789.h - minimal ST7789V 240x320 SPI panel transport for UDB-1.
 *
 * Wired to SPI1: GPIO10 SCK, GPIO11 MOSI, GPIO13 CS, GPIO14 DC, GPIO15 RST;
 * GPIO12 LCD_BL. The panel is used in 320x240 landscape (MADCTL 0x60).
 */
#ifndef UDB_UI_ST7789_H
#define UDB_UI_ST7789_H

#include <stdint.h>

/* Reset and initialize the panel, then release the backlight (GPIO12 high). */
void ui_st7789_init(void);

/* Fill one full-width row band (8 px for scale 1, 16 px for scale 2) at y
 * with fg text on bg using the ui_text_draw_row() renderer. */
void ui_st7789_draw_text_row(uint16_t y, const char *text, uint8_t scale,
                             uint16_t fg, uint16_t bg);

/* Set the LCD backlight PWM duty (0..100 %). Values above 100 are clamped. */
void ui_st7789_set_backlight(uint8_t percent);

#endif /* UDB_UI_ST7789_H */
