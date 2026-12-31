/*
 * main.c - UDB-1 RP2040 firmware entry point (first milestone).
 *
 * Minimal USB-CDC JSONL transport:
 *   - stdio is USB CDC (UART stdio disabled in CMake); nothing but protocol
 *     objects is ever written to stdout
 *   - characters are accumulated into a fixed line buffer and one line is
 *     handed to the shared UDB-CTL core at a time
 *   - while no character is available, the core is ticked so telemetry and
 *     mechanical SOURCE changes are serviced
 *   - an over-long line is discarded and answered with E_ARG "line too long"
 *
 * NO boot banner is printed, so the host can start a JSONL session without
 * having to skip noise. The device enumerates as a USB CDC ACM port; the
 * "control/telemetry" CDC is assumed here (the multi-CDC layout of the full
 * design is a later milestone).
 */
#include <stdbool.h>
#include <stdio.h>
#include <string.h>

#include "pico/stdlib.h"
#include "udb_core.h"
#include "hal_pico.h"
#include "ui_app.h"

static udb_core_t g_core;
static udb_hal_t g_hal;
static char g_line[UDB_LINE_MAX];
static size_t g_line_len;
static bool g_line_overflow;

static void emit_line(void *ctx, const char *line) {
    (void)ctx;
    puts(line);
    fflush(stdout);
}

int main(void) {
    stdio_init_all();

    hal_pico_init(&g_hal);
    udb_core_init(&g_core, &g_hal);
    ui_app_init(&g_core, &g_hal, emit_line, NULL);

    for (;;) {
        int ch = getchar_timeout_us(0);
        if (ch == PICO_ERROR_TIMEOUT) {
            /* Idle: service telemetry / SOURCE interlocks, then poll again
             * (roughly once per millisecond; USB CDC receive is interrupt
             * driven). */
            udb_core_tick(&g_core, emit_line, NULL);
            ui_app_task(&g_core, &g_hal, emit_line, NULL);
            sleep_us(1000);
            continue;
        }
        if (ch == '\n') {
            if (g_line_overflow) {
                /* Hand the core a too-long length; it rejects before parsing. */
                udb_core_handle_line(&g_core, g_line, UDB_LINE_MAX + 1, emit_line, NULL);
            } else {
                udb_core_handle_line(&g_core, g_line, g_line_len, emit_line, NULL);
            }
            g_line_len = 0;
            g_line_overflow = false;
        } else if (ch != '\r') {
            if (g_line_len < UDB_LINE_MAX) {
                g_line[g_line_len++] = (char)ch;
            } else {
                g_line_overflow = true;
            }
        }
    }
    return 0;
}
