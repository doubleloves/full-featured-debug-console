/*
 * hal_pico.c - RP2040 HAL for the first UDB-1 firmware milestone.
 *
 * What is REAL in this file (on the RP2040):
 *   - 1 ms clock and blocking delay from the Pico SDK
 *   - SOURCE mechanical-switch sense pins (MCU page assignment, pull-downs;
 *     unknown/contradictory states map to OFF)
 *   - external-VTREF sense pin (must be wired external-only)
 *   - target / external enable GPIOs and external range-select GPIO,
 *     driven low at boot
 *   - J14 "exp" GPIO0-3 on RP2040 GPIO23-26 (high-Z inputs at boot,
 *     configurable direction, write/read back)
 *   - J12 "ctrl" GPIO0-3 through MCP23017 U57 at 0x20 on I2C0 (GPIO4/5,
 *     100 kHz): port B GPB0-3 outputs, keys GPA0-4 pull-ups enabled,
 *     IN_C2-4 inputs, GPA6/GPA7/GPB7 (BOOT0/BOOT1/PWR_EN) driven low at boot
 *   - target-control BOOT0/BOOT1 through U57 GPA6/GPA7 -> U68 TXU0304
 *     (boot.set) and the shared open-drain nRESET gate on GPIO7 (reset.pulse;
 *     drives both J12 and SWD nRESET, released low at boot)
 *   - local UI buzzer on GPIO16 (PWM0A -> R146 -> Q21 low-side switch -> BZ1);
 *     buzzer.beep starts a non-blocking square wave that the core stops
 *   - PD/input voltage/current/power measurement through U33 INA226 at 0x41
 *     (10 mOhm shunt, total input monitor behind ISO1540; default AVG_16)
 *   - target and external-supply measurement through the provisional
 *     TARGET_POWER/EXT_POWER identities: target INA226 U11 at 0x40 (10 mOhm,
 *     3 A), ext high INA228 U12 at 0x44 (10 mOhm, 5 A) and ext low INA228 U13
 *     at 0x45 (1 Ohm, 50 mA), probed lazily on first use
 *   - serial number derived from the RP2040 unique board id
 *
 * What is a PLACEHOLDER / NOT YET REAL:
 *   - target voltage selection and current-limit DAC/PWM: tracked only as
 *     configuration state until the power stage is frozen
 *   - TARGET_POWER/EXT_POWER schematic pages are not placed yet, so the U11/
 *     U12/U13 identities above are provisional. measure() probes them lazily
 *     at those addresses (target/ext are only read while their output is on);
 *     when the parts are absent or unpowered the HAL fails and the core
 *     reports E_HW / null telemetry. Reconcile addresses and shunts once the
 *     pages exist.
 *   - physical eFuse/PTC protection, PD/DFP fault handling and SOURCE=PD/
 *     5V-only power budgeting are not implemented; the core's target/ext
 *     overcurrent protection is software-only.
 *
 * Everything protocol/state related is shared verbatim with the host build;
 * this file only maps the HAL vtable onto the Pico SDK.
 */
#include "hal_pico.h"

#include <stdio.h>
#include <string.h>

#include "hardware/clocks.h"
#include "hardware/i2c.h"
#include "hardware/pwm.h"
#include "pico/stdlib.h"
#include "pico/unique_id.h"
#include "udb_ina226.h"
#include "udb_ina228.h"
#include "udb_mcp23017.h"
#include "udb_pins.h"

typedef struct {
    bool target_on;
    uint32_t target_mv;
    uint32_t target_ilim_ma;
    bool ext_on;
    udb_range_t ext_range;
    char serial[24];
    udb_i2c_bus_t i2c_bus;
    udb_mcp23017_t mcp;
    bool mcp_ready;
    uint8_t ctrl_iodir_b;
    uint8_t ctrl_olat_b;
    udb_ina226_t input_ina;
    bool input_ina_ready;
    udb_ina226_t target_ina;
    bool target_ina_ready;
    udb_ina228_t ext_high_ina;
    bool ext_high_ina_ready;
    udb_ina228_t ext_low_ina;
    bool ext_low_ina_ready;
    bool buzzer_on;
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
 * U57 MCP23017 is on the target-side I2C0 bus (GPIO4/5, 0x20) and is used for
 * J12 ctrl GPIO0-3, key pull-ups, IN_C2-4 inputs and the BOOT0/BOOT1/PWR_EN
 * safe-low outputs. We use short per-transaction timeouts so a missing target
 * supply cannot wedge the firmware at boot; the device is retried lazily on
 * the first J12 ctrl access.
 */
#define UDB_CTRL_GPIOS 4u
#define UDB_I2C_TIMEOUT_US 5000u

static int pico_i2c_write(void *ctx, uint8_t addr7, const uint8_t *data, size_t len) {
    (void)ctx;
    if (data == NULL || len == 0u) {
        return UDB_I2C_ERR_ARG;
    }
    int rc = i2c_write_timeout_us(i2c0, addr7, data, len, false, UDB_I2C_TIMEOUT_US);
    if (rc == (int)len) {
        return UDB_I2C_OK;
    }
    if (rc == PICO_ERROR_TIMEOUT) {
        return UDB_I2C_ERR_TIMEOUT;
    }
    if (rc == PICO_ERROR_GENERIC) {
        return UDB_I2C_ERR_NACK;
    }
    return UDB_I2C_ERR_BUS;
}

static int pico_i2c_read(void *ctx, uint8_t addr7, uint8_t *data, size_t len) {
    (void)ctx;
    if (data == NULL || len == 0u) {
        return UDB_I2C_ERR_ARG;
    }
    int rc = i2c_read_timeout_us(i2c0, addr7, data, len, false, UDB_I2C_TIMEOUT_US);
    if (rc == (int)len) {
        return UDB_I2C_OK;
    }
    if (rc == PICO_ERROR_TIMEOUT) {
        return UDB_I2C_ERR_TIMEOUT;
    }
    if (rc == PICO_ERROR_GENERIC) {
        return UDB_I2C_ERR_NACK;
    }
    return UDB_I2C_ERR_BUS;
}

static bool pico_mcp_try_init(void) {
    if (udb_mcp23017_init(&s.mcp, &s.i2c_bus, UDB_BOARD_MCP23017_ADDR7) != UDB_MCP23017_OK) {
        return false;
    }
    /* Port A: GPA0-5 inputs (keys + IN_C1); GPA6/GPA7 = BOOT0/BOOT1 outputs. */
    if (udb_mcp23017_set_direction(&s.mcp, UDB_MCP23017_PORT_A, 0x3Fu) != UDB_MCP23017_OK ||
        udb_mcp23017_set_pullups(&s.mcp, UDB_MCP23017_PORT_A, 0x1Fu) != UDB_MCP23017_OK ||
        udb_mcp23017_write_latch(&s.mcp, UDB_MCP23017_PORT_A, 0x00u) != UDB_MCP23017_OK) {
        return false;
    }
    /* Port B: GPB0-3 = ctrl outputs, GPB4-6 = IN_C2-4 inputs, GPB7 = PWR_EN output. */
    if (udb_mcp23017_set_direction(&s.mcp, UDB_MCP23017_PORT_B, 0x70u) != UDB_MCP23017_OK ||
        udb_mcp23017_write_latch(&s.mcp, UDB_MCP23017_PORT_B, 0x00u) != UDB_MCP23017_OK) {
        return false;
    }
    s.ctrl_iodir_b = 0x70u;
    s.ctrl_olat_b = 0x00u;
    s.mcp_ready = true;
    return true;
}

static bool pico_mcp_ensure_ready(void) {
    if (s.mcp_ready) {
        return true;
    }
    return pico_mcp_try_init();
}

static bool pico_input_ina_try_init(void) {
    udb_ina226_config_t cfg;
    if (udb_ina226_default_config(&cfg, UDB_BOARD_INA_INPUT_SHUNT_UOHM,
                                  UDB_BOARD_INA_INPUT_MAX_MA) != UDB_INA226_OK) {
        return false;
    }
    if (udb_ina226_init(&s.input_ina, &s.i2c_bus, UDB_BOARD_INA_INPUT_ADDR7, &cfg) !=
        UDB_INA226_OK) {
        return false;
    }
    /* AVG_16 x (1.1 ms bus + 1.1 ms shunt) = 35.2 ms; allow one full
     * conversion before the first read. */
    sleep_ms(40);
    s.input_ina_ready = true;
    return true;
}

static bool pico_input_ina_ensure_ready(void) {
    if (s.input_ina_ready) {
        return true;
    }
    return pico_input_ina_try_init();
}

static bool pico_target_ina_try_init(void) {
    udb_ina226_config_t cfg;
    if (udb_ina226_default_config(&cfg, UDB_BOARD_INA_TARGET_SHUNT_UOHM,
                                  UDB_BOARD_INA_TARGET_MAX_MA) != UDB_INA226_OK) {
        return false;
    }
    if (udb_ina226_init(&s.target_ina, &s.i2c_bus, UDB_BOARD_INA_TARGET_ADDR7, &cfg) !=
        UDB_INA226_OK) {
        return false;
    }
    /* Same AVG_16 x 2 x 1.1 ms budget as U33: let one conversion finish. */
    sleep_ms(40);
    s.target_ina_ready = true;
    return true;
}

static bool pico_target_ina_ensure_ready(void) {
    if (s.target_ina_ready) {
        return true;
    }
    return pico_target_ina_try_init();
}

static bool pico_ext_ina_try_init(udb_ina228_t *dev, bool *ready,
                                  uint8_t addr7, uint32_t shunt_uohm,
                                  uint32_t max_ma) {
    udb_ina228_config_t cfg;
    if (udb_ina228_default_config(&cfg, shunt_uohm, max_ma) != UDB_INA228_OK) {
        return false;
    }
    if (udb_ina228_init(dev, &s.i2c_bus, addr7, &cfg) != UDB_INA228_OK) {
        return false;
    }
    /* AVG_16 x 2 x 1.052 ms (bus + shunt) = 33.7 ms; wait one full cycle. */
    sleep_ms(40);
    *ready = true;
    return true;
}

static bool pico_ext_ina_ensure_ready(udb_range_t range) {
    if (range == UDB_RANGE_HIGH) {
        if (s.ext_high_ina_ready) {
            return true;
        }
        return pico_ext_ina_try_init(&s.ext_high_ina, &s.ext_high_ina_ready,
                                     UDB_BOARD_INA_EXT_HIGH_ADDR7,
                                     UDB_BOARD_INA_EXT_HIGH_SHUNT_UOHM,
                                     UDB_BOARD_INA_EXT_HIGH_MAX_MA);
    }
    if (s.ext_low_ina_ready) {
        return true;
    }
    return pico_ext_ina_try_init(&s.ext_low_ina, &s.ext_low_ina_ready,
                                 UDB_BOARD_INA_EXT_LOW_ADDR7,
                                 UDB_BOARD_INA_EXT_LOW_SHUNT_UOHM,
                                 UDB_BOARD_INA_EXT_LOW_MAX_MA);
}

/*
 * Measurement routing: PD/input -> U33 INA226; target -> provisional U11
 * INA226; external -> provisional U12/U13 INA228 selected by the core's
 * requested range. A read error clears that device's ready flag so a target or
 * external rail that was off at first use is re-probed lazily. Negative or
 * over-range current is rejected without clearing readiness. The board
 * composition layer (udb_board) stays host-tested groundwork; this direct
 * path keeps the HAL independent of its all-roles init policy.
 */
static int pico_read_ina226(udb_ina226_t *dev, bool *ready, uint32_t max_ma,
                            udb_range_t sample_range, udb_sample_t *out) {
    uint32_t mv = 0u;
    uint32_t mw = 0u;
    int32_t ma = 0;
    if (udb_ina226_read_bus_voltage_mv(dev, &mv) != UDB_INA226_OK ||
        udb_ina226_read_current_ma(dev, &ma) != UDB_INA226_OK) {
        *ready = false;
        return -1;
    }
    if (ma < 0 || (uint32_t)ma > max_ma) {
        return -1;
    }
    if (udb_ina226_read_power_mw(dev, &mw) != UDB_INA226_OK) {
        *ready = false;
        return -1;
    }
    out->mv = mv;
    out->ma = (uint32_t)ma;
    out->mw = mw;
    out->range = sample_range;
    return 0;
}

static int pico_read_ina228(udb_ina228_t *dev, bool *ready, uint32_t max_ma,
                            udb_range_t sample_range, udb_sample_t *out) {
    uint32_t mv = 0u;
    uint32_t mw = 0u;
    int32_t ma = 0;
    if (udb_ina228_read_bus_voltage_mv(dev, &mv) != UDB_INA228_OK ||
        udb_ina228_read_current_ma(dev, &ma) != UDB_INA228_OK) {
        *ready = false;
        return -1;
    }
    if (ma < 0 || (uint32_t)ma > max_ma) {
        return -1;
    }
    if (udb_ina228_read_power_mw(dev, &mw) != UDB_INA228_OK) {
        *ready = false;
        return -1;
    }
    out->mv = mv;
    out->ma = (uint32_t)ma;
    out->mw = mw;
    out->range = sample_range;
    return 0;
}

static int pico_measure(void *ctx, udb_channel_t channel, udb_range_t range,
                        udb_sample_t *out) {
    (void)ctx;
    if (out == NULL) {
        return -1;
    }
    switch (channel) {
        case UDB_CHANNEL_PD:
            if (!pico_input_ina_ensure_ready()) {
                return -1;
            }
            return pico_read_ina226(&s.input_ina, &s.input_ina_ready,
                                    UDB_BOARD_INA_INPUT_MAX_MA, UDB_RANGE_HIGH, out);
        case UDB_CHANNEL_TARGET:
            if (!pico_target_ina_ensure_ready()) {
                return -1;
            }
            return pico_read_ina226(&s.target_ina, &s.target_ina_ready,
                                    UDB_BOARD_INA_TARGET_MAX_MA, UDB_RANGE_HIGH, out);
        case UDB_CHANNEL_EXT:
            if (range != UDB_RANGE_LOW && range != UDB_RANGE_HIGH) {
                return -1;
            }
            if (!pico_ext_ina_ensure_ready(range)) {
                return -1;
            }
            if (range == UDB_RANGE_HIGH) {
                return pico_read_ina228(&s.ext_high_ina, &s.ext_high_ina_ready,
                                        UDB_BOARD_INA_EXT_HIGH_MAX_MA, range, out);
            }
            return pico_read_ina228(&s.ext_low_ina, &s.ext_low_ina_ready,
                                    UDB_BOARD_INA_EXT_LOW_MAX_MA, range, out);
        default:
            return -1;
    }
}

static int pico_gpio_config(void *ctx, udb_port_t port, uint8_t channel, udb_dir_t dir) {
    (void)ctx;
    if (port == UDB_PORT_CTRL) {
        if (channel >= UDB_CTRL_GPIOS || !pico_mcp_ensure_ready()) {
            return -1;
        }
        uint8_t bit = (uint8_t)(1u << channel);
        uint8_t new_iodir = (dir == UDB_DIR_OUT)
                                ? (uint8_t)(s.ctrl_iodir_b & ~bit)
                                : (uint8_t)(s.ctrl_iodir_b | bit);
        if (udb_mcp23017_set_direction(&s.mcp, UDB_MCP23017_PORT_B, new_iodir) != UDB_MCP23017_OK) {
            return -1;
        }
        s.ctrl_iodir_b = new_iodir;
        return 0;
    }
    if (port != UDB_PORT_EXP || channel > 3) {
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
    if (port == UDB_PORT_CTRL) {
        if (channel >= UDB_CTRL_GPIOS || !pico_mcp_ensure_ready()) {
            return -1;
        }
        uint8_t bit = (uint8_t)(1u << channel);
        uint8_t new_olat = value ? (uint8_t)(s.ctrl_olat_b | bit)
                                 : (uint8_t)(s.ctrl_olat_b & ~bit);
        if (udb_mcp23017_write_latch(&s.mcp, UDB_MCP23017_PORT_B, new_olat) != UDB_MCP23017_OK) {
            return -1;
        }
        s.ctrl_olat_b = new_olat;
        return 0;
    }
    if (port != UDB_PORT_EXP || channel > 3) {
        return -1;
    }
    gpio_put(UDB_PIN_GPIO_EXP(channel), value ? 1 : 0);
    return 0;
}

static int pico_gpio_read(void *ctx, udb_port_t port, uint8_t channel, bool *value) {
    (void)ctx;
    if (port == UDB_PORT_CTRL) {
        if (channel >= UDB_CTRL_GPIOS || value == NULL || !pico_mcp_ensure_ready()) {
            return -1;
        }
        uint8_t reg = 0u;
        if (udb_mcp23017_read_gpio(&s.mcp, UDB_MCP23017_PORT_B, &reg) != UDB_MCP23017_OK) {
            return -1;
        }
        *value = ((reg >> channel) & 1u) != 0u;
        return 0;
    }
    if (port != UDB_PORT_EXP || channel > 3 || value == NULL) {
        return -1;
    }
    *value = gpio_get(UDB_PIN_GPIO_EXP(channel));
    return 0;
}

static int pico_boot_set(void *ctx, bool boot0, bool boot1) {
    (void)ctx;
    if (!pico_mcp_ensure_ready()) {
        return -1;
    }
    /* GPA6/GPA7 are outputs on U57; read-modify-write the latch so the other
     * port A bits (keys/IN_C inputs) stay untouched. */
    uint8_t latch = 0u;
    if (udb_mcp23017_read_latch(&s.mcp, UDB_MCP23017_PORT_A, &latch) != UDB_MCP23017_OK) {
        return -1;
    }
    uint8_t boot_mask = (uint8_t)((1u << 6) | (1u << 7));
    uint8_t boot_bits = 0u;
    if (boot0) {
        boot_bits |= (uint8_t)(1u << 6);
    }
    if (boot1) {
        boot_bits |= (uint8_t)(1u << 7);
    }
    latch = (uint8_t)((latch & (uint8_t)~boot_mask) | boot_bits);
    if (udb_mcp23017_write_latch(&s.mcp, UDB_MCP23017_PORT_A, latch) != UDB_MCP23017_OK) {
        return -1;
    }
    return 0;
}

static int pico_ui_inputs(void *ctx, uint8_t *keys_pressed, uint8_t *in_c) {
    (void)ctx;
    if (keys_pressed == NULL || in_c == NULL || !pico_mcp_ensure_ready()) {
        return -1;
    }
    uint8_t port_a = 0u;
    uint8_t port_b = 0u;
    if (udb_mcp23017_read_gpio(&s.mcp, UDB_MCP23017_PORT_A, &port_a) != UDB_MCP23017_OK ||
        udb_mcp23017_read_gpio(&s.mcp, UDB_MCP23017_PORT_B, &port_b) != UDB_MCP23017_OK) {
        return -1;
    }
    /* Keys are active-low (switch to GND with internal pull-ups). IN_C1 is
     * GPA5; IN_C2..4 are GPB4..6 (raw comparator outputs). */
    *keys_pressed = (uint8_t)((~port_a) & 0x1Fu);
    *in_c = (uint8_t)(((port_a >> 5) & 0x01u) | (((port_b >> 4) & 0x07u) << 1));
    return 0;
}

/* RP2040 GPIO7 drives the gates of Q52 (SWD) and Q53 (J12); both drains are
 * open-drain outputs with target-side pull-ups, so high = nRESET asserted. */
static int pico_reset_assert(void *ctx) {
    (void)ctx;
    gpio_put(UDB_PIN_TGT_NRESET, 1);
    return 0;
}

static int pico_reset_release(void *ctx) {
    (void)ctx;
    gpio_put(UDB_PIN_TGT_NRESET, 0);
    return 0;
}

/* Local UI buzzer: Q21 is a low-side N-MOS switch driven from GPIO16, so a
 * square wave on the gate turns BZ1 on and off. PWM slice 0A is used with an
 * 8-bit wrap; the default 2700 Hz is the usual resonant frequency for the
 * passive SMD buzzer, and the core stops it after the requested duration. */
static int pico_buzzer_start(void *ctx, uint32_t hz) {
    (void)ctx;
    if (hz < 2000u || hz > 4000u) {
        return -1;
    }
    uint slice = pwm_gpio_to_slice_num(UDB_PIN_BUZZER_CTRL);
    uint chan = pwm_gpio_to_channel(UDB_PIN_BUZZER_CTRL);
    pwm_config cfg = pwm_get_default_config();
    pwm_config_set_clkdiv(&cfg, (float)clock_get_hz(clk_sys) / ((float)hz * 256.0f));
    pwm_config_set_wrap(&cfg, 255);
    gpio_set_function(UDB_PIN_BUZZER_CTRL, GPIO_FUNC_PWM);
    pwm_init(slice, &cfg, false);
    pwm_set_chan_level(slice, chan, 128);
    pwm_set_enabled(slice, true);
    s.buzzer_on = true;
    return 0;
}

static int pico_buzzer_stop(void *ctx) {
    (void)ctx;
    uint slice = pwm_gpio_to_slice_num(UDB_PIN_BUZZER_CTRL);
    uint chan = pwm_gpio_to_channel(UDB_PIN_BUZZER_CTRL);
    if (s.buzzer_on) {
        pwm_set_chan_level(slice, chan, 0);
        pwm_set_enabled(slice, false);
        s.buzzer_on = false;
    }
    gpio_set_function(UDB_PIN_BUZZER_CTRL, GPIO_FUNC_SIO);
    gpio_put(UDB_PIN_BUZZER_CTRL, 0);
    return 0;
}

void hal_pico_init(udb_hal_t *hal) {
    memset(&s, 0, sizeof(s));
    s.target_mv = 3300;
    s.target_ilim_ma = 2000;
    s.ext_range = UDB_RANGE_HIGH;

    /* I2C0 (GPIO4/5) to U57 MCP23017 on the target-side bus. The external
     * 2.2k pull-ups are on INPUT_TELEMETRY/MCU; transactions use a 5 ms
     * timeout and the device is retried lazily if the target rail is off. */
    s.i2c_bus.ctx = NULL;
    s.i2c_bus.write = pico_i2c_write;
    s.i2c_bus.read = pico_i2c_read;
    i2c_init(i2c0, (uint)UDB_BOARD_I2C_BAUD_HZ);
    gpio_set_function(UDB_PIN_I2C0_SDA, GPIO_FUNC_I2C);
    gpio_set_function(UDB_PIN_I2C0_SCL, GPIO_FUNC_I2C);
    (void)pico_mcp_try_init();
    (void)pico_input_ina_try_init();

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
    /* nRESET gate: low keeps Q52/Q53 off (target reset released). */
    gpio_init(UDB_PIN_TGT_NRESET);
    gpio_put(UDB_PIN_TGT_NRESET, 0);
    gpio_set_dir(UDB_PIN_TGT_NRESET, GPIO_OUT);
    /* Buzzer switch off before any PWM is configured. */
    gpio_init(UDB_PIN_BUZZER_CTRL);
    gpio_put(UDB_PIN_BUZZER_CTRL, 0);
    gpio_set_dir(UDB_PIN_BUZZER_CTRL, GPIO_OUT);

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
    hal->boot_set = pico_boot_set;
    hal->reset_assert = pico_reset_assert;
    hal->reset_release = pico_reset_release;
    hal->ui_inputs = pico_ui_inputs;
    hal->buzzer_start = pico_buzzer_start;
    hal->buzzer_stop = pico_buzzer_stop;
}
