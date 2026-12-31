/*
 * ui_st7789.c - ST7789V SPI panel transport (UI page J16).
 *
 * The UI page exposes: J16.3 LCD_SCK (GPIO10), J16.4 LCD_MOSI (GPIO11),
 * J16.5 LCD_RST (GPIO15), J16.6 LCD_DC (GPIO14), J16.7 LCD_CS (GPIO13),
 * J16.8 LCD_BL (GPIO12). The panel is a 240x320 ST7789V used in 320x240
 * landscape. Rows are streamed straight to GRAM; there is no full-screen
 * framebuffer (only a 320x16 RGB565 row buffer). Backlight is on/off, not PWM.
 */
#include "ui_st7789.h"

#include "hardware/clocks.h"
#include "hardware/gpio.h"
#include "hardware/pwm.h"
#include "hardware/spi.h"
#include "pico/stdlib.h"
#include "ui.h"
#include "udb_pins.h"

#define LCD_SPI spi1
#define LCD_SPI_HZ 40000000u

#define LCD_CS_PIN UDB_PIN_LCD_CS
#define LCD_DC_PIN UDB_PIN_LCD_DC
#define LCD_RST_PIN UDB_PIN_LCD_RST
#define LCD_BL_PIN UDB_PIN_LCD_BL
#define LCD_SCK_PIN UDB_PIN_LCD_SCK
#define LCD_MOSI_PIN UDB_PIN_LCD_MOSI

#define ST7789_SWRESET 0x01u
#define ST7789_SLPOUT 0x11u
#define ST7789_INVON 0x21u
#define ST7789_DISPON 0x29u
#define ST7789_CASET 0x2Au
#define ST7789_RASET 0x2Bu
#define ST7789_RAMWR 0x2Cu
#define ST7789_MADCTL 0x36u
#define ST7789_COLMOD 0x3Au
#define ST7789_NORON 0x13u

#define LCD_ROW_HEIGHT 16u
#define LCD_TX_CHUNK_PIXELS 256u
#define LCD_BACKLIGHT_PWM_HZ 20000u

static uint16_t s_row[UI_WIDTH * LCD_ROW_HEIGHT];
static uint8_t s_tx[LCD_TX_CHUNK_PIXELS * 2u];
static uint s_backlight_slice;
static uint s_backlight_channel;

static void lcd_cs_low(void) {
    gpio_put(LCD_CS_PIN, 0);
}

static void lcd_cs_high(void) {
    gpio_put(LCD_CS_PIN, 1);
}

static void lcd_write(const uint8_t *data, size_t len) {
    spi_write_blocking(LCD_SPI, data, len);
}

static void lcd_cmd(uint8_t cmd) {
    lcd_cs_low();
    gpio_put(LCD_DC_PIN, 0);
    lcd_write(&cmd, 1);
    lcd_cs_high();
    gpio_put(LCD_DC_PIN, 1);
}

static void lcd_cmd_data(uint8_t cmd, const uint8_t *data, size_t len) {
    lcd_cs_low();
    gpio_put(LCD_DC_PIN, 0);
    lcd_write(&cmd, 1);
    if (len > 0u) {
        gpio_put(LCD_DC_PIN, 1);
        lcd_write(data, len);
    }
    lcd_cs_high();
    gpio_put(LCD_DC_PIN, 1);
}

static void lcd_set_window(uint16_t x0, uint16_t y0, uint16_t x1,
                           uint16_t y1) {
    uint8_t columns[4] = {(uint8_t)(x0 >> 8), (uint8_t)(x0 & 0xFFu),
                          (uint8_t)(x1 >> 8), (uint8_t)(x1 & 0xFFu)};
    uint8_t rows[4] = {(uint8_t)(y0 >> 8), (uint8_t)(y0 & 0xFFu),
                       (uint8_t)(y1 >> 8), (uint8_t)(y1 & 0xFFu)};
    lcd_cmd_data(ST7789_CASET, columns, sizeof(columns));
    lcd_cmd_data(ST7789_RASET, rows, sizeof(rows));
}

static void lcd_write_pixels(const uint16_t *pixels, size_t count) {
    size_t offset = 0;
    while (offset < count) {
        size_t chunk = count - offset;
        if (chunk > LCD_TX_CHUNK_PIXELS) {
            chunk = LCD_TX_CHUNK_PIXELS;
        }
        for (size_t i = 0; i < chunk; i++) {
            s_tx[2u * i] = (uint8_t)(pixels[offset + i] >> 8);
            s_tx[2u * i + 1u] = (uint8_t)(pixels[offset + i] & 0xFFu);
        }
        lcd_write(s_tx, chunk * 2u);
        offset += chunk;
    }
}

static void lcd_fill_band(uint16_t y, uint16_t color) {
    for (uint16_t i = 0; i < UI_WIDTH * LCD_ROW_HEIGHT; i++) {
        s_row[i] = color;
    }
    lcd_set_window(0, y, UI_WIDTH - 1, y + LCD_ROW_HEIGHT - 1u);
    lcd_cmd(ST7789_RAMWR);
    lcd_cs_low();
    gpio_put(LCD_DC_PIN, 1);
    lcd_write_pixels(s_row, UI_WIDTH * LCD_ROW_HEIGHT);
    lcd_cs_high();
}

static void lcd_backlight_init(void) {
    s_backlight_slice = pwm_gpio_to_slice_num(LCD_BL_PIN);
    s_backlight_channel = pwm_gpio_to_channel(LCD_BL_PIN);
    pwm_config cfg = pwm_get_default_config();
    pwm_config_set_clkdiv(&cfg, (float)clock_get_hz(clk_sys) /
                                    ((float)LCD_BACKLIGHT_PWM_HZ * 256.0f));
    pwm_config_set_wrap(&cfg, 255);
    gpio_set_function(LCD_BL_PIN, GPIO_FUNC_PWM);
    pwm_init(s_backlight_slice, &cfg, false);
    pwm_set_chan_level(s_backlight_slice, s_backlight_channel, 0);
    pwm_set_enabled(s_backlight_slice, true);
}

void ui_st7789_set_backlight(uint8_t percent) {
    if (percent > 100u) {
        percent = 100u;
    }
    uint16_t level = (uint16_t)(((uint32_t)percent * 255u + 50u) / 100u);
    pwm_set_chan_level(s_backlight_slice, s_backlight_channel, level);
}

void ui_st7789_init(void) {
    /* Control pins first: CS high, DC high, reset high. */
    const uint pins[] = {LCD_CS_PIN, LCD_DC_PIN, LCD_RST_PIN};
    for (size_t i = 0; i < sizeof(pins) / sizeof(pins[0]); i++) {
        gpio_init(pins[i]);
        gpio_set_dir(pins[i], GPIO_OUT);
    }
    lcd_cs_high();
    gpio_put(LCD_DC_PIN, 1);
    gpio_put(LCD_RST_PIN, 1);
    lcd_backlight_init();

    gpio_set_function(LCD_SCK_PIN, GPIO_FUNC_SPI);
    gpio_set_function(LCD_MOSI_PIN, GPIO_FUNC_SPI);
    spi_init(LCD_SPI, LCD_SPI_HZ);
    spi_set_format(LCD_SPI, 8, SPI_CPOL_0, SPI_CPHA_0, SPI_MSB_FIRST);

    sleep_ms(5);
    gpio_put(LCD_RST_PIN, 0);
    sleep_ms(10);
    gpio_put(LCD_RST_PIN, 1);
    sleep_ms(10);

    lcd_cmd(ST7789_SWRESET);
    sleep_ms(150);
    lcd_cmd(ST7789_SLPOUT);
    sleep_ms(120);

    const uint8_t colmod = 0x55u; /* 16-bit RGB565 */
    lcd_cmd_data(ST7789_COLMOD, &colmod, 1);
    sleep_ms(10);
    const uint8_t madctl = 0x60u; /* MY | MV: 320x240 landscape */
    lcd_cmd_data(ST7789_MADCTL, &madctl, 1);
    lcd_cmd(ST7789_INVON);
    sleep_ms(10);
    lcd_cmd(ST7789_NORON);
    sleep_ms(10);
    lcd_cmd(ST7789_DISPON);
    sleep_ms(20);

    /* Clear GRAM to black before showing the first frame. */
    for (uint16_t y = 0; y < UI_HEIGHT; y += LCD_ROW_HEIGHT) {
        lcd_fill_band(y, 0x0000u);
    }
}

void ui_st7789_draw_text_row(uint16_t y, const char *text, uint8_t scale,
                             uint16_t fg, uint16_t bg) {
    uint16_t height = (scale >= 2u) ? 16u : 8u;
    if (text == NULL || (uint32_t)y + height > UI_HEIGHT) {
        return;
    }
    ui_text_draw_row(s_row, UI_WIDTH, height, text, scale, fg, bg);
    lcd_set_window(0, y, UI_WIDTH - 1, (uint16_t)(y + height - 1u));
    lcd_cmd(ST7789_RAMWR);
    lcd_cs_low();
    gpio_put(LCD_DC_PIN, 1);
    lcd_write_pixels(s_row, UI_WIDTH * height);
    lcd_cs_high();
}
