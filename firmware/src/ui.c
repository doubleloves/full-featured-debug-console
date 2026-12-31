/*
 * ui.c - hardware-independent dashboard state, line formatting and 5x7 text.
 *
 * See ui.h for the layout contract. The display transport will consume
 * ui_screen_t and ui_text_draw_row(); this file never touches Pico SDK APIs.
 */
#include "ui.h"

#include <stdio.h>
#include <string.h>

#include "ui_font.h"

static const char *source_text(udb_source_t source) {
    switch (source) {
        case UDB_SOURCE_INT:
            return "INT";
        case UDB_SOURCE_EXT:
            return "EXT";
        case UDB_SOURCE_OFF:
        default:
            return "OFF";
    }
}

static void format_mv(char *out, size_t cap, uint32_t mv) {
    (void)snprintf(out, cap, "%u.%03u V", (unsigned)(mv / 1000u),
                   (unsigned)(mv % 1000u));
}

static void format_ma(char *out, size_t cap, uint32_t ma) {
    (void)snprintf(out, cap, "%u.%03u A", (unsigned)(ma / 1000u),
                   (unsigned)(ma % 1000u));
}

static void format_mw(char *out, size_t cap, uint32_t mw) {
    (void)snprintf(out, cap, "%u.%03u W", (unsigned)(mw / 1000u),
                   (unsigned)(mw % 1000u));
}

static void format_measure(char *out, size_t cap, bool have,
                           const udb_sample_t *sample) {
    if (!have) {
        (void)snprintf(out, cap, "--");
        return;
    }
    char volts[20];
    char amps[20];
    char watts[20];
    format_mv(volts, sizeof(volts), sample->mv);
    format_ma(amps, sizeof(amps), sample->ma);
    format_mw(watts, sizeof(watts), sample->mw);
    (void)snprintf(out, cap, "%.12s  %.12s  %.12s", volts, amps, watts);
}

static void format_uptime(char out[9], uint32_t clock_ms) {
    uint32_t seconds = clock_ms / 1000u;
    uint32_t hours = (seconds / 3600u) % 100u;
    uint32_t minutes = (seconds / 60u) % 60u;
    uint32_t secs = seconds % 60u;
    out[0] = (char)('0' + hours / 10u);
    out[1] = (char)('0' + hours % 10u);
    out[2] = ':';
    out[3] = (char)('0' + minutes / 10u);
    out[4] = (char)('0' + minutes % 10u);
    out[5] = ':';
    out[6] = (char)('0' + secs / 10u);
    out[7] = (char)('0' + secs % 10u);
    out[8] = '\0';
}

void ui_capture_state(ui_state_t *out, const udb_core_t *core,
                      const udb_hal_t *hal) {
    if (out == NULL || core == NULL || hal == NULL) {
        return;
    }
    memset(out, 0, sizeof(*out));
    out->clock_ms = (hal->now_ms != NULL) ? hal->now_ms(hal->ctx) : 0u;
    udb_source_t source =
        (hal->source != NULL) ? hal->source(hal->ctx) : UDB_SOURCE_OFF;
    if (source != UDB_SOURCE_INT && source != UDB_SOURCE_EXT) {
        source = UDB_SOURCE_OFF;
    }
    out->source = source;
    out->vtref = (hal->vtref_present != NULL) && hal->vtref_present(hal->ctx);

    out->target_on = core->target_on;
    out->target_mv = core->target_mv;
    out->target_ilim_ma = core->target_ilim_ma;
    out->target_fault = core->target_fault;
    out->ext_on = core->ext_on;
    out->ext_auto = (core->range_mode == UDB_RANGE_MODE_AUTO);
    out->ext_range_low = (core->ext_range == UDB_RANGE_LOW);
    out->ext_fault = core->ext_fault;
    out->telemetry_active = core->telemetry_active;
    out->telemetry_interval_ms = core->telemetry_interval_ms;
    out->boot0 = core->boot0;
    out->boot1 = core->boot1;
    out->buzzer_active = core->buzzer_active;
    out->buzzer_hz = core->buzzer_hz;

    const char *serial = (hal->serial != NULL) ? hal->serial : "UDB1-0000";
    (void)snprintf(out->serial, sizeof(out->serial), "%.20s", serial);
    (void)snprintf(out->fw, sizeof(out->fw), "%.7s", UDB_FW_VERSION);

    if (hal->ui_inputs != NULL) {
        out->inputs_ok =
            hal->ui_inputs(hal->ctx, &out->keys_pressed, &out->in_c) == 0;
    }

    if (hal->measure != NULL) {
        udb_sample_t sample;
        if (hal->measure(hal->ctx, UDB_CHANNEL_PD, UDB_RANGE_HIGH, &sample) == 0) {
            out->have_pd = true;
            out->pd = sample;
        }
        if (core->target_on &&
            hal->measure(hal->ctx, UDB_CHANNEL_TARGET, UDB_RANGE_HIGH, &sample) == 0) {
            out->have_target = true;
            out->target = sample;
        }
        if (core->ext_on &&
            hal->measure(hal->ctx, UDB_CHANNEL_EXT, core->ext_range, &sample) == 0) {
            out->have_ext = true;
            out->ext = sample;
        }
    }
}

const char *ui_page_name(ui_page_t page) {
    switch (page) {
        case UI_PAGE_POWER:
            return "POWER";
        case UI_PAGE_MEASURE:
            return "MEASURE";
        case UI_PAGE_KEYS:
            return "KEYS";
        case UI_PAGE_ABOUT:
            return "ABOUT";
        case UI_PAGE_SETTINGS:
            return "SETTINGS";
        case UI_PAGE_DASHBOARD:
        default:
            return "DASHBOARD";
    }
}

ui_page_t ui_page_next(ui_page_t page) {
    switch (page) {
        case UI_PAGE_DASHBOARD:
            return UI_PAGE_POWER;
        case UI_PAGE_POWER:
            return UI_PAGE_MEASURE;
        case UI_PAGE_MEASURE:
            return UI_PAGE_KEYS;
        case UI_PAGE_KEYS:
            return UI_PAGE_ABOUT;
        case UI_PAGE_ABOUT:
            return UI_PAGE_SETTINGS;
        case UI_PAGE_SETTINGS:
        default:
            return UI_PAGE_DASHBOARD;
    }
}

static void write_page_footer(ui_screen_t *screen, ui_page_t page) {
    (void)snprintf(screen->body[13], sizeof(screen->body[13]),
                   "PAGE    : %.12s (MENU=NEXT)", ui_page_name(page));
}

static void format_faults_text(char *out, size_t cap, const ui_state_t *state) {
    if (state->target_fault && state->ext_fault) {
        (void)snprintf(out, cap, "TARGET E_OVERCURRENT, EXT E_OVERCURRENT");
    } else if (state->target_fault) {
        (void)snprintf(out, cap, "TARGET E_OVERCURRENT");
    } else if (state->ext_fault) {
        (void)snprintf(out, cap, "EXT E_OVERCURRENT");
    } else {
        (void)snprintf(out, cap, "NONE");
    }
}

static void format_power_body(const ui_state_t *state, ui_screen_t *screen) {
    char target_v[20];
    char target_a[20];
    char ext_mode[8];
    char ext_range[8];
    char meas[64];
    format_mv(target_v, sizeof(target_v), state->target_mv);
    format_ma(target_a, sizeof(target_a), state->target_ilim_ma);
    (void)snprintf(ext_mode, sizeof(ext_mode), "%s",
                   state->ext_auto ? "AUTO" : "HIGH");
    (void)snprintf(ext_range, sizeof(ext_range), "%s",
                   state->ext_range_low ? "LOW" : "HIGH");
    (void)snprintf(screen->body[0], sizeof(screen->body[0]),
                   "SOURCE  : %.3s   VTREF: %.3s", source_text(state->source),
                   state->vtref ? "YES" : "NO");
    const char *target_status =
        state->target_fault ? "FAULT" : (state->target_on ? "ON" : "OFF");
    const char *ext_status =
        state->ext_fault ? "FAULT" : (state->ext_on ? "ON" : "OFF");
    (void)snprintf(screen->body[1], sizeof(screen->body[1]),
                   "TARGET  : %.5s  %.12s  ILIM %.12s", target_status,
                   target_v, target_a);
    (void)snprintf(screen->body[2], sizeof(screen->body[2]), "TARGET F: %s",
                   state->target_fault ? "E_OVERCURRENT" : "NONE");
    format_measure(meas, sizeof(meas), state->have_target, &state->target);
    (void)snprintf(screen->body[3], sizeof(screen->body[3]),
                   "TARGET M: %.36s", meas);
    (void)snprintf(screen->body[4], sizeof(screen->body[4]),
                   "EXT     : %.5s  %.4s   RANGE %.4s", ext_status, ext_mode,
                   ext_range);
    (void)snprintf(screen->body[5], sizeof(screen->body[5]), "EXT F   : %s",
                   state->ext_fault ? "E_OVERCURRENT" : "NONE");
    format_measure(meas, sizeof(meas), state->have_ext, &state->ext);
    (void)snprintf(screen->body[6], sizeof(screen->body[6]),
                   "EXT M   : %.36s", meas);
    format_measure(meas, sizeof(meas), state->have_pd, &state->pd);
    (void)snprintf(screen->body[7], sizeof(screen->body[7]),
                   "INPUT   : %.36s", meas);
    if (state->telemetry_active) {
        (void)snprintf(screen->body[8], sizeof(screen->body[8]),
                       "TELEMETRY: ON %u ms", (unsigned)state->telemetry_interval_ms);
    } else {
        (void)snprintf(screen->body[8], sizeof(screen->body[8]), "TELEMETRY: OFF");
    }
    if (state->buzzer_active) {
        (void)snprintf(screen->body[9], sizeof(screen->body[9]),
                       "BUZZER  : ON %u Hz", (unsigned)state->buzzer_hz);
    } else {
        (void)snprintf(screen->body[9], sizeof(screen->body[9]), "BUZZER  : OFF");
    }
    (void)snprintf(screen->body[10], sizeof(screen->body[10]),
                   "SAMPLE  : PD=%c TARGET=%c EXT=%c",
                   state->have_pd ? '1' : '0', state->have_target ? '1' : '0',
                   state->have_ext ? '1' : '0');
    (void)snprintf(screen->body[11], sizeof(screen->body[11]),
                   "BOOT    : BOOT0=%c BOOT1=%c", state->boot0 ? '1' : '0',
                   state->boot1 ? '1' : '0');
}

static void format_measure_body(const ui_state_t *state, ui_screen_t *screen) {
    char meas[64];
    char ext_mode[8];
    char ext_range[8];
    char faults[64];
    (void)snprintf(ext_mode, sizeof(ext_mode), "%s",
                   state->ext_auto ? "AUTO" : "HIGH");
    (void)snprintf(ext_range, sizeof(ext_range), "%s",
                   state->ext_range_low ? "LOW" : "HIGH");
    (void)snprintf(screen->body[0], sizeof(screen->body[0]),
                   "LATEST SNAPSHOT (V / A / W)");
    format_measure(meas, sizeof(meas), state->have_pd, &state->pd);
    (void)snprintf(screen->body[1], sizeof(screen->body[1]), "PD     : %.36s", meas);
    format_measure(meas, sizeof(meas), state->have_target, &state->target);
    (void)snprintf(screen->body[2], sizeof(screen->body[2]), "TARGET : %.36s", meas);
    format_measure(meas, sizeof(meas), state->have_ext, &state->ext);
    (void)snprintf(screen->body[3], sizeof(screen->body[3]), "EXT    : %.36s", meas);
    (void)snprintf(screen->body[5], sizeof(screen->body[5]),
                   "SAMPLE  : PD=%c TARGET=%c EXT=%c",
                   state->have_pd ? '1' : '0', state->have_target ? '1' : '0',
                   state->have_ext ? '1' : '0');
    (void)snprintf(screen->body[6], sizeof(screen->body[6]),
                   "EXT     : %.4s  RANGE %.4s", ext_mode, ext_range);
    if (state->telemetry_active) {
        (void)snprintf(screen->body[7], sizeof(screen->body[7]),
                       "TELEMETRY: ON %u ms", (unsigned)state->telemetry_interval_ms);
    } else {
        (void)snprintf(screen->body[7], sizeof(screen->body[7]), "TELEMETRY: OFF");
    }
    if (state->buzzer_active) {
        (void)snprintf(screen->body[8], sizeof(screen->body[8]),
                       "BUZZER  : ON %u Hz", (unsigned)state->buzzer_hz);
    } else {
        (void)snprintf(screen->body[8], sizeof(screen->body[8]), "BUZZER  : OFF");
    }
    format_faults_text(faults, sizeof(faults), state);
    (void)snprintf(screen->body[9], sizeof(screen->body[9]), "FAULTS  : %.43s", faults);
    (void)snprintf(screen->body[10], sizeof(screen->body[10]),
                   "NOTE    : latest sample per channel");
    (void)snprintf(screen->body[11], sizeof(screen->body[11]), "SERIAL  : %.20s",
                   state->serial);
}

static void format_keys_body(const ui_state_t *state, ui_screen_t *screen) {
    if (state->inputs_ok) {
        (void)snprintf(screen->body[0], sizeof(screen->body[0]),
                       "KEYS    : PWR=%c RST=%c MENU=%c BOOT=%c AUTO=%c",
                       (state->keys_pressed & 0x01u) ? '1' : '0',
                       (state->keys_pressed & 0x02u) ? '1' : '0',
                       (state->keys_pressed & 0x04u) ? '1' : '0',
                       (state->keys_pressed & 0x08u) ? '1' : '0',
                       (state->keys_pressed & 0x10u) ? '1' : '0');
        (void)snprintf(screen->body[1], sizeof(screen->body[1]),
                       "IN_C    : C1=%c C2=%c C3=%c C4=%c",
                       (state->in_c & 0x01u) ? '1' : '0',
                       (state->in_c & 0x02u) ? '1' : '0',
                       (state->in_c & 0x04u) ? '1' : '0',
                       (state->in_c & 0x08u) ? '1' : '0');
        (void)snprintf(screen->body[3], sizeof(screen->body[3]),
                       "RAW     : keys=0x%02X in_c=0x%02X",
                       (unsigned)state->keys_pressed, (unsigned)state->in_c);
    } else {
        (void)snprintf(screen->body[0], sizeof(screen->body[0]), "KEYS    : n/a");
        (void)snprintf(screen->body[1], sizeof(screen->body[1]), "IN_C    : n/a");
        (void)snprintf(screen->body[3], sizeof(screen->body[3]), "RAW     : n/a");
    }
    (void)snprintf(screen->body[2], sizeof(screen->body[2]),
                   "BOOT    : BOOT0=%c BOOT1=%c", state->boot0 ? '1' : '0',
                   state->boot1 ? '1' : '0');
    (void)snprintf(screen->body[5], sizeof(screen->body[5]), "MENU    : next page");
    (void)snprintf(screen->body[6], sizeof(screen->body[6]),
                   "PWR/RST/BOOT/AUTO: actions");
    if (state->telemetry_active) {
        (void)snprintf(screen->body[8], sizeof(screen->body[8]),
                       "TELEMETRY: ON %u ms", (unsigned)state->telemetry_interval_ms);
    } else {
        (void)snprintf(screen->body[8], sizeof(screen->body[8]), "TELEMETRY: OFF");
    }
    if (state->buzzer_active) {
        (void)snprintf(screen->body[9], sizeof(screen->body[9]),
                       "BUZZER  : ON %u Hz", (unsigned)state->buzzer_hz);
    } else {
        (void)snprintf(screen->body[9], sizeof(screen->body[9]), "BUZZER  : OFF");
    }
    if (state->target_fault && state->ext_fault) {
        (void)snprintf(screen->body[10], sizeof(screen->body[10]),
                       "FAULTS  : TARGET E_OVERCURRENT, EXT E_OVERCURRENT");
    } else if (state->target_fault) {
        (void)snprintf(screen->body[10], sizeof(screen->body[10]),
                       "FAULTS  : TARGET E_OVERCURRENT");
    } else if (state->ext_fault) {
        (void)snprintf(screen->body[10], sizeof(screen->body[10]),
                       "FAULTS  : EXT E_OVERCURRENT");
    } else {
        (void)snprintf(screen->body[10], sizeof(screen->body[10]), "FAULTS  : NONE");
    }
    (void)snprintf(screen->body[11], sizeof(screen->body[11]), "SERIAL  : %.20s",
                   state->serial);
}

static void format_about_body(const ui_state_t *state, ui_screen_t *screen) {
    (void)snprintf(screen->body[0], sizeof(screen->body[0]), "FIRMWARE : %.7s",
                   state->fw);
    (void)snprintf(screen->body[1], sizeof(screen->body[1]),
                   "PROTOCOL : UDB-CTL/1");
    (void)snprintf(screen->body[2], sizeof(screen->body[2]), "HARDWARE : UDB-1");
    (void)snprintf(screen->body[3], sizeof(screen->body[3]),
                   "MCU      : RP2040 QFN-56");
    (void)snprintf(screen->body[4], sizeof(screen->body[4]),
                   "FLASH    : W25Q16JV 2MB");
    (void)snprintf(screen->body[5], sizeof(screen->body[5]),
                   "DISPLAY  : ST7789V 320x240");
    (void)snprintf(screen->body[6], sizeof(screen->body[6]),
                   "I2C      : U57+U33+U11..13");
    (void)snprintf(screen->body[7], sizeof(screen->body[7]),
                   "UI       : 3 pages / 5x7 font");
    (void)snprintf(screen->body[8], sizeof(screen->body[8]), "SERIAL   : %.20s",
                   state->serial);
    (void)snprintf(screen->body[10], sizeof(screen->body[10]), "MENU    : next page");
    (void)snprintf(screen->body[11], sizeof(screen->body[11]),
                   "PWR/RST/BOOT/AUTO: actions");
}

static void format_settings_body(const ui_state_t *state, ui_screen_t *screen) {
    (void)snprintf(screen->body[0], sizeof(screen->body[0]), "APPEARANCE");
    (void)snprintf(screen->body[1], sizeof(screen->body[1]),
                   "BACKLIGHT: %u %% (25/50/75/100)",
                   (unsigned)state->backlight_percent);
    (void)snprintf(screen->body[2], sizeof(screen->body[2]),
                   "DISPLAY  : ST7789V 320x240");
    (void)snprintf(screen->body[3], sizeof(screen->body[3]),
                   "FONT     : classic 5x7");
    (void)snprintf(screen->body[4], sizeof(screen->body[4]),
                   "REFRESH  : 250 ms");
    (void)snprintf(screen->body[5], sizeof(screen->body[5]),
                   "KEY POLL : 50 ms / 2-sample");
    (void)snprintf(screen->body[7], sizeof(screen->body[7]), "PAGES    : %u",
                   (unsigned)UI_PAGE_COUNT);
    (void)snprintf(screen->body[8], sizeof(screen->body[8]), "MENU    : next page");
    (void)snprintf(screen->body[9], sizeof(screen->body[9]),
                   "AUTO    : brightness on this page");
    (void)snprintf(screen->body[10], sizeof(screen->body[10]),
                   "PWR/RST/BOOT: global actions");
    (void)snprintf(screen->body[12], sizeof(screen->body[12]), "SERIAL  : %.20s",
                   state->serial);
}

void ui_confirm_reset(ui_confirm_state_t *state) {
    if (state == NULL) {
        return;
    }
    state->pending = UI_CONFIRM_NONE;
    state->armed_ms = 0;
}

bool ui_confirm_expired(ui_confirm_state_t *state, uint32_t now_ms) {
    if (state == NULL || state->pending == UI_CONFIRM_NONE) {
        return false;
    }
    if ((uint32_t)(now_ms - state->armed_ms) < UI_CONFIRM_TIMEOUT_MS) {
        return false;
    }
    ui_confirm_reset(state);
    return true;
}

uint32_t ui_confirm_ms_left(const ui_confirm_state_t *state, uint32_t now_ms) {
    if (state == NULL || state->pending == UI_CONFIRM_NONE) {
        return 0u;
    }
    uint32_t elapsed = (uint32_t)(now_ms - state->armed_ms);
    if (elapsed >= UI_CONFIRM_TIMEOUT_MS) {
        return 0u;
    }
    return UI_CONFIRM_TIMEOUT_MS - elapsed;
}

ui_confirm_result_t ui_confirm_key(ui_confirm_state_t *state,
                                   udb_ui_action_t action, bool target_on,
                                   uint32_t now_ms) {
    if (state == NULL) {
        return UI_CONFIRM_IGNORE;
    }
    (void)ui_confirm_expired(state, now_ms);
    ui_confirm_t prompt;
    switch (action) {
        case UDB_UI_ACTION_PWR_TOGGLE:
            prompt = target_on ? UI_CONFIRM_TARGET_OFF : UI_CONFIRM_TARGET_ON;
            break;
        case UDB_UI_ACTION_RESET_PULSE:
            prompt = UI_CONFIRM_RESET;
            break;
        case UDB_UI_ACTION_AUTO_TOGGLE:
        case UDB_UI_ACTION_BOOT_TOGGLE:
            /* Non-destructive actions never ask for confirmation; pressing
             * one cancels a pending PWR/RST prompt. */
            ui_confirm_reset(state);
            return UI_CONFIRM_IMMEDIATE;
        default:
            ui_confirm_reset(state);
            return UI_CONFIRM_IGNORE;
    }
    if (state->pending == prompt) {
        ui_confirm_reset(state);
        return UI_CONFIRM_EXECUTE;
    }
    state->pending = prompt;
    state->armed_ms = now_ms;
    return UI_CONFIRM_PROMPT;
}

/* Feedback rows live at the bottom of the 26-row body: row 24 shows the last
 * action result and row 25 shows a pending confirmation prompt. Pages only use
 * rows 0..13, so both lines are free on every page. */
static void write_feedback(ui_screen_t *screen, const ui_state_t *state) {
    char *notice = screen->body[UI_BODY_LINES - 2];
    size_t notice_cap = sizeof(screen->body[UI_BODY_LINES - 2]);
    switch (state->notice) {
        case UI_NOTICE_TARGET_ON:
            (void)snprintf(notice, notice_cap, "LAST: TARGET TURNED ON");
            break;
        case UI_NOTICE_TARGET_OFF:
            (void)snprintf(notice, notice_cap, "LAST: TARGET TURNED OFF");
            break;
        case UI_NOTICE_RESET:
            (void)snprintf(notice, notice_cap, "LAST: RESET PULSE SENT");
            break;
        case UI_NOTICE_RANGE_AUTO:
            (void)snprintf(notice, notice_cap, "LAST: EXT RANGE MODE AUTO");
            break;
        case UI_NOTICE_RANGE_HIGH:
            (void)snprintf(notice, notice_cap, "LAST: EXT RANGE MODE HIGH");
            break;
        case UI_NOTICE_BOOT0_ON:
            (void)snprintf(notice, notice_cap, "LAST: BOOT0 SET TO 1");
            break;
        case UI_NOTICE_BOOT0_OFF:
            (void)snprintf(notice, notice_cap, "LAST: BOOT0 SET TO 0");
            break;
        case UI_NOTICE_BACKLIGHT:
            (void)snprintf(notice, notice_cap, "LAST: BACKLIGHT %u%%",
                           (unsigned)state->notice_arg);
            break;
        case UI_NOTICE_FAILED:
            if (state->notice_error[0] != '\0') {
                (void)snprintf(notice, notice_cap,
                               "LAST: ACTION FAILED (%.20s)",
                               state->notice_error);
            } else {
                (void)snprintf(notice, notice_cap, "LAST: ACTION FAILED");
            }
            break;
        case UI_NOTICE_NONE:
        default:
            break;
    }
    if (state->confirm == UI_CONFIRM_NONE) {
        return;
    }
    uint32_t secs = (state->confirm_ms_left + 999u) / 1000u;
    if (secs == 0u) {
        secs = 1u;
    } else if (secs > 3u) {
        secs = 3u;
    }
    char *prompt = screen->body[UI_BODY_LINES - 1];
    size_t prompt_cap = sizeof(screen->body[UI_BODY_LINES - 1]);
    switch (state->confirm) {
        case UI_CONFIRM_TARGET_ON:
            (void)snprintf(prompt, prompt_cap,
                           "CONFIRM: PRESS PWR AGAIN FOR TARGET ON (%uS)",
                           (unsigned)secs);
            break;
        case UI_CONFIRM_TARGET_OFF:
            (void)snprintf(prompt, prompt_cap,
                           "CONFIRM: PRESS PWR AGAIN FOR TARGET OFF (%uS)",
                           (unsigned)secs);
            break;
        case UI_CONFIRM_RESET:
            (void)snprintf(prompt, prompt_cap,
                           "CONFIRM: PRESS RST AGAIN FOR RESET PULSE (%uS)",
                           (unsigned)secs);
            break;
        case UI_CONFIRM_NONE:
        default:
            break;
    }
}

void ui_format_screen(const ui_state_t *state, ui_screen_t *screen) {
    if (state == NULL || screen == NULL) {
        return;
    }
    memset(screen, 0, sizeof(*screen));

    ui_page_t page = state->page;
    if (page >= UI_PAGE_COUNT) {
        page = UI_PAGE_DASHBOARD;
    }
    char uptime[9];
    format_uptime(uptime, state->clock_ms);
    const char *title = "UDB-1 DEBUG CONSOLE";
    if (page == UI_PAGE_POWER) {
        title = "UDB-1 POWER STATUS";
    } else if (page == UI_PAGE_MEASURE) {
        title = "UDB-1 MEASUREMENTS";
    } else if (page == UI_PAGE_KEYS) {
        title = "UDB-1 KEYS / INPUTS";
    } else if (page == UI_PAGE_ABOUT) {
        title = "UDB-1 ABOUT";
    } else if (page == UI_PAGE_SETTINGS) {
        title = "UDB-1 SETTINGS";
    }
    (void)snprintf(screen->header[0], sizeof(screen->header[0]), "%.26s", title);
    (void)snprintf(screen->header[1], sizeof(screen->header[1]),
                   "FW %.7s  T+%s", state->fw, uptime);

    if (page == UI_PAGE_POWER) {
        format_power_body(state, screen);
        write_page_footer(screen, page);
        write_feedback(screen, state);
        return;
    }
    if (page == UI_PAGE_MEASURE) {
        format_measure_body(state, screen);
        write_page_footer(screen, page);
        write_feedback(screen, state);
        return;
    }
    if (page == UI_PAGE_KEYS) {
        format_keys_body(state, screen);
        write_page_footer(screen, page);
        write_feedback(screen, state);
        return;
    }
    if (page == UI_PAGE_ABOUT) {
        format_about_body(state, screen);
        write_page_footer(screen, page);
        write_feedback(screen, state);
        return;
    }
    if (page == UI_PAGE_SETTINGS) {
        format_settings_body(state, screen);
        write_page_footer(screen, page);
        write_feedback(screen, state);
        return;
    }

    char target_v[20];
    char target_a[20];
    char ext_v[20];
    char ext_a[20];
    char ext_mode[8];
    char ext_range[8];
    char meas[64];
    format_mv(target_v, sizeof(target_v), state->target_mv);
    format_ma(target_a, sizeof(target_a), state->target_ilim_ma);
    format_mv(ext_v, sizeof(ext_v), state->ext_on ? state->ext.mv : 0u);
    format_ma(ext_a, sizeof(ext_a), state->ext_on ? state->ext.ma : 0u);
    (void)snprintf(ext_mode, sizeof(ext_mode), "%s", state->ext_auto ? "AUTO" : "HIGH");
    (void)snprintf(ext_range, sizeof(ext_range), "%s",
                   state->ext_range_low ? "LOW" : "HIGH");

    (void)snprintf(screen->body[0], sizeof(screen->body[0]),
                   "SOURCE  : %.3s   VTREF: %.3s", source_text(state->source),
                   state->vtref ? "YES" : "NO");

    const char *target_status =
        state->target_fault ? "FAULT" : (state->target_on ? "ON" : "OFF");
    (void)snprintf(screen->body[1], sizeof(screen->body[1]),
                   "TARGET  : %.5s  %.12s  ILIM %.12s", target_status,
                   target_v, target_a);
    format_measure(meas, sizeof(meas), state->have_target, &state->target);
    (void)snprintf(screen->body[2], sizeof(screen->body[2]),
                   "  MEAS  : %.36s", meas);

    const char *ext_status =
        state->ext_fault ? "FAULT" : (state->ext_on ? "ON" : "OFF");
    (void)snprintf(screen->body[3], sizeof(screen->body[3]),
                   "EXT     : %.5s  %.4s   RANGE %.4s", ext_status, ext_mode,
                   ext_range);
    format_measure(meas, sizeof(meas), state->have_ext, &state->ext);
    (void)snprintf(screen->body[4], sizeof(screen->body[4]),
                   "  MEAS  : %.36s", meas);

    format_measure(meas, sizeof(meas), state->have_pd, &state->pd);
    (void)snprintf(screen->body[5], sizeof(screen->body[5]),
                   "INPUT   : %.36s", meas);

    if (state->inputs_ok) {
        (void)snprintf(screen->body[6], sizeof(screen->body[6]),
                       "KEYS    : PWR=%c RST=%c MENU=%c BOOT=%c AUTO=%c",
                       (state->keys_pressed & 0x01u) ? '1' : '0',
                       (state->keys_pressed & 0x02u) ? '1' : '0',
                       (state->keys_pressed & 0x04u) ? '1' : '0',
                       (state->keys_pressed & 0x08u) ? '1' : '0',
                       (state->keys_pressed & 0x10u) ? '1' : '0');
        (void)snprintf(screen->body[7], sizeof(screen->body[7]),
                       "IN_C    : C1=%c C2=%c C3=%c C4=%c",
                       (state->in_c & 0x01u) ? '1' : '0',
                       (state->in_c & 0x02u) ? '1' : '0',
                       (state->in_c & 0x04u) ? '1' : '0',
                       (state->in_c & 0x08u) ? '1' : '0');
    } else {
        (void)snprintf(screen->body[6], sizeof(screen->body[6]), "KEYS    : n/a");
        (void)snprintf(screen->body[7], sizeof(screen->body[7]), "IN_C    : n/a");
    }
    (void)snprintf(screen->body[8], sizeof(screen->body[8]),
                   "BOOT    : BOOT0=%c BOOT1=%c", state->boot0 ? '1' : '0',
                   state->boot1 ? '1' : '0');
    if (state->telemetry_active) {
        (void)snprintf(screen->body[9], sizeof(screen->body[9]),
                       "TELEMETRY: ON %u ms", (unsigned)state->telemetry_interval_ms);
    } else {
        (void)snprintf(screen->body[9], sizeof(screen->body[9]), "TELEMETRY: OFF");
    }
    if (state->buzzer_active) {
        (void)snprintf(screen->body[10], sizeof(screen->body[10]),
                       "BUZZER  : ON %u Hz", (unsigned)state->buzzer_hz);
    } else {
        (void)snprintf(screen->body[10], sizeof(screen->body[10]), "BUZZER  : OFF");
    }
    if (state->target_fault && state->ext_fault) {
        (void)snprintf(screen->body[11], sizeof(screen->body[11]),
                       "FAULTS  : TARGET E_OVERCURRENT, EXT E_OVERCURRENT");
    } else if (state->target_fault) {
        (void)snprintf(screen->body[11], sizeof(screen->body[11]),
                       "FAULTS  : TARGET E_OVERCURRENT");
    } else if (state->ext_fault) {
        (void)snprintf(screen->body[11], sizeof(screen->body[11]),
                       "FAULTS  : EXT E_OVERCURRENT");
    } else {
        (void)snprintf(screen->body[11], sizeof(screen->body[11]), "FAULTS  : NONE");
    }
    (void)snprintf(screen->body[12], sizeof(screen->body[12]), "SERIAL  : %.20s",
                   state->serial);
    write_page_footer(screen, page);
    write_feedback(screen, state);
}

void ui_text_draw_row(uint16_t *buf, int width, int height, const char *text,
                      int scale, uint16_t fg, uint16_t bg) {
    if (buf == NULL || width <= 0 || height <= 0 || scale <= 0 || text == NULL) {
        return;
    }
    for (int i = 0; i < width * height; i++) {
        buf[i] = bg;
    }
    for (int index = 0; text[index] != '\0'; index++) {
        unsigned char ch = (unsigned char)text[index];
        if (ch < UI_FONT_FIRST || ch > UI_FONT_LAST) {
            ch = (unsigned char)'?';
        }
        const uint8_t *glyph = ui_font5x7[ch - UI_FONT_FIRST];
        int cell_x = index * 6 * scale;
        if (cell_x >= width) {
            break;
        }
        for (int col = 0; col < (int)UI_FONT_COLS; col++) {
            for (int row = 0; row <= (int)UI_FONT_ROWS; row++) {
                if ((glyph[col] & (uint8_t)(1u << row)) == 0u) {
                    continue;
                }
                int px = cell_x + col * scale;
                int py = row * scale;
                for (int dy = 0; dy < scale; dy++) {
                    for (int dx = 0; dx < scale; dx++) {
                        int x = px + dx;
                        int y = py + dy;
                        if (x >= 0 && x < width && y >= 0 && y < height) {
                            buf[y * width + x] = fg;
                        }
                    }
                }
            }
        }
    }
}
