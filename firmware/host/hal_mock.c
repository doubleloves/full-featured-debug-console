/*
 * hal_mock.c - deterministic mock HAL for host tests. See hal_mock.h.
 */
#include "hal_mock.h"

#include <string.h>

static bool failing(const udb_mock_t *mock, udb_mock_fail_t which) {
    return (mock->fail_mask & (1u << (unsigned)which)) != 0;
}

static uint32_t mock_now_ms(void *ctx) {
    return ((udb_mock_t *)ctx)->now_ms;
}

static void mock_delay_ms(void *ctx, uint32_t ms) {
    ((udb_mock_t *)ctx)->now_ms += ms;
}

static udb_source_t mock_source(void *ctx) {
    return ((udb_mock_t *)ctx)->source;
}

static int mock_target_set(void *ctx, uint32_t mv, uint32_t ilim_ma) {
    udb_mock_t *mock = (udb_mock_t *)ctx;
    if (failing(mock, UDB_MOCK_FAIL_TARGET_SET)) {
        return -1;
    }
    mock->target_mv = mv;
    mock->target_ilim_ma = ilim_ma;
    return 0;
}

static int mock_target_on(void *ctx) {
    udb_mock_t *mock = (udb_mock_t *)ctx;
    if (failing(mock, UDB_MOCK_FAIL_TARGET_ON)) {
        return -1;
    }
    mock->target_on = true;
    return 0;
}

static int mock_target_off(void *ctx) {
    udb_mock_t *mock = (udb_mock_t *)ctx;
    if (failing(mock, UDB_MOCK_FAIL_TARGET_OFF)) {
        return -1;
    }
    mock->target_on = false;
    return 0;
}

static bool mock_vtref_present(void *ctx) {
    return ((udb_mock_t *)ctx)->vtref;
}

static int mock_ext_on(void *ctx) {
    udb_mock_t *mock = (udb_mock_t *)ctx;
    if (failing(mock, UDB_MOCK_FAIL_EXT_ON)) {
        return -1;
    }
    mock->ext_on = true;
    return 0;
}

static int mock_ext_off(void *ctx) {
    udb_mock_t *mock = (udb_mock_t *)ctx;
    if (failing(mock, UDB_MOCK_FAIL_EXT_OFF)) {
        return -1;
    }
    mock->ext_on = false;
    return 0;
}

static int mock_ext_range_set(void *ctx, udb_range_t range) {
    udb_mock_t *mock = (udb_mock_t *)ctx;
    if (failing(mock, UDB_MOCK_FAIL_EXT_RANGE_SET)) {
        return -1;
    }
    mock->ext_range = (range == UDB_RANGE_LOW) ? UDB_RANGE_LOW : UDB_RANGE_HIGH;
    return 0;
}

static int mock_measure(void *ctx, udb_channel_t channel, udb_range_t range, udb_sample_t *out) {
    udb_mock_t *mock = (udb_mock_t *)ctx;
    if (failing(mock, UDB_MOCK_FAIL_MEASURE) || out == NULL) {
        return -1;
    }
    memset(out, 0, sizeof(*out));
    out->range = UDB_RANGE_HIGH;

    uint32_t mv = 0;
    uint32_t ma = 0;
    if (channel == UDB_CHANNEL_TARGET) {
        if (mock->target_on) {
            mv = mock->target_mv;
            ma = mock->target_load_ma;
        }
    } else if (channel == UDB_CHANNEL_EXT) {
        if (mock->ext_on) {
            mv = mock->ext_mv;
            uint32_t limit = (range == UDB_RANGE_LOW) ? UDB_MOCK_EXT_LOW_RANGE_LIMIT_MA
                                                       : UDB_MOCK_EXT_HIGH_RANGE_LIMIT_MA;
            ma = mock->ext_load_ma;
            if (ma > limit) {
                ma = limit;
            }
        }
        out->range = range;
    } else if (channel == UDB_CHANNEL_PD) {
        mv = mock->pd_mv;
        ma = mock->pd_load_ma;
        if (ma > UDB_MOCK_PD_LIMIT_MA) {
            ma = UDB_MOCK_PD_LIMIT_MA;
        }
    } else {
        return -1;
    }
    out->mv = mv;
    out->ma = ma;
    out->mw = (uint32_t)(((uint64_t)mv * (uint64_t)ma) / 1000u);
    return 0;
}

static int mock_gpio_config(void *ctx, udb_port_t port, uint8_t channel, udb_dir_t dir) {
    udb_mock_t *mock = (udb_mock_t *)ctx;
    if (failing(mock, UDB_MOCK_FAIL_GPIO) || (int)port < 0 || port > UDB_PORT_EXP ||
        channel > 3) {
        return -1;
    }
    mock->gpio_dir[port][channel] = (dir == UDB_DIR_OUT);
    return 0;
}

static int mock_gpio_write(void *ctx, udb_port_t port, uint8_t channel, bool value) {
    udb_mock_t *mock = (udb_mock_t *)ctx;
    if (failing(mock, UDB_MOCK_FAIL_GPIO) || (int)port < 0 || port > UDB_PORT_EXP ||
        channel > 3) {
        return -1;
    }
    mock->gpio_out[port][channel] = value;
    return 0;
}

static int mock_gpio_read(void *ctx, udb_port_t port, uint8_t channel, bool *value) {
    udb_mock_t *mock = (udb_mock_t *)ctx;
    if (failing(mock, UDB_MOCK_FAIL_GPIO) || value == NULL || (int)port < 0 ||
        port > UDB_PORT_EXP || channel > 3) {
        return -1;
    }
    if (mock->gpio_dir[port][channel]) {
        *value = mock->gpio_out[port][channel];
    } else {
        *value = mock->gpio_in[port][channel];
    }
    return 0;
}

static int mock_boot_set(void *ctx, bool boot0, bool boot1) {
    udb_mock_t *mock = (udb_mock_t *)ctx;
    if (failing(mock, UDB_MOCK_FAIL_BOOT)) {
        return -1;
    }
    mock->boot0 = boot0;
    mock->boot1 = boot1;
    return 0;
}

static int mock_reset_assert(void *ctx) {
    udb_mock_t *mock = (udb_mock_t *)ctx;
    if (failing(mock, UDB_MOCK_FAIL_RESET)) {
        return -1;
    }
    mock->reset_asserted = true;
    return 0;
}

static int mock_reset_release(void *ctx) {
    udb_mock_t *mock = (udb_mock_t *)ctx;
    if (failing(mock, UDB_MOCK_FAIL_RESET)) {
        return -1;
    }
    mock->reset_asserted = false;
    return 0;
}

static int mock_buzzer_start(void *ctx, uint32_t hz) {
    udb_mock_t *mock = (udb_mock_t *)ctx;
    if (failing(mock, UDB_MOCK_FAIL_BUZZER) || hz == 0u) {
        return -1;
    }
    mock->buzzer_on = true;
    mock->buzzer_hz = hz;
    return 0;
}

static int mock_buzzer_stop(void *ctx) {
    udb_mock_t *mock = (udb_mock_t *)ctx;
    if (failing(mock, UDB_MOCK_FAIL_BUZZER)) {
        return -1;
    }
    mock->buzzer_on = false;
    mock->buzzer_hz = 0u;
    return 0;
}

static int mock_ui_inputs(void *ctx, uint8_t *keys_pressed, uint8_t *in_c) {
    udb_mock_t *mock = (udb_mock_t *)ctx;
    if (failing(mock, UDB_MOCK_FAIL_UI) || keys_pressed == NULL || in_c == NULL) {
        return -1;
    }
    *keys_pressed = mock->keys_pressed;
    *in_c = mock->in_c;
    return 0;
}

void udb_mock_init(udb_mock_t *mock) {
    memset(mock, 0, sizeof(*mock));
    mock->now_ms = 0;
    mock->source = UDB_SOURCE_OFF;
    mock->vtref = false;
    mock->target_on = false;
    mock->target_mv = 3300;
    mock->target_ilim_ma = 2000;
    mock->target_load_ma = 120; /* 3.3 V * 120 mA = 396 mW */
    mock->ext_on = false;
    mock->ext_range = UDB_RANGE_HIGH;
    mock->ext_mv = 5000;
    mock->ext_load_ma = 100; /* 5 V * 100 mA = 500 mW */
    mock->pd_mv = 15000;
    mock->pd_load_ma = 500; /* 15 V * 500 mA = 7500 mW */
    mock->fail_mask = 0;
    mock->boot0 = false;
    mock->boot1 = false;
    mock->reset_asserted = false;
    mock->buzzer_on = false;
    mock->buzzer_hz = 0u;
    mock->keys_pressed = 0u;
    mock->in_c = 0u;
    for (int port = 0; port < 2; port++) {
        for (int ch = 0; ch < 4; ch++) {
            mock->gpio_dir[port][ch] = false;
            mock->gpio_out[port][ch] = false;
            mock->gpio_in[port][ch] = false;
        }
    }
}

void udb_mock_hal_init(udb_mock_t *mock, udb_hal_t *hal) {
    memset(hal, 0, sizeof(*hal));
    hal->ctx = mock;
    hal->serial = UDB_MOCK_SERIAL;
    hal->now_ms = mock_now_ms;
    hal->delay_ms = mock_delay_ms;
    hal->source = mock_source;
    hal->target_set = mock_target_set;
    hal->target_on = mock_target_on;
    hal->target_off = mock_target_off;
    hal->vtref_present = mock_vtref_present;
    hal->ext_on = mock_ext_on;
    hal->ext_off = mock_ext_off;
    hal->ext_range_set = mock_ext_range_set;
    hal->measure = mock_measure;
    hal->gpio_config = mock_gpio_config;
    hal->gpio_write = mock_gpio_write;
    hal->gpio_read = mock_gpio_read;
    hal->boot_set = mock_boot_set;
    hal->reset_assert = mock_reset_assert;
    hal->reset_release = mock_reset_release;
    hal->buzzer_start = mock_buzzer_start;
    hal->buzzer_stop = mock_buzzer_stop;
    hal->ui_inputs = mock_ui_inputs;
}

bool udb_mock_set_fail(udb_mock_t *mock, const char *name, bool enabled) {
    static const struct {
        const char *name;
        udb_mock_fail_t which;
    } table[] = {
        {"target_set", UDB_MOCK_FAIL_TARGET_SET},
        {"target_on", UDB_MOCK_FAIL_TARGET_ON},
        {"target_off", UDB_MOCK_FAIL_TARGET_OFF},
        {"ext_on", UDB_MOCK_FAIL_EXT_ON},
        {"ext_off", UDB_MOCK_FAIL_EXT_OFF},
        {"ext_range_set", UDB_MOCK_FAIL_EXT_RANGE_SET},
        {"measure", UDB_MOCK_FAIL_MEASURE},
        {"gpio", UDB_MOCK_FAIL_GPIO},
        {"boot", UDB_MOCK_FAIL_BOOT},
        {"reset", UDB_MOCK_FAIL_RESET},
        {"buzzer", UDB_MOCK_FAIL_BUZZER},
        {"ui", UDB_MOCK_FAIL_UI},
    };
    for (size_t i = 0; i < sizeof(table) / sizeof(table[0]); i++) {
        if (strcmp(table[i].name, name) == 0) {
            uint32_t bit = 1u << (unsigned)table[i].which;
            if (enabled) {
                mock->fail_mask |= bit;
            } else {
                mock->fail_mask &= ~bit;
            }
            return true;
        }
    }
    return false;
}
