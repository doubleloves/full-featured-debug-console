/*
 * ui_app.c - local UI dashboard application.
 *
 * Captures a UI snapshot from the shared core/HAL, formats the dashboard,
 * and redraws only rows whose text changed. Each row is a direct SPI band
 * write, so there is no full-screen framebuffer.
 */
#include "ui_app.h"

#include <stdbool.h>
#include <stdio.h>
#include <string.h>

#include "ui.h"
#include "ui_st7789.h"

#define UI_REFRESH_MS 250u
#define UI_KEY_POLL_MS 50u
#define UI_NOTICE_MS 3000u
#define UI_KEY_PWR 0x01u
#define UI_KEY_RST 0x02u
#define UI_KEY_MENU 0x04u
#define UI_KEY_BOOT 0x08u
#define UI_KEY_AUTO 0x10u
#define UI_COLOR_BG 0x0000u
#define UI_COLOR_HEADER 0x07FFu
#define UI_COLOR_HEADER2 0xBDF7u
#define UI_COLOR_TEXT 0xFFFFu
#define UI_COLOR_MUTED 0xC618u
#define UI_COLOR_FAULT 0xF800u
#define UI_COLOR_WARN 0xFFE0u
#define UI_COLOR_OK 0x07E0u

static ui_screen_t s_shown;
static bool s_shown_valid;
static uint32_t s_last_refresh_ms;
static uint32_t s_last_key_ms;
static ui_page_t s_page = UI_PAGE_DASHBOARD;
static bool s_force_refresh;
static bool s_keys_raw_valid;
static uint8_t s_keys_raw;
static uint8_t s_keys_stable;
static uint8_t s_keys_prev;
static uint8_t s_backlight_percent = 100u;
static ui_confirm_state_t s_confirm;
static ui_notice_t s_notice;
static uint8_t s_notice_arg;
static char s_notice_error[16];
static uint32_t s_notice_armed_ms;

static void clear_notice(void) {
    s_notice = UI_NOTICE_NONE;
    s_notice_arg = 0u;
    s_notice_error[0] = '\0';
    s_notice_armed_ms = 0u;
}

static void set_notice(ui_notice_t kind, uint8_t arg, const char *error,
                       uint32_t now) {
    s_notice = kind;
    s_notice_arg = arg;
    s_notice_error[0] = '\0';
    if (error != NULL) {
        (void)snprintf(s_notice_error, sizeof(s_notice_error), "%.15s", error);
    }
    s_notice_armed_ms = now;
}

/* Execute a confirmed or immediate key action and record the on-screen
 * result. Failure codes come from the shared core (E_STATE/E_SAFETY/E_HW). */
static bool run_action(udb_core_t *core, udb_ui_action_t action,
                       udb_emit_fn emit, void *ctx, uint32_t now) {
    const char *code = NULL;
    if (!udb_core_ui_action_ex(core, action, emit, ctx, &code)) {
        set_notice(UI_NOTICE_FAILED, 0u, code, now);
        return false;
    }
    switch (action) {
        case UDB_UI_ACTION_PWR_TOGGLE:
            set_notice(core->target_on ? UI_NOTICE_TARGET_ON
                                       : UI_NOTICE_TARGET_OFF,
                       0u, NULL, now);
            break;
        case UDB_UI_ACTION_RESET_PULSE:
            set_notice(UI_NOTICE_RESET, 0u, NULL, now);
            break;
        case UDB_UI_ACTION_AUTO_TOGGLE:
            set_notice(core->range_mode == UDB_RANGE_MODE_AUTO
                           ? UI_NOTICE_RANGE_AUTO
                           : UI_NOTICE_RANGE_HIGH,
                       0u, NULL, now);
            break;
        case UDB_UI_ACTION_BOOT_TOGGLE:
            set_notice(core->boot0 ? UI_NOTICE_BOOT0_ON : UI_NOTICE_BOOT0_OFF,
                       0u, NULL, now);
            break;
        default:
            break;
    }
    return true;
}

static void poll_keys(udb_core_t *core, udb_hal_t *hal, udb_emit_fn emit,
                      void *ctx, uint32_t now) {
    if (hal->ui_inputs == NULL) {
        s_keys_raw_valid = false;
        return;
    }
    uint8_t keys = 0u;
    uint8_t in_c = 0u;
    if (hal->ui_inputs(hal->ctx, &keys, &in_c) != 0) {
        s_keys_raw_valid = false;
        s_keys_stable = 0u;
        s_keys_prev = 0u;
        return;
    }
    (void)in_c;
    if (!s_keys_raw_valid) {
        s_keys_raw = keys;
        s_keys_stable = keys;
        s_keys_prev = keys;
        s_keys_raw_valid = true;
        return;
    }
    if (keys == s_keys_raw) {
        s_keys_stable = keys; /* two stable samples = debounced */
    } else {
        s_keys_raw = keys;
    }
    uint8_t pressed = (uint8_t)(s_keys_stable & (uint8_t)~s_keys_prev);
    if ((pressed & UI_KEY_MENU) != 0u) {
        s_page = ui_page_next(s_page);
        ui_confirm_reset(&s_confirm);
        s_force_refresh = true;
    }
    if ((pressed & UI_KEY_PWR) != 0u) {
        ui_confirm_result_t result = ui_confirm_key(
            &s_confirm, UDB_UI_ACTION_PWR_TOGGLE, core->target_on, now);
        if (result == UI_CONFIRM_PROMPT) {
            clear_notice();
            s_force_refresh = true;
        } else if (result == UI_CONFIRM_EXECUTE) {
            (void)run_action(core, UDB_UI_ACTION_PWR_TOGGLE, emit, ctx, now);
            s_force_refresh = true;
        }
    }
    if ((pressed & UI_KEY_RST) != 0u) {
        ui_confirm_result_t result = ui_confirm_key(
            &s_confirm, UDB_UI_ACTION_RESET_PULSE, core->target_on, now);
        if (result == UI_CONFIRM_PROMPT) {
            clear_notice();
            s_force_refresh = true;
        } else if (result == UI_CONFIRM_EXECUTE) {
            (void)run_action(core, UDB_UI_ACTION_RESET_PULSE, emit, ctx, now);
            s_force_refresh = true;
        }
    }
    if ((pressed & UI_KEY_BOOT) != 0u) {
        (void)ui_confirm_key(&s_confirm, UDB_UI_ACTION_BOOT_TOGGLE,
                             core->target_on, now);
        (void)run_action(core, UDB_UI_ACTION_BOOT_TOGGLE, emit, ctx, now);
        s_force_refresh = true;
    }
    if ((pressed & UI_KEY_AUTO) != 0u) {
        if (s_page == UI_PAGE_SETTINGS) {
            ui_confirm_reset(&s_confirm);
            if (s_backlight_percent == 25u) {
                s_backlight_percent = 50u;
            } else if (s_backlight_percent == 50u) {
                s_backlight_percent = 75u;
            } else if (s_backlight_percent == 75u) {
                s_backlight_percent = 100u;
            } else {
                s_backlight_percent = 25u;
            }
            ui_st7789_set_backlight(s_backlight_percent);
            set_notice(UI_NOTICE_BACKLIGHT, s_backlight_percent, NULL, now);
            s_force_refresh = true;
        } else {
            (void)ui_confirm_key(&s_confirm, UDB_UI_ACTION_AUTO_TOGGLE,
                                 core->target_on, now);
            (void)run_action(core, UDB_UI_ACTION_AUTO_TOGGLE, emit, ctx, now);
            s_force_refresh = true;
        }
    }
    s_keys_prev = s_keys_stable;
}

static uint16_t body_color(const char *text) {
    if (strstr(text, "FAULT") != NULL || strstr(text, "E_OVERCURRENT") != NULL) {
        return UI_COLOR_FAULT;
    }
    if (strncmp(text, "CONFIRM", 7) == 0) {
        return UI_COLOR_WARN;
    }
    if (strncmp(text, "LAST: ACTION FAILED", 19) == 0) {
        return UI_COLOR_FAULT;
    }
    if (strncmp(text, "LAST:", 5) == 0) {
        return UI_COLOR_OK;
    }
    if (strncmp(text, "SERIAL", 6) == 0 || strncmp(text, "PAGE", 4) == 0 ||
        strncmp(text, "TELEMETRY", 9) == 0 || strncmp(text, "BUZZER", 6) == 0) {
        return UI_COLOR_MUTED;
    }
    return UI_COLOR_TEXT;
}

static void draw_screen(const ui_screen_t *screen) {
    for (int i = 0; i < UI_HEADER_LINES; i++) {
        if (!s_shown_valid || strcmp(s_shown.header[i], screen->header[i]) != 0) {
            ui_st7789_draw_text_row((uint16_t)(UI_HEADER_Y0 + i * UI_HEADER_ROW_HEIGHT),
                                    screen->header[i], UI_HEADER_SCALE,
                                    i == 0 ? UI_COLOR_HEADER : UI_COLOR_HEADER2,
                                    UI_COLOR_BG);
        }
    }
    for (int i = 0; i < UI_BODY_LINES; i++) {
        if (!s_shown_valid || strcmp(s_shown.body[i], screen->body[i]) != 0) {
            ui_st7789_draw_text_row((uint16_t)(UI_BODY_Y0 + i * UI_BODY_ROW_HEIGHT),
                                    screen->body[i], UI_BODY_SCALE,
                                    body_color(screen->body[i]), UI_COLOR_BG);
        }
    }
    s_shown = *screen;
    s_shown_valid = true;
}

void ui_app_init(udb_core_t *core, udb_hal_t *hal, udb_emit_fn emit, void *ctx) {
    s_shown_valid = false;
    s_last_refresh_ms = 0;
    s_last_key_ms = 0;
    s_page = UI_PAGE_DASHBOARD;
    s_force_refresh = false;
    s_keys_raw_valid = false;
    s_backlight_percent = 100u;
    ui_confirm_reset(&s_confirm);
    clear_notice();
    ui_st7789_init();
    ui_st7789_set_backlight(s_backlight_percent);
    if (core != NULL && hal != NULL) {
        ui_app_task(core, hal, emit, ctx);
    }
}

void ui_app_task(udb_core_t *core, udb_hal_t *hal, udb_emit_fn emit, void *ctx) {
    if (core == NULL || hal == NULL) {
        return;
    }
    uint32_t now = (hal->now_ms != NULL) ? hal->now_ms(hal->ctx) : 0u;
    if ((uint32_t)(now - s_last_key_ms) >= UI_KEY_POLL_MS) {
        poll_keys(core, hal, emit, ctx, now);
        s_last_key_ms = now;
    }
    if (ui_confirm_expired(&s_confirm, now)) {
        s_force_refresh = true;
    }
    if (s_notice != UI_NOTICE_NONE &&
        (uint32_t)(now - s_notice_armed_ms) >= UI_NOTICE_MS) {
        clear_notice();
        s_force_refresh = true;
    }
    if (s_shown_valid && !s_force_refresh &&
        (uint32_t)(now - s_last_refresh_ms) < UI_REFRESH_MS) {
        return;
    }
    s_last_refresh_ms = now;
    s_force_refresh = false;

    ui_state_t state;
    ui_screen_t screen;
    ui_capture_state(&state, core, hal);
    state.page = s_page;
    state.backlight_percent = s_backlight_percent;
    state.confirm = s_confirm.pending;
    state.confirm_ms_left = ui_confirm_ms_left(&s_confirm, now);
    state.notice = s_notice;
    state.notice_arg = s_notice_arg;
    if (s_notice == UI_NOTICE_FAILED) {
        (void)snprintf(state.notice_error, sizeof(state.notice_error), "%.15s",
                       s_notice_error);
    }
    ui_format_screen(&state, &screen);
    draw_screen(&screen);
}
