/*
 * ui.h - hardware-independent UI model, text formatting and 5x7 rendering.
 *
 * This module is host-testable and has no Pico SDK dependency. The RP2040
 * ST7789/SPI panel transport (ui_st7789.c, next milestone) feeds a snapshot
 * captured from udb_core_t + udb_hal_t into ui_format_screen(), then renders
 * each formatted row with ui_text_draw_row().
 *
 * Layout: 320x240 landscape. Two 16-pixel header rows use the 5x7 font at 2x
 * (26 characters each); 26 body rows start at y=32 and use 1x (53 characters,
 * 8 pixels per row). Body lines beyond the populated dashboard lines are
 * cleared to empty strings.
 */
#ifndef UDB_UI_H
#define UDB_UI_H

#include <stdbool.h>
#include <stdint.h>

#include "udb_core.h"
#include "udb_hal.h"

#define UI_WIDTH 320
#define UI_HEIGHT 240
#define UI_HEADER_LINES 2
#define UI_HEADER_COLS 26
#define UI_HEADER_SCALE 2
#define UI_HEADER_ROW_HEIGHT 16
#define UI_HEADER_Y0 0
#define UI_BODY_LINES 26
#define UI_BODY_COLS 53
#define UI_BODY_SCALE 1
#define UI_BODY_ROW_HEIGHT 8
#define UI_BODY_Y0 32

typedef enum {
    UI_PAGE_DASHBOARD = 0,
    UI_PAGE_POWER,
    UI_PAGE_MEASURE,
    UI_PAGE_KEYS,
    UI_PAGE_ABOUT,
    UI_PAGE_SETTINGS,
    UI_PAGE_COUNT
} ui_page_t;

/* Two-press confirmation for destructive local key actions. The first PWR or
 * RST press arms a prompt; a matching second press within the timeout returns
 * UI_CONFIRM_EXECUTE. AUTO/BOOT are never gated (UI_CONFIRM_IMMEDIATE). */
#define UI_CONFIRM_TIMEOUT_MS 3000u

typedef enum {
    UI_CONFIRM_NONE = 0,
    UI_CONFIRM_TARGET_ON,
    UI_CONFIRM_TARGET_OFF,
    UI_CONFIRM_RESET
} ui_confirm_t;

typedef struct {
    ui_confirm_t pending;
    uint32_t armed_ms;
} ui_confirm_state_t;

typedef enum {
    UI_CONFIRM_PROMPT = 0, /* first press: prompt armed, do not execute */
    UI_CONFIRM_EXECUTE,    /* matching second press in time: execute now */
    UI_CONFIRM_IMMEDIATE,  /* action is not gated: execute now */
    UI_CONFIRM_IGNORE      /* invalid action: do nothing */
} ui_confirm_result_t;

/* Transient result line shown under the page content after a key action. */
typedef enum {
    UI_NOTICE_NONE = 0,
    UI_NOTICE_TARGET_ON,
    UI_NOTICE_TARGET_OFF,
    UI_NOTICE_RESET,
    UI_NOTICE_RANGE_AUTO,
    UI_NOTICE_RANGE_HIGH,
    UI_NOTICE_BOOT0_ON,
    UI_NOTICE_BOOT0_OFF,
    UI_NOTICE_BACKLIGHT,
    UI_NOTICE_FAILED
} ui_notice_t;

typedef struct {
    ui_page_t page;
    uint32_t clock_ms;
    udb_source_t source;
    bool vtref;

    bool target_on;
    uint32_t target_mv;
    uint32_t target_ilim_ma;
    bool target_fault;

    bool ext_on;
    bool ext_auto;
    bool ext_range_low;
    bool ext_fault;

    bool telemetry_active;
    uint32_t telemetry_interval_ms;

    bool boot0;
    bool boot1;

    bool buzzer_active;
    uint32_t buzzer_hz;
    uint8_t backlight_percent;

    /* Optional transient feedback supplied by ui_app.c (defaults to NONE). */
    ui_confirm_t confirm;
    uint32_t confirm_ms_left;
    ui_notice_t notice;
    uint8_t notice_arg;      /* backlight percent for UI_NOTICE_BACKLIGHT */
    char notice_error[16];   /* error code for UI_NOTICE_FAILED */

    bool inputs_ok;
    uint8_t keys_pressed; /* bit0..4 = PWR/RST/MENU/BOOT/AUTO, 1 = pressed */
    uint8_t in_c;         /* bit0..3 = IN_C1..4 raw levels */

    bool have_pd;
    bool have_target;
    bool have_ext;
    udb_sample_t pd;
    udb_sample_t target;
    udb_sample_t ext;

    char serial[24];
    char fw[8];
} ui_state_t;

typedef struct {
    char header[UI_HEADER_LINES][UI_HEADER_COLS + 1];
    char body[UI_BODY_LINES][UI_BODY_COLS + 1];
} ui_screen_t;

/* Snapshot core/HAL state and the current measurements (PD always; target/ext
 * only while on). May perform HAL I2C reads; never changes output states. */
void ui_capture_state(ui_state_t *out, const udb_core_t *core,
                      const udb_hal_t *hal);

/* Format header/body text lines. Every output row is initialized. */
void ui_format_screen(const ui_state_t *state, ui_screen_t *screen);

/* Page navigation (currently driven by the MENU key in ui_app.c). */
const char *ui_page_name(ui_page_t page);
ui_page_t ui_page_next(ui_page_t page);

/*
 * Confirmation state machine (pure, host-testable). Call ui_confirm_key() for
 * each debounced key action; execute the action only when it returns
 * UI_CONFIRM_EXECUTE or UI_CONFIRM_IMMEDIATE. `target_on` chooses the PWR
 * prompt (turning on vs. off). A different gated action replaces the pending
 * prompt; AUTO/BOOT cancel any pending prompt and run immediately. A prompt
 * expires after UI_CONFIRM_TIMEOUT_MS.
 */
void ui_confirm_reset(ui_confirm_state_t *state);
ui_confirm_result_t ui_confirm_key(ui_confirm_state_t *state,
                                   udb_ui_action_t action, bool target_on,
                                   uint32_t now_ms);
bool ui_confirm_expired(ui_confirm_state_t *state, uint32_t now_ms);
uint32_t ui_confirm_ms_left(const ui_confirm_state_t *state, uint32_t now_ms);

/* Fill a width*height RGB565 buffer with bg and draw one line of text using
 * the 5x7 font at scale 1 or 2. Text is clipped to the buffer; unsupported
 * characters render as '?'. */
void ui_text_draw_row(uint16_t *buf, int width, int height, const char *text,
                      int scale, uint16_t fg, uint16_t bg);

#endif /* UDB_UI_H */
