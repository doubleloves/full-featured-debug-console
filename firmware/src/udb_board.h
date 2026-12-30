/*
 * udb_board.h - caller-configured board composition layer over the I2C drivers.
 *
 * This layer connects the register-level drivers (INA226, INA228, MCP23017) to
 * the HAL-facing measurement and GPIO semantics used by udb_core:
 *   - target  (UDB_CHANNEL_TARGET) via an INA226
 *   - pd      (UDB_CHANNEL_PD)     via the input/PD INA226
 *   - ext     (UDB_CHANNEL_EXT)    via one of two INA228 monitors, selected by
 *                                  UDB_RANGE_HIGH / UDB_RANGE_LOW
 *   - ctrl GPIO0..3 (J12)          via the low nibble of one MCP23017 port
 *
 * NO board addresses, pins, shunts or ranges are hard-coded here: every device
 * is described by the caller-supplied udb_board_config_t. It is host-tested
 * against the fake I2C bus and is intentionally NOT wired into hal_pico.c yet
 * (no hardware-run claims). The UDB-CTL core and HAL semantics are unchanged.
 *
 * Status propagation
 * ------------------
 * Board calls return udb_board_status_t. Driver errors are translated without
 * losing their class:
 *   OK, ARG (bad caller argument/enum/address/config), STATE (board not usable
 *   or GPIO write to an input), NACK, I2C (timeout/other bus error), RANGE
 *   (calibration/config or measured value out of range), ID (device ID
 *   mismatch).
 * udb_board_init() records each role's individual status in
 * board->dev_status[role] and sets ready_mask bits for roles that initialized.
 *
 * Init policy (optional/partial devices)
 * --------------------------------------
 * Every role is required by default (optional_mask == 0). A caller may mark
 * roles optional with UDB_BOARD_OPTIONAL_* bits in the config. Init attempts
 * ALL roles in the fixed order target, input, ext_high, ext_low, ctrl, even if
 * one fails, and records each result. If any REQUIRED role failed, init returns
 * the first required role's error in that order and sets initialized=false;
 * the board is then unusable (measure/GPIO return STATE) until a later
 * successful udb_board_init(). If only optional roles failed, init returns OK
 * and sets initialized=true; the failed role's ready bit is clear and any
 * operation needing that role (e.g. ext LOW measurement or ctrl GPIO) returns
 * STATE. Calling init again re-initializes all roles.
 *
 * The board uses the drivers' default configurations (INA226: AVG_16, 1.1 ms,
 * continuous shunt+bus; INA228: AVG_16, 1052 us, continuous shunt+bus) with the
 * caller's shunt/max-current values and, for INA228, the caller's ADC range.
 * Custom averaging/conversion settings can be added later by extending the
 * config; drivers remain directly usable meanwhile.
 *
 * Measurement policy
 * ------------------
 * udb_board_measure() fills *out only after all reads and checks succeed. On
 * any error *out is left untouched (no partial sample). HAL sample fields are
 * unsigned, so a negative (reverse) current is rejected with
 * UDB_BOARD_ERR_RANGE instead of being wrapped; a current greater than the
 * role's configured max_current_ma is likewise rejected as out of range.
 * Target/PD measurements ignore the range argument and report UDB_RANGE_HIGH in
 * sample.range (matching the HAL mock); EXT reports the requested range and
 * selects the high/low INA228 accordingly.
 *
 * Ctrl GPIO policy
 * ----------------
 * The MCP23017 is initialized by udb_mcp23017_init() to all inputs/high-Z,
 * pull-ups off, latches low. Board shadows for IODIR and OLAT are kept for the
 * low nibble (channels 0..3); bits 4..7 stay inputs/latches low. Direction
 * changes write only IODIR and never touch the latch, so an output latch is
 * preserved across output->input->output. Writes require an output direction
 * (STATE otherwise). Reads of output channels use OLAT; reads of input channels
 * use GPIO (pin levels); channel mapping is bit n = channel n on the configured
 * MCP23017 port. The board owns this expander port; writing the MCP23017
 * directly behind its back can desync the direction/latch shadows. Pull-up
 * control is not exposed (init leaves pull-ups off, as required for high-Z
 * defaults).
 *
 * The board is single-threaded, allocation-free and not reentrant.
 */
#ifndef UDB_BOARD_H
#define UDB_BOARD_H

#include <stdbool.h>
#include <stdint.h>

#include "udb_hal.h"
#include "udb_i2c.h"
#include "udb_ina226.h"
#include "udb_ina228.h"
#include "udb_mcp23017.h"

typedef enum {
    UDB_BOARD_OK = 0,
    UDB_BOARD_ERR_ARG = -1,   /* NULL/bad argument, enum, config or address */
    UDB_BOARD_ERR_STATE = -2, /* board not usable / role unavailable / GPIO input write */
    UDB_BOARD_ERR_NACK = -3,  /* a device did not acknowledge */
    UDB_BOARD_ERR_I2C = -4,   /* other I2C bus error (timeout/bus) */
    UDB_BOARD_ERR_RANGE = -5, /* out-of-range config, negative current, current > max */
    UDB_BOARD_ERR_ID = -6     /* device ID mismatch */
} udb_board_status_t;

/* Device roles, in init/status-array order. */
typedef enum {
    UDB_BOARD_ROLE_TARGET = 0,
    UDB_BOARD_ROLE_INPUT = 1,
    UDB_BOARD_ROLE_EXT_HIGH = 2,
    UDB_BOARD_ROLE_EXT_LOW = 3,
    UDB_BOARD_ROLE_CTRL = 4,
    UDB_BOARD_ROLE_COUNT = 5
} udb_board_role_t;

/* optional_mask bits: set a bit to tolerate that role failing init. */
#define UDB_BOARD_OPTIONAL_TARGET (1u << UDB_BOARD_ROLE_TARGET)
#define UDB_BOARD_OPTIONAL_INPUT (1u << UDB_BOARD_ROLE_INPUT)
#define UDB_BOARD_OPTIONAL_EXT_HIGH (1u << UDB_BOARD_ROLE_EXT_HIGH)
#define UDB_BOARD_OPTIONAL_EXT_LOW (1u << UDB_BOARD_ROLE_EXT_LOW)
#define UDB_BOARD_OPTIONAL_CTRL (1u << UDB_BOARD_ROLE_CTRL)
#define UDB_BOARD_OPTIONAL_ALL                                                    \
    (UDB_BOARD_OPTIONAL_TARGET | UDB_BOARD_OPTIONAL_INPUT |                       \
     UDB_BOARD_OPTIONAL_EXT_HIGH | UDB_BOARD_OPTIONAL_EXT_LOW |                    \
     UDB_BOARD_OPTIONAL_CTRL)

typedef struct {
    uint8_t addr7;         /* 7-bit I2C address, e.g. 0x40 */
    uint32_t shunt_uohm;   /* shunt resistance in micro-ohms (10 mOhm = 10000) */
    uint32_t max_current_ma; /* expected maximum current in mA */
} udb_board_ina226_spec_t;

typedef struct {
    uint8_t addr7;            /* 7-bit I2C address, e.g. 0x44 */
    uint32_t shunt_uohm;      /* shunt resistance in micro-ohms */
    uint32_t max_current_ma;  /* expected maximum current in mA */
    udb_ina228_adc_range_t adc_range; /* ADCRANGE and shunt-voltage LSB */
} udb_board_ina228_spec_t;

typedef struct {
    const udb_i2c_bus_t *i2c; /* caller-supplied bus vtable (required) */
    udb_board_ina226_spec_t target;   /* target output monitor (INA226) */
    udb_board_ina226_spec_t input;    /* input / PD monitor (INA226) */
    udb_board_ina228_spec_t ext_high; /* external supply high range (10 mOhm) */
    udb_board_ina228_spec_t ext_low;  /* external supply low range (1 Ohm) */
    uint8_t ctrl_addr7;               /* MCP23017 7-bit address (e.g. 0x20) */
    udb_mcp23017_port_t ctrl_port;    /* MCP23017 port carrying ctrl GPIO0-3 */
    uint8_t optional_mask;            /* UDB_BOARD_OPTIONAL_* bits; 0 = all required */
} udb_board_config_t;

typedef struct {
    udb_ina226_t target;
    udb_ina226_t input;
    udb_ina228_t ext_high;
    udb_ina228_t ext_low;
    udb_mcp23017_t ctrl;
    udb_mcp23017_port_t ctrl_port;

    udb_board_status_t dev_status[UDB_BOARD_ROLE_COUNT];
    uint8_t ready_mask; /* bit per udb_board_role_t that initialized successfully */
    bool initialized;   /* true iff all required roles initialized */

    /* Shadows for the low nibble of the ctrl MCP23017 port. */
    uint8_t ctrl_iodir; /* 1 = input/high-Z (init 0xFF) */
    uint8_t ctrl_olat;  /* output latch shadow (init 0x00) */
} udb_board_t;

/*
 * Initialize all roles from config and fill board->dev_status/ready_mask.
 * Returns OK when every required role initialized; optional failures are
 * recorded but tolerated. Returns ARG before any bus traffic for a missing
 * board/config/bus, invalid optional_mask bits or an invalid ctrl_port. Device
 * configuration errors are reported by the drivers through dev_status and the
 * first required failure is returned. On failure initialized=false.
 */
udb_board_status_t udb_board_init(udb_board_t *board, const udb_board_config_t *config);

/*
 * HAL-shaped measurement:
 *   target -> target INA226, pd -> input INA226,
 *   ext HIGH -> ext_high INA228, ext LOW -> ext_low INA228.
 * Fills mv/ma/mw/range; *out is untouched on any error. Negative current and
 * current above the role's configured maximum return RANGE (no partial sample).
 * Requires board->initialized and the selected role's ready bit; otherwise
 * STATE. Invalid channel or (for ext) invalid range returns ARG. Target/pd
 * ignore the range argument and report UDB_RANGE_HIGH.
 */
udb_board_status_t udb_board_measure(const udb_board_t *board, udb_channel_t channel,
                                     udb_range_t range, udb_sample_t *out);

/*
 * J12 ctrl GPIO0..3 over the configured MCP23017 port (HAL semantics).
 *   config: bit=1 input/high-Z, bit=0 output; writes IODIR only, preserving
 *           the output latch across direction changes.
 *   write:  only for channels configured as outputs (STATE otherwise); updates
 *           the OLAT latch bit and preserves the other channels.
 *   read:   output channels read OLAT; input channels read GPIO pin levels.
 * All require an initialized board with a ready ctrl role; otherwise STATE.
 * channel must be 0..3 (ARG otherwise). Errors are propagated; shadows are only
 * updated after a successful device transaction.
 */
udb_board_status_t udb_board_ctrl_gpio_config(udb_board_t *board, uint8_t channel,
                                              udb_dir_t dir);
udb_board_status_t udb_board_ctrl_gpio_write(udb_board_t *board, uint8_t channel,
                                             bool value);
udb_board_status_t udb_board_ctrl_gpio_read(const udb_board_t *board, uint8_t channel,
                                            bool *value);

#endif /* UDB_BOARD_H */
