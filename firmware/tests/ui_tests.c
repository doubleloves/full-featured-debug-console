/*
 * Host tests for ui.c: dashboard formatting, 5x7 text rendering and state
 * capture from a fake HAL. Run with --list / --run <name> like driver_tests.c.
 */
#include "ui.h"

#include <stdio.h>
#include <string.h>

static int g_failures;

#define CHECK(cond)                                                          \
    do {                                                                     \
        if (!(cond)) {                                                       \
            printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond);           \
            g_failures++;                                                    \
        }                                                                    \
    } while (0)

static void check_str(const char *name, const char *got, const char *want) {
    if (strcmp(got, want) != 0) {
        printf("FAIL %s:\n  got : [%s]\n  want: [%s]\n", name, got, want);
        g_failures++;
    }
}

static void defaults_screen(void) {
    ui_state_t state;
    memset(&state, 0, sizeof(state));
    state.source = UDB_SOURCE_OFF;
    state.target_mv = 3300;
    state.target_ilim_ma = 2000;
    state.ext_auto = true;
    state.inputs_ok = true;
    state.clock_ms = 0;
    (void)snprintf(state.fw, sizeof(state.fw), "0.1.0");
    (void)snprintf(state.serial, sizeof(state.serial), "UDB1-MOCK");

    ui_screen_t screen;
    ui_format_screen(&state, &screen);
    check_str("header0", screen.header[0], "UDB-1 DEBUG CONSOLE");
    check_str("header1", screen.header[1], "FW 0.1.0  T+00:00:00");
    check_str("body0", screen.body[0], "SOURCE  : OFF   VTREF: NO");
    check_str("body1", screen.body[1], "TARGET  : OFF  3.300 V  ILIM 2.000 A");
    check_str("body2", screen.body[2], "  MEAS  : --");
    check_str("body3", screen.body[3], "EXT     : OFF  AUTO   RANGE HIGH");
    check_str("body4", screen.body[4], "  MEAS  : --");
    check_str("body5", screen.body[5], "INPUT   : --");
    check_str("body6", screen.body[6], "KEYS    : PWR=0 RST=0 MENU=0 BOOT=0 AUTO=0");
    check_str("body7", screen.body[7], "IN_C    : C1=0 C2=0 C3=0 C4=0");
    check_str("body8", screen.body[8], "BOOT    : BOOT0=0 BOOT1=0");
    check_str("body9", screen.body[9], "TELEMETRY: OFF");
    check_str("body10", screen.body[10], "BUZZER  : OFF");
    check_str("body11", screen.body[11], "FAULTS  : NONE");
    check_str("body12", screen.body[12], "SERIAL  : UDB1-MOCK");
    check_str("body13", screen.body[13], "PAGE    : DASHBOARD (MENU=NEXT)");
    for (int i = 14; i < UI_BODY_LINES; i++) {
        CHECK(screen.body[i][0] == '\0');
    }
}

static void fill_active_state(ui_state_t *state) {
    memset(state, 0, sizeof(*state));
    state->clock_ms = 3661000u; /* 01:01:01 */
    state->source = UDB_SOURCE_INT;
    state->vtref = true;
    state->target_on = true;
    state->target_mv = 3300;
    state->target_ilim_ma = 2000;
    state->ext_on = true;
    state->ext_auto = false;
    state->ext_range_low = true;
    state->telemetry_active = true;
    state->telemetry_interval_ms = 100;
    state->boot0 = true;
    state->buzzer_active = true;
    state->buzzer_hz = 2700;
    state->inputs_ok = true;
    state->keys_pressed = 0x15;
    state->in_c = 0x0A;
    state->have_pd = true;
    state->pd = (udb_sample_t){15000, 500, 7500, UDB_RANGE_HIGH};
    state->have_target = true;
    state->target = (udb_sample_t){3300, 1200, 3960, UDB_RANGE_HIGH};
    state->have_ext = true;
    state->ext = (udb_sample_t){5000, 100, 500, UDB_RANGE_LOW};
    (void)snprintf(state->fw, sizeof(state->fw), "0.1.0");
    (void)snprintf(state->serial, sizeof(state->serial), "UDB1-0123456789ABCD");
}

static void active_screen(void) {
    ui_state_t state;
    fill_active_state(&state);
    ui_screen_t screen;
    ui_format_screen(&state, &screen);
    check_str("header1", screen.header[1], "FW 0.1.0  T+01:01:01");
    check_str("body0", screen.body[0], "SOURCE  : INT   VTREF: YES");
    check_str("body1", screen.body[1], "TARGET  : ON  3.300 V  ILIM 2.000 A");
    check_str("body2", screen.body[2], "  MEAS  : 3.300 V  1.200 A  3.960 W");
    check_str("body3", screen.body[3], "EXT     : ON  HIGH   RANGE LOW");
    check_str("body4", screen.body[4], "  MEAS  : 5.000 V  0.100 A  0.500 W");
    check_str("body5", screen.body[5], "INPUT   : 15.000 V  0.500 A  7.500 W");
    check_str("body6", screen.body[6], "KEYS    : PWR=1 RST=0 MENU=1 BOOT=0 AUTO=1");
    check_str("body7", screen.body[7], "IN_C    : C1=0 C2=1 C3=0 C4=1");
    check_str("body8", screen.body[8], "BOOT    : BOOT0=1 BOOT1=0");
    check_str("body9", screen.body[9], "TELEMETRY: ON 100 ms");
    check_str("body10", screen.body[10], "BUZZER  : ON 2700 Hz");
    check_str("body11", screen.body[11], "FAULTS  : NONE");
    check_str("body12", screen.body[12], "SERIAL  : UDB1-0123456789ABCD");
}

static void faults_and_inactive_inputs(void) {
    ui_state_t state;
    memset(&state, 0, sizeof(state));
    state.source = UDB_SOURCE_EXT;
    state.target_mv = 3300;
    state.target_ilim_ma = 1000;
    state.target_fault = true;
    state.ext_fault = true;
    state.ext_auto = true;
    state.ext_range_low = true;
    state.inputs_ok = false;
    (void)snprintf(state.fw, sizeof(state.fw), "0.1.0");
    (void)snprintf(state.serial, sizeof(state.serial), "UDB1-TEST");

    ui_screen_t screen;
    ui_format_screen(&state, &screen);
    check_str("body0", screen.body[0], "SOURCE  : EXT   VTREF: NO");
    check_str("body1", screen.body[1], "TARGET  : FAULT  3.300 V  ILIM 1.000 A");
    check_str("body3", screen.body[3], "EXT     : FAULT  AUTO   RANGE LOW");
    check_str("body6", screen.body[6], "KEYS    : n/a");
    check_str("body7", screen.body[7], "IN_C    : n/a");
    check_str("body11", screen.body[11],
              "FAULTS  : TARGET E_OVERCURRENT, EXT E_OVERCURRENT");
    check_str("body12", screen.body[12], "SERIAL  : UDB1-TEST");
}

static void power_page(void) {
    ui_state_t state;
    fill_active_state(&state);
    state.page = UI_PAGE_POWER;
    ui_screen_t screen;
    ui_format_screen(&state, &screen);
    check_str("header0", screen.header[0], "UDB-1 POWER STATUS");
    check_str("body0", screen.body[0], "SOURCE  : INT   VTREF: YES");
    check_str("body1", screen.body[1], "TARGET  : ON  3.300 V  ILIM 2.000 A");
    check_str("body2", screen.body[2], "TARGET F: NONE");
    check_str("body3", screen.body[3], "TARGET M: 3.300 V  1.200 A  3.960 W");
    check_str("body4", screen.body[4], "EXT     : ON  HIGH   RANGE LOW");
    check_str("body5", screen.body[5], "EXT F   : NONE");
    check_str("body6", screen.body[6], "EXT M   : 5.000 V  0.100 A  0.500 W");
    check_str("body7", screen.body[7], "INPUT   : 15.000 V  0.500 A  7.500 W");
    check_str("body8", screen.body[8], "TELEMETRY: ON 100 ms");
    check_str("body9", screen.body[9], "BUZZER  : ON 2700 Hz");
    check_str("body10", screen.body[10], "SAMPLE  : PD=1 TARGET=1 EXT=1");
    check_str("body11", screen.body[11], "BOOT    : BOOT0=1 BOOT1=0");
    check_str("body13", screen.body[13], "PAGE    : POWER (MENU=NEXT)");
}

static void measure_page(void) {
    ui_state_t state;
    fill_active_state(&state);
    state.page = UI_PAGE_MEASURE;
    ui_screen_t screen;
    ui_format_screen(&state, &screen);
    check_str("header0", screen.header[0], "UDB-1 MEASUREMENTS");
    check_str("body0", screen.body[0], "LATEST SNAPSHOT (V / A / W)");
    check_str("body1", screen.body[1], "PD     : 15.000 V  0.500 A  7.500 W");
    check_str("body2", screen.body[2], "TARGET : 3.300 V  1.200 A  3.960 W");
    check_str("body3", screen.body[3], "EXT    : 5.000 V  0.100 A  0.500 W");
    check_str("body5", screen.body[5], "SAMPLE  : PD=1 TARGET=1 EXT=1");
    check_str("body6", screen.body[6], "EXT     : HIGH  RANGE LOW");
    check_str("body7", screen.body[7], "TELEMETRY: ON 100 ms");
    check_str("body8", screen.body[8], "BUZZER  : ON 2700 Hz");
    check_str("body9", screen.body[9], "FAULTS  : NONE");
    check_str("body10", screen.body[10], "NOTE    : latest sample per channel");
    check_str("body11", screen.body[11], "SERIAL  : UDB1-0123456789ABCD");
    check_str("body13", screen.body[13], "PAGE    : MEASURE (MENU=NEXT)");
}

static void keys_page(void) {
    ui_state_t state;
    memset(&state, 0, sizeof(state));
    state.page = UI_PAGE_KEYS;
    state.inputs_ok = true;
    state.keys_pressed = 0x15;
    state.in_c = 0x0A;
    state.boot0 = true;
    state.telemetry_active = true;
    state.telemetry_interval_ms = 100;
    state.buzzer_active = true;
    state.buzzer_hz = 2700;
    state.target_fault = true;
    (void)snprintf(state.fw, sizeof(state.fw), "0.1.0");
    (void)snprintf(state.serial, sizeof(state.serial), "UDB1-KEYS");

    ui_screen_t screen;
    ui_format_screen(&state, &screen);
    check_str("header0", screen.header[0], "UDB-1 KEYS / INPUTS");
    check_str("body0", screen.body[0], "KEYS    : PWR=1 RST=0 MENU=1 BOOT=0 AUTO=1");
    check_str("body1", screen.body[1], "IN_C    : C1=0 C2=1 C3=0 C4=1");
    check_str("body2", screen.body[2], "BOOT    : BOOT0=1 BOOT1=0");
    check_str("body3", screen.body[3], "RAW     : keys=0x15 in_c=0x0A");
    check_str("body5", screen.body[5], "MENU    : next page");
    check_str("body6", screen.body[6], "PWR/RST/BOOT/AUTO: actions");
    check_str("body8", screen.body[8], "TELEMETRY: ON 100 ms");
    check_str("body9", screen.body[9], "BUZZER  : ON 2700 Hz");
    check_str("body10", screen.body[10], "FAULTS  : TARGET E_OVERCURRENT");
    check_str("body11", screen.body[11], "SERIAL  : UDB1-KEYS");
    check_str("body13", screen.body[13], "PAGE    : KEYS (MENU=NEXT)");
    CHECK(screen.body[4][0] == '\0' && screen.body[12][0] == '\0');
}

static void about_page(void) {
    ui_state_t state;
    memset(&state, 0, sizeof(state));
    state.page = UI_PAGE_ABOUT;
    (void)snprintf(state.fw, sizeof(state.fw), "0.1.0");
    (void)snprintf(state.serial, sizeof(state.serial), "UDB1-ABOUT");

    ui_screen_t screen;
    ui_format_screen(&state, &screen);
    check_str("header0", screen.header[0], "UDB-1 ABOUT");
    check_str("body0", screen.body[0], "FIRMWARE : 0.1.0");
    check_str("body1", screen.body[1], "PROTOCOL : UDB-CTL/1");
    check_str("body2", screen.body[2], "HARDWARE : UDB-1");
    check_str("body3", screen.body[3], "MCU      : RP2040 QFN-56");
    check_str("body4", screen.body[4], "FLASH    : W25Q16JV 2MB");
    check_str("body5", screen.body[5], "DISPLAY  : ST7789V 320x240");
    check_str("body6", screen.body[6], "I2C      : U57+U33+U11..13");
    check_str("body7", screen.body[7], "UI       : 3 pages / 5x7 font");
    check_str("body8", screen.body[8], "SERIAL   : UDB1-ABOUT");
    check_str("body10", screen.body[10], "MENU    : next page");
    check_str("body11", screen.body[11], "PWR/RST/BOOT/AUTO: actions");
    check_str("body13", screen.body[13], "PAGE    : ABOUT (MENU=NEXT)");
}

static void page_cycle(void) {
    ui_page_t page = UI_PAGE_DASHBOARD;
    check_str("name0", ui_page_name(page), "DASHBOARD");
    page = ui_page_next(page);
    check_str("name1", ui_page_name(page), "POWER");
    page = ui_page_next(page);
    check_str("name2", ui_page_name(page), "MEASURE");
    page = ui_page_next(page);
    check_str("name3", ui_page_name(page), "KEYS");
    page = ui_page_next(page);
    check_str("name4", ui_page_name(page), "ABOUT");
    page = ui_page_next(page);
    check_str("name5", ui_page_name(page), "SETTINGS");
    page = ui_page_next(page);
    CHECK(page == UI_PAGE_DASHBOARD);
    check_str("invalid", ui_page_name((ui_page_t)99), "DASHBOARD");
    CHECK(ui_page_next((ui_page_t)99) == UI_PAGE_DASHBOARD);
}

static void settings_page(void) {
    ui_state_t state;
    memset(&state, 0, sizeof(state));
    state.page = UI_PAGE_SETTINGS;
    state.backlight_percent = 75;
    (void)snprintf(state.fw, sizeof(state.fw), "0.1.0");
    (void)snprintf(state.serial, sizeof(state.serial), "UDB1-SET");
    ui_screen_t screen;
    ui_format_screen(&state, &screen);
    check_str("header0", screen.header[0], "UDB-1 SETTINGS");
    check_str("body0", screen.body[0], "APPEARANCE");
    check_str("body1", screen.body[1], "BACKLIGHT: 75 % (25/50/75/100)");
    check_str("body2", screen.body[2], "DISPLAY  : ST7789V 320x240");
    check_str("body3", screen.body[3], "FONT     : classic 5x7");
    check_str("body4", screen.body[4], "REFRESH  : 250 ms");
    check_str("body5", screen.body[5], "KEY POLL : 50 ms / 2-sample");
    check_str("body7", screen.body[7], "PAGES    : 6");
    check_str("body8", screen.body[8], "MENU    : next page");
    check_str("body9", screen.body[9], "AUTO    : brightness on this page");
    check_str("body10", screen.body[10], "PWR/RST/BOOT: global actions");
    check_str("body12", screen.body[12], "SERIAL  : UDB1-SET");
    check_str("body13", screen.body[13], "PAGE    : SETTINGS (MENU=NEXT)");
}

static void text_render_a_glyph(void) {
    uint16_t buf[6 * 8];
    const uint16_t fg = 0xF800;
    const uint16_t bg = 0x001F;
    ui_text_draw_row(buf, 6, 8, "A", 1, fg, bg);
    CHECK(buf[0 * 6 + 0] == bg); /* A col0 is 0x7C: bits 2..6 */
    CHECK(buf[0 * 6 + 1] == bg);
    CHECK(buf[2 * 6 + 0] == fg);
    CHECK(buf[6 * 6 + 0] == fg);
    CHECK(buf[1 * 6 + 1] == fg); /* col1 = 0x12: bits 1,4 */
    CHECK(buf[4 * 6 + 1] == fg);
    CHECK(buf[0 * 6 + 2] == fg); /* col2 = 0x11: bits 0,4 */
    CHECK(buf[4 * 6 + 2] == fg);
    CHECK(buf[7 * 6 + 0] == bg); /* row 7 is spacing */
    CHECK(buf[3 * 6 + 5] == bg); /* column 5 is spacing */
}

static void text_scale_fallback_and_clip(void) {
    uint16_t buf[UI_WIDTH * 16];
    const uint16_t fg = 0xFFFF;
    const uint16_t bg = 0x0000;
    ui_text_draw_row(buf, UI_WIDTH, 16, "UDB", 2, fg, bg);
    int fg_count = 0;
    for (int i = 0; i < UI_WIDTH * 16; i++) {
        if (buf[i] == fg) {
            fg_count++;
        }
    }
    CHECK(fg_count > 0);
    CHECK(buf[0] == fg); /* U col0 = 0x3F, scaled 2x */
    CHECK(buf[1] == fg);
    CHECK(buf[UI_WIDTH] == fg);
    CHECK(buf[UI_WIDTH + 2] == bg); /* col1 of U is 0x40 (row 6 only) */

    uint16_t a[6 * 8];
    uint16_t b[6 * 8];
    ui_text_draw_row(a, 6, 8, "\001abc", 1, fg, bg);
    ui_text_draw_row(b, 6, 8, "?abc", 1, fg, bg);
    CHECK(memcmp(a, b, sizeof(a)) == 0);

    uint16_t clip[12 * 8 + 1];
    clip[12 * 8] = 0x1234;
    ui_text_draw_row(clip, 12, 8, "ABCDEFGHIJ", 1, fg, bg);
    CHECK(clip[12 * 8] == 0x1234);
}

typedef struct {
    udb_sample_t pd;
    udb_sample_t target;
    udb_sample_t ext;
    uint8_t keys;
    uint8_t in_c;
} fake_ctx_t;

static uint32_t fake_now(void *ctx) {
    (void)ctx;
    return 3661000u;
}

static udb_source_t fake_source(void *ctx) {
    (void)ctx;
    return UDB_SOURCE_INT;
}

static bool fake_vtref(void *ctx) {
    (void)ctx;
    return true;
}

static int fake_measure(void *ctx, udb_channel_t channel, udb_range_t range,
                        udb_sample_t *out) {
    fake_ctx_t *fake = (fake_ctx_t *)ctx;
    if (channel == UDB_CHANNEL_PD) {
        *out = fake->pd;
    } else if (channel == UDB_CHANNEL_TARGET) {
        *out = fake->target;
    } else if (channel == UDB_CHANNEL_EXT) {
        *out = fake->ext;
    } else {
        return -1;
    }
    out->range = range;
    return 0;
}

static int fake_ui_inputs(void *ctx, uint8_t *keys, uint8_t *in_c) {
    fake_ctx_t *fake = (fake_ctx_t *)ctx;
    *keys = fake->keys;
    *in_c = fake->in_c;
    return 0;
}

static void capture_state_from_fakes(void) {
    fake_ctx_t fake;
    memset(&fake, 0, sizeof(fake));
    fake.pd = (udb_sample_t){15000, 500, 7500, UDB_RANGE_HIGH};
    fake.target = (udb_sample_t){3300, 1200, 3960, UDB_RANGE_HIGH};
    fake.ext = (udb_sample_t){5000, 100, 500, UDB_RANGE_LOW};
    fake.keys = 0x15;
    fake.in_c = 0x0A;

    udb_hal_t hal;
    memset(&hal, 0, sizeof(hal));
    hal.ctx = &fake;
    hal.serial = "UDB1-FAKE";
    hal.now_ms = fake_now;
    hal.source = fake_source;
    hal.vtref_present = fake_vtref;
    hal.measure = fake_measure;
    hal.ui_inputs = fake_ui_inputs;

    udb_core_t core;
    memset(&core, 0, sizeof(core));
    core.target_on = true;
    core.target_mv = 3300;
    core.target_ilim_ma = 2000;
    core.ext_on = true;
    core.range_mode = UDB_RANGE_MODE_AUTO;
    core.ext_range = UDB_RANGE_LOW;
    core.telemetry_active = true;
    core.telemetry_interval_ms = 100;
    core.boot0 = true;
    core.buzzer_active = true;
    core.buzzer_hz = 2700;

    ui_state_t state;
    ui_capture_state(&state, &core, &hal);
    CHECK(state.clock_ms == 3661000u);
    CHECK(state.source == UDB_SOURCE_INT);
    CHECK(state.vtref);
    CHECK(state.target_on && state.target_mv == 3300 && state.target_ilim_ma == 2000);
    CHECK(state.ext_on && state.ext_auto && state.ext_range_low);
    CHECK(state.telemetry_active && state.telemetry_interval_ms == 100);
    CHECK(state.boot0 && !state.boot1);
    CHECK(state.buzzer_active && state.buzzer_hz == 2700);
    CHECK(state.inputs_ok && state.keys_pressed == 0x15 && state.in_c == 0x0A);
    CHECK(state.have_pd && state.pd.ma == 500 && state.pd.mw == 7500);
    CHECK(state.have_target && state.target.ma == 1200 && state.target.mw == 3960);
    CHECK(state.have_ext && state.ext.ma == 100 && state.ext.mw == 500);
    check_str("serial", state.serial, "UDB1-FAKE");
    check_str("fw", state.fw, "0.1.0");

    core.target_on = false;
    core.ext_on = false;
    ui_capture_state(&state, &core, &hal);
    CHECK(!state.have_target && !state.have_ext);
    CHECK(state.have_pd);
}

typedef struct {
    const char *name;
    void (*fn)(void);
} test_case_t;

static const test_case_t g_tests[] = {
    {"defaults_screen", defaults_screen},
    {"active_screen", active_screen},
    {"faults_and_inactive_inputs", faults_and_inactive_inputs},
    {"power_page", power_page},
    {"measure_page", measure_page},
    {"keys_page", keys_page},
    {"about_page", about_page},
    {"settings_page", settings_page},
    {"page_cycle", page_cycle},
    {"text_render_a_glyph", text_render_a_glyph},
    {"text_scale_fallback_and_clip", text_scale_fallback_and_clip},
    {"capture_state_from_fakes", capture_state_from_fakes},
};

static int run_case(const test_case_t *test) {
    g_failures = 0;
    test->fn();
    printf("%s - %s\n", g_failures == 0 ? "ok" : "not ok", test->name);
    return g_failures == 0 ? 0 : 1;
}

int main(int argc, char **argv) {
    size_t count = sizeof(g_tests) / sizeof(g_tests[0]);
    if (argc == 2 && strcmp(argv[1], "--list") == 0) {
        for (size_t i = 0; i < count; i++) {
            puts(g_tests[i].name);
        }
        return 0;
    }
    if (argc == 3 && strcmp(argv[1], "--run") == 0) {
        for (size_t i = 0; i < count; i++) {
            if (strcmp(g_tests[i].name, argv[2]) == 0) {
                return run_case(&g_tests[i]);
            }
        }
        fprintf(stderr, "unknown ui test: %s\n", argv[2]);
        return 2;
    }
    if (argc != 1) {
        fprintf(stderr, "usage: %s [--list | --run <name>]\n", argv[0]);
        return 2;
    }
    int failed = 0;
    printf("TAP version 13\n1..%zu\n", count);
    for (size_t i = 0; i < count; i++) {
        if (run_case(&g_tests[i]) != 0) {
            failed++;
        }
    }
    printf("# %zu ui tests, %d failed\n", count, failed);
    return failed == 0 ? 0 : 1;
}
