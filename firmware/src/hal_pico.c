/*
 * hal_pico.c - RP2040 HAL for the first UDB-1 firmware milestone.
 *
 * What is REAL in this file (on the RP2040):
 *   - 1 ms clock and blocking delay from the Pico SDK
 *   - SOURCE mechanical-switch sense pins (placeholder assignment, pull-downs;
 *     unknown/contradictory states map to OFF)
 *   - external-VTREF sense pin (placeholder; must be wired external-only)
 *   - placeholder target / external enable GPIOs and external range-select
 *     GPIO, driven low at boot
 *   - J14 "exp" GPIO0-3 as real RP2040 GPIOs (high-Z inputs at boot,
 *     configurable direction, write/read back)
 *   - serial number derived from the RP2040 unique board id
 *
 * What is a PLACEHOLDER / NOT YET REAL:
 *   - the pin numbers in udb_pins.h (schematic not frozen)
 *   - target voltage selection and current-limit DAC/PWM: tracked only as
 *     configuration state until the power stage is frozen
 *   - current/voltage measurements: no INA226/INA228 or ADC driver yet, so
 *     measure() always fails. measure.read therefore returns E_HW on hardware,
 *     and telemetry channels are reported as null. The host-tested protocol
 *     and state machine are unaffected.
 *   - J12 "ctrl" GPIO0-3 via MCP23017: no I2C driver yet, so gpio commands on
 *     port ctrl return E_HW on hardware.
 *   - eFuse/PTC/over-current handling, fault latching, discharge timing,
 *     SOURCE=PD/5V-only power budgeting: not part of this milestone.
 *
 * Everything protocol/state related is shared verbatim with the host build;
 * this file only maps the HAL vtable onto the Pico SDK.
 */
#include "hal_pico.h"

#include <stdio.h>
#include <string.h>

#include "pico/stdlib.h"
#include "pico/unique_id.h"
#include "udb_pins.h"

typedef struct {
    bool target_on;
    uint32_t target_mv;
    uint32_t target_ilim_ma;
    bool ext_on;
    udb_range_t ext_range;
    char serial[24];
} hal_pico_state_t;

static hal_pico_state_t s;

static uint32_t pico_now_ms(void *ctx) {
    (void)ctx;
    return (uint32_t)to_ms_since_boot(get_absolute_time());
}

static void pico_delay_ms(void *ctx, uint32_t ms) {
    (void)ctx;
    sleep_ms(ms);
}

static udb_source_t pico_source(void *ctx) {
    (void)ctx;
    bool int_selected = gpio_get(UDB_PIN_SOURCE_INT);
    bool ext_selected = gpio_get(UDB_PIN_SOURCE_EXT);
    if (int_selected && !ext_selected) {
        return UDB_SOURCE_INT;
    }
    if (ext_selected && !int_selected) {
        return UDB_SOURCE_EXT;
    }
    /* Both high, both low, or floating: fail safe. */
    return UDB_SOURCE_OFF;
}

/* Target voltage select / current limit are not wired yet; remember the
 * requested configuration. The enable pins below are real GPIO writes. */
static int pico_target_set(void *ctx, uint32_t mv, uint32_t ilim_ma) {
    (void)ctx;
    s.target_mv = mv;
    s.target_ilim_ma = ilim_ma;
    return 0;
}

static int pico_target_on(void *ctx) {
    (void)ctx;
    gpio_put(UDB_PIN_TARGET_EN, 1);
    s.target_on = true;
    return 0;
}

static int pico_target_off(void *ctx) {
    (void)ctx;
    gpio_put(UDB_PIN_TARGET_EN, 0);
    s.target_on = false;
    return 0;
}

static bool pico_vtref_present(void *ctx) {
    (void)ctx;
    return gpio_get(UDB_PIN_VTREF_SENSE);
}

static int pico_ext_on(void *ctx) {
    (void)ctx;
    gpio_put(UDB_PIN_EXT_EN, 1);
    s.ext_on = true;
    return 0;
}

static int pico_ext_off(void *ctx) {
    (void)ctx;
    gpio_put(UDB_PIN_EXT_EN, 0);
    s.ext_on = false;
    return 0;
}

static int pico_ext_range_set(void *ctx, udb_range_t range) {
    (void)ctx;
    s.ext_range = (range == UDB_RANGE_LOW) ? UDB_RANGE_LOW : UDB_RANGE_HIGH;
    gpio_put(UDB_PIN_EXT_RANGE_LOW, (s.ext_range == UDB_RANGE_LOW) ? 1 : 0);
    return 0;
}

/*
 * TODO(integration, not wired): host-tested INA226 driver = src/udb_ina226.c
 * over udb_i2c.h. Wire it here only after the board pin map and I2C bus/power
 * monitor addresses are frozen; see firmware/README.md "I2C driver integration
 * notes". UDB-1's external-supply monitors are INA228 (not covered by the
 * INA226 driver). Until then this stub reports every channel unavailable so
 * the core returns E_HW / null telemetry rather than fake readings.
 */
static int pico_measure(void *ctx, udb_channel_t channel, udb_range_t range,
                        udb_sample_t *out) {
    (void)ctx;
    (void)channel;
    (void)range;
    (void)out;
    return -1;
}

static int pico_gpio_config(void *ctx, udb_port_t port, uint8_t channel, udb_dir_t dir) {
    (void)ctx;
    if (port != UDB_PORT_EXP || channel > 3) {
        /* TODO(integration, not wired): J12 ctrl GPIO0-3 is an MCP23017; the
         * host-tested driver is src/udb_mcp23017.c over udb_i2c.h. Enable it
         * once the RP2040 I2C bus backend and board address are frozen; see
         * firmware/README.md "I2C driver integration notes". */
        return -1;
    }
    uint pin = UDB_PIN_GPIO_EXP(channel);
    /* Do NOT gpio_init() here: it clears the output latch. Re-configuring an
     * output as output must preserve its level (the core keeps the latch
     * state), while in->out has already been driven low by the core. */
    gpio_set_function(pin, GPIO_FUNC_SIO);
    gpio_set_pulls(pin, false, false);
    gpio_set_dir(pin, (dir == UDB_DIR_OUT) ? GPIO_OUT : GPIO_IN);
    return 0;
}

static int pico_gpio_write(void *ctx, udb_port_t port, uint8_t channel, bool value) {
    (void)ctx;
    if (port != UDB_PORT_EXP || channel > 3) {
        return -1;
    }
    gpio_put(UDB_PIN_GPIO_EXP(channel), value ? 1 : 0);
    return 0;
}

static int pico_gpio_read(void *ctx, udb_port_t port, uint8_t channel, bool *value) {
    (void)ctx;
    if (port != UDB_PORT_EXP || channel > 3 || value == NULL) {
        return -1;
    }
    *value = gpio_get(UDB_PIN_GPIO_EXP(channel));
    return 0;
}

void hal_pico_init(udb_hal_t *hal) {
    memset(&s, 0, sizeof(s));
    s.target_mv = 3300;
    s.target_ilim_ma = 2000;
    s.ext_range = UDB_RANGE_HIGH;

    /* Outputs: latch the safe (off) level before enabling the driver. */
    gpio_init(UDB_PIN_TARGET_EN);
    gpio_put(UDB_PIN_TARGET_EN, 0);
    gpio_set_dir(UDB_PIN_TARGET_EN, GPIO_OUT);
    gpio_init(UDB_PIN_EXT_EN);
    gpio_put(UDB_PIN_EXT_EN, 0);
    gpio_set_dir(UDB_PIN_EXT_EN, GPIO_OUT);
    gpio_init(UDB_PIN_EXT_RANGE_LOW);
    gpio_put(UDB_PIN_EXT_RANGE_LOW, 0); /* HIGH range */
    gpio_set_dir(UDB_PIN_EXT_RANGE_LOW, GPIO_OUT);

    /* Board-internal sense inputs: pulled down so a missing/undefined signal
     * reads as the safe state. */
    const uint sense_pins[] = {UDB_PIN_SOURCE_INT, UDB_PIN_SOURCE_EXT, UDB_PIN_VTREF_SENSE};
    for (size_t i = 0; i < sizeof(sense_pins) / sizeof(sense_pins[0]); i++) {
        gpio_init(sense_pins[i]);
        gpio_set_dir(sense_pins[i], GPIO_IN);
        gpio_pull_down(sense_pins[i]);
    }

    /* J14 expansion GPIO0-3: high-Z inputs at boot. No internal pulls: the
     * target/1.2 V domain drives these, so pulling them would back-power. */
    for (uint channel = 0; channel < 4; channel++) {
        uint pin = UDB_PIN_GPIO_EXP(channel);
        gpio_init(pin);
        gpio_set_dir(pin, GPIO_IN);
        gpio_set_pulls(pin, false, false);
    }

    char id[2 * PICO_UNIQUE_BOARD_ID_SIZE_BYTES + 1];
    pico_get_unique_board_id_string(id, sizeof(id));
    (void)snprintf(s.serial, sizeof(s.serial), "UDB1-%s", id);

    memset(hal, 0, sizeof(*hal));
    hal->ctx = &s;
    hal->serial = s.serial;
    hal->now_ms = pico_now_ms;
    hal->delay_ms = pico_delay_ms;
    hal->source = pico_source;
    hal->target_set = pico_target_set;
    hal->target_on = pico_target_on;
    hal->target_off = pico_target_off;
    hal->vtref_present = pico_vtref_present;
    hal->ext_on = pico_ext_on;
    hal->ext_off = pico_ext_off;
    hal->ext_range_set = pico_ext_range_set;
    hal->measure = pico_measure;
    hal->gpio_config = pico_gpio_config;
    hal->gpio_write = pico_gpio_write;
    hal->gpio_read = pico_gpio_read;
}
