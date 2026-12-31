/*
 * host/main.c - host JSONL harness around the real protocol core + mock HAL.
 *
 * stdin/stdout speak the same UDB-CTL JSONL protocol as the RP2040 firmware
 * (stdout carries only protocol objects; diagnostics go to stderr).
 *
 * Test-only controls are lines beginning with '@' and are never understood by
 * the firmware build:
 *
 *   @source off|int|ext       move the simulated mechanical SOURCE switch
 *   @vtref 0|1                external VTREF present/absent
 *   @load target|ext|pd <ma>  set simulated load current (mA)
 *   @extmv <mv>               set external supply voltage (mV)
 *   @pdmv <mv>                set PD input voltage (mV)
 *   @pin ctrl|exp <ch> 0|1    set the input-pin level for GPIO ch 0..3
 *   @keys <mask>              set MCP23017 key mask (bits 0..4, 1 = pressed)
 *   @inc <mask>               set IN_C1..4 raw levels (bits 0..3)
 *   @uiaction pwr|rst|auto|boot  perform a local UI key action
 *   @fail <op> 0|1            inject a HAL failure; op is target_set, target_on,
 *                             target_off, ext_on, ext_off, ext_range_set,
 *                             measure, gpio, boot, reset, buzzer or ui
 *   @advance <ms>             advance the virtual clock 1 ms at a time,
 *                             ticking the core (drives telemetry deterministically)
 *
 * Control lines themselves produce no protocol response. Tests use a normal
 * request (e.g. info) as a barrier to collect events produced by a control.
 */
#define _POSIX_C_SOURCE 200809L

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "hal_mock.h"
#include "udb_core.h"

static udb_core_t g_core;
static udb_mock_t g_mock;
static udb_hal_t g_hal;

static void emit_line(void *ctx, const char *line) {
    (void)ctx;
    puts(line);
    fflush(stdout);
}

static bool parse_source_token(const char *text, udb_source_t *out) {
    if (strcmp(text, "off") == 0) {
        *out = UDB_SOURCE_OFF;
    } else if (strcmp(text, "int") == 0) {
        *out = UDB_SOURCE_INT;
    } else if (strcmp(text, "ext") == 0) {
        *out = UDB_SOURCE_EXT;
    } else {
        return false;
    }
    return true;
}

static bool parse_port_token(const char *text, int *out) {
    if (strcmp(text, "ctrl") == 0) {
        *out = UDB_PORT_CTRL;
    } else if (strcmp(text, "exp") == 0) {
        *out = UDB_PORT_EXP;
    } else {
        return false;
    }
    return true;
}

/* Returns true when the control line was valid. */
static bool handle_control(char *line) {
    char cmd[32];
    if (sscanf(line, "@%31s", cmd) != 1) {
        return false;
    }
    if (strcmp(cmd, "advance") == 0) {
        long ms = 0;
        if (sscanf(line, "@advance %ld", &ms) != 1 || ms < 0 || ms > 600000) {
            return false;
        }
        for (long i = 0; i < ms; i++) {
            g_mock.now_ms++;
            udb_core_tick(&g_core, emit_line, NULL);
        }
        return true;
    }
    if (strcmp(cmd, "source") == 0) {
        char token[32];
        udb_source_t source;
        if (sscanf(line, "@source %31s", token) != 1 || !parse_source_token(token, &source)) {
            return false;
        }
        g_mock.source = source;
    } else if (strcmp(cmd, "vtref") == 0) {
        long value = 0;
        if (sscanf(line, "@vtref %ld", &value) != 1 || (value != 0 && value != 1)) {
            return false;
        }
        g_mock.vtref = (value != 0);
    } else if (strcmp(cmd, "load") == 0) {
        char channel[32];
        long ma = 0;
        if (sscanf(line, "@load %31s %ld", channel, &ma) != 2 || ma < 0 || ma > 100000) {
            return false;
        }
        if (strcmp(channel, "target") == 0) {
            g_mock.target_load_ma = (uint32_t)ma;
        } else if (strcmp(channel, "ext") == 0) {
            g_mock.ext_load_ma = (uint32_t)ma;
        } else if (strcmp(channel, "pd") == 0) {
            g_mock.pd_load_ma = (uint32_t)ma;
        } else {
            return false;
        }
    } else if (strcmp(cmd, "extmv") == 0) {
        long mv = 0;
        if (sscanf(line, "@extmv %ld", &mv) != 1 || mv < 0 || mv > 30000) {
            return false;
        }
        g_mock.ext_mv = (uint32_t)mv;
    } else if (strcmp(cmd, "pdmv") == 0) {
        long mv = 0;
        if (sscanf(line, "@pdmv %ld", &mv) != 1 || mv < 0 || mv > 30000) {
            return false;
        }
        g_mock.pd_mv = (uint32_t)mv;
    } else if (strcmp(cmd, "pin") == 0) {
        char port_text[32];
        long channel = 0;
        long value = 0;
        int port = 0;
        if (sscanf(line, "@pin %31s %ld %ld", port_text, &channel, &value) != 3 ||
            !parse_port_token(port_text, &port) || channel < 0 || channel > 3 ||
            (value != 0 && value != 1)) {
            return false;
        }
        g_mock.gpio_in[port][channel] = (value != 0);
    } else if (strcmp(cmd, "keys") == 0) {
        long mask = 0;
        if (sscanf(line, "@keys %ld", &mask) != 1 || mask < 0 || mask > 0x1F) {
            return false;
        }
        g_mock.keys_pressed = (uint8_t)mask;
    } else if (strcmp(cmd, "inc") == 0) {
        long mask = 0;
        if (sscanf(line, "@inc %ld", &mask) != 1 || mask < 0 || mask > 0x0F) {
            return false;
        }
        g_mock.in_c = (uint8_t)mask;
    } else if (strcmp(cmd, "uiaction") == 0) {
        char action[16];
        if (sscanf(line, "@uiaction %15s", action) != 1) {
            return false;
        }
        udb_ui_action_t act;
        if (strcmp(action, "pwr") == 0) {
            act = UDB_UI_ACTION_PWR_TOGGLE;
        } else if (strcmp(action, "rst") == 0) {
            act = UDB_UI_ACTION_RESET_PULSE;
        } else if (strcmp(action, "auto") == 0) {
            act = UDB_UI_ACTION_AUTO_TOGGLE;
        } else if (strcmp(action, "boot") == 0) {
            act = UDB_UI_ACTION_BOOT_TOGGLE;
        } else {
            return false;
        }
        (void)udb_core_ui_action(&g_core, act, emit_line, NULL);
    } else if (strcmp(cmd, "fail") == 0) {
        char op[32];
        long value = 0;
        if (sscanf(line, "@fail %31s %ld", op, &value) != 2 || (value != 0 && value != 1) ||
            !udb_mock_set_fail(&g_mock, op, value != 0)) {
            return false;
        }
    } else {
        return false;
    }
    /* Let SOURCE changes (and any telemetry that became due) be processed
     * immediately, like a real main loop would. */
    udb_core_tick(&g_core, emit_line, NULL);
    return true;
}

int main(void) {
    udb_mock_init(&g_mock);
    udb_mock_hal_init(&g_mock, &g_hal);
    udb_core_init(&g_core, &g_hal);

    char *line = NULL;
    size_t capacity = 0;
    ssize_t length;
    while ((length = getline(&line, &capacity, stdin)) != -1) {
        while (length > 0 && (line[length - 1] == '\n' || line[length - 1] == '\r')) {
            length--;
        }
        line[length] = '\0';
        if (line[0] == '@') {
            if (!handle_control(line)) {
                fprintf(stderr, "udb_host: bad control line: %s\n", line);
            }
            continue;
        }
        udb_core_handle_line(&g_core, line, (size_t)length, emit_line, NULL);
    }
    free(line);
    return 0;
}
