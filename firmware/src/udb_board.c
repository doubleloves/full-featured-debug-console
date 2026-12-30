/*
 * udb_board.c - caller-configured board composition over INA226/INA228/MCP23017.
 * See udb_board.h for configuration, init/optional-role policy and semantics.
 */
#include "udb_board.h"

#include <string.h>

static uint8_t role_bit(udb_board_role_t role) {
    return (uint8_t)(1u << (unsigned)role);
}

static bool role_ready(const udb_board_t *board, udb_board_role_t role) {
    return (board->ready_mask & role_bit(role)) != 0u;
}

static udb_board_status_t map_ina226_status(udb_ina226_status_t status) {
    switch (status) {
        case UDB_INA226_OK:
            return UDB_BOARD_OK;
        case UDB_INA226_ERR_ARG:
            return UDB_BOARD_ERR_ARG;
        case UDB_INA226_ERR_NACK:
            return UDB_BOARD_ERR_NACK;
        case UDB_INA226_ERR_I2C:
            return UDB_BOARD_ERR_I2C;
        case UDB_INA226_ERR_RANGE:
            return UDB_BOARD_ERR_RANGE;
        case UDB_INA226_ERR_ID:
            return UDB_BOARD_ERR_ID;
        default:
            return UDB_BOARD_ERR_I2C;
    }
}

static udb_board_status_t map_ina228_status(udb_ina228_status_t status) {
    switch (status) {
        case UDB_INA228_OK:
            return UDB_BOARD_OK;
        case UDB_INA228_ERR_ARG:
            return UDB_BOARD_ERR_ARG;
        case UDB_INA228_ERR_NACK:
            return UDB_BOARD_ERR_NACK;
        case UDB_INA228_ERR_I2C:
            return UDB_BOARD_ERR_I2C;
        case UDB_INA228_ERR_RANGE:
            return UDB_BOARD_ERR_RANGE;
        case UDB_INA228_ERR_ID:
            return UDB_BOARD_ERR_ID;
        default:
            return UDB_BOARD_ERR_I2C;
    }
}

static udb_board_status_t map_mcp_status(udb_mcp23017_status_t status) {
    switch (status) {
        case UDB_MCP23017_OK:
            return UDB_BOARD_OK;
        case UDB_MCP23017_ERR_ARG:
            return UDB_BOARD_ERR_ARG;
        case UDB_MCP23017_ERR_NACK:
            return UDB_BOARD_ERR_NACK;
        case UDB_MCP23017_ERR_I2C:
            return UDB_BOARD_ERR_I2C;
        default:
            return UDB_BOARD_ERR_I2C;
    }
}

static udb_board_status_t init_ina226_role(udb_ina226_t *device,
                                           const udb_i2c_bus_t *bus,
                                           const udb_board_ina226_spec_t *spec) {
    udb_ina226_config_t config;
    udb_ina226_status_t status =
        udb_ina226_default_config(&config, spec->shunt_uohm, spec->max_current_ma);
    if (status != UDB_INA226_OK) {
        return map_ina226_status(status);
    }
    return map_ina226_status(udb_ina226_init(device, bus, spec->addr7, &config));
}

static udb_board_status_t init_ina228_role(udb_ina228_t *device,
                                           const udb_i2c_bus_t *bus,
                                           const udb_board_ina228_spec_t *spec) {
    udb_ina228_config_t config;
    udb_ina228_status_t status =
        udb_ina228_default_config(&config, spec->shunt_uohm, spec->max_current_ma);
    if (status != UDB_INA228_OK) {
        return map_ina228_status(status);
    }
    config.adc_range = spec->adc_range;
    return map_ina228_status(udb_ina228_init(device, bus, spec->addr7, &config));
}

udb_board_status_t udb_board_init(udb_board_t *board, const udb_board_config_t *config) {
    if (board == NULL) {
        return UDB_BOARD_ERR_ARG;
    }
    memset(board, 0, sizeof(*board));
    for (int i = 0; i < (int)UDB_BOARD_ROLE_COUNT; i++) {
        board->dev_status[i] = UDB_BOARD_ERR_STATE;
    }
    /* Safe shadows matching udb_mcp23017_init(): all inputs, latches low. */
    board->ctrl_iodir = 0xFFu;
    board->ctrl_olat = 0x00u;

    if (config == NULL || config->i2c == NULL || config->i2c->write == NULL ||
        config->i2c->read == NULL) {
        return UDB_BOARD_ERR_ARG;
    }
    if ((config->optional_mask & (uint8_t)(~((unsigned)UDB_BOARD_OPTIONAL_ALL))) != 0u) {
        return UDB_BOARD_ERR_ARG;
    }
    if (config->ctrl_port != UDB_MCP23017_PORT_A &&
        config->ctrl_port != UDB_MCP23017_PORT_B) {
        return UDB_BOARD_ERR_ARG;
    }
    board->ctrl_port = config->ctrl_port;

    const udb_i2c_bus_t *bus = config->i2c;
    /* Attempt every role, even after a failure, so dev_status is complete. */
    board->dev_status[UDB_BOARD_ROLE_TARGET] =
        init_ina226_role(&board->target, bus, &config->target);
    board->dev_status[UDB_BOARD_ROLE_INPUT] =
        init_ina226_role(&board->input, bus, &config->input);
    board->dev_status[UDB_BOARD_ROLE_EXT_HIGH] =
        init_ina228_role(&board->ext_high, bus, &config->ext_high);
    board->dev_status[UDB_BOARD_ROLE_EXT_LOW] =
        init_ina228_role(&board->ext_low, bus, &config->ext_low);
    board->dev_status[UDB_BOARD_ROLE_CTRL] =
        map_mcp_status(udb_mcp23017_init(&board->ctrl, bus, config->ctrl_addr7));

    uint8_t ready = 0;
    for (int i = 0; i < (int)UDB_BOARD_ROLE_COUNT; i++) {
        if (board->dev_status[i] == UDB_BOARD_OK) {
            ready |= (uint8_t)(1u << (unsigned)i);
        }
    }
    board->ready_mask = ready;

    /* A failed required role makes the board unusable. The first required
     * failure in role order is returned; optional failures are only recorded. */
    udb_board_status_t result = UDB_BOARD_OK;
    for (int i = 0; i < (int)UDB_BOARD_ROLE_COUNT; i++) {
        if (board->dev_status[i] != UDB_BOARD_OK &&
            (config->optional_mask & (uint8_t)(1u << (unsigned)i)) == 0u) {
            result = board->dev_status[i];
            break;
        }
    }
    board->initialized = (result == UDB_BOARD_OK);
    return result;
}

static udb_board_status_t measure_ina226_role(const udb_board_t *board,
                                              const udb_ina226_t *device,
                                              udb_board_role_t role,
                                              udb_sample_t *out) {
    if (!role_ready(board, role)) {
        return UDB_BOARD_ERR_STATE;
    }
    uint32_t mv = 0;
    uint32_t mw = 0;
    int32_t ma = 0;

    udb_board_status_t status =
        map_ina226_status(udb_ina226_read_bus_voltage_mv(device, &mv));
    if (status != UDB_BOARD_OK) {
        return status;
    }
    status = map_ina226_status(udb_ina226_read_current_ma(device, &ma));
    if (status != UDB_BOARD_OK) {
        return status;
    }
    /* HAL samples are unsigned: reject reverse current instead of wrapping. */
    if (ma < 0 || (uint32_t)ma > device->max_current_ma) {
        return UDB_BOARD_ERR_RANGE;
    }
    status = map_ina226_status(udb_ina226_read_power_mw(device, &mw));
    if (status != UDB_BOARD_OK) {
        return status;
    }

    udb_sample_t sample;
    sample.mv = mv;
    sample.ma = (uint32_t)ma;
    sample.mw = mw;
    sample.range = UDB_RANGE_HIGH; /* ignored for TARGET/PD; matches HAL mock */
    *out = sample;
    return UDB_BOARD_OK;
}

static udb_board_status_t measure_ina228_role(const udb_board_t *board,
                                              const udb_ina228_t *device,
                                              udb_board_role_t role, udb_range_t range,
                                              udb_sample_t *out) {
    if (!role_ready(board, role)) {
        return UDB_BOARD_ERR_STATE;
    }
    uint32_t mv = 0;
    uint32_t mw = 0;
    int32_t ma = 0;

    udb_board_status_t status =
        map_ina228_status(udb_ina228_read_bus_voltage_mv(device, &mv));
    if (status != UDB_BOARD_OK) {
        return status;
    }
    status = map_ina228_status(udb_ina228_read_current_ma(device, &ma));
    if (status != UDB_BOARD_OK) {
        return status;
    }
    if (ma < 0 || (uint32_t)ma > device->max_current_ma) {
        return UDB_BOARD_ERR_RANGE;
    }
    status = map_ina228_status(udb_ina228_read_power_mw(device, &mw));
    if (status != UDB_BOARD_OK) {
        return status;
    }

    udb_sample_t sample;
    sample.mv = mv;
    sample.ma = (uint32_t)ma;
    sample.mw = mw;
    sample.range = range;
    *out = sample;
    return UDB_BOARD_OK;
}

udb_board_status_t udb_board_measure(const udb_board_t *board, udb_channel_t channel,
                                     udb_range_t range, udb_sample_t *out) {
    if (board == NULL || out == NULL) {
        return UDB_BOARD_ERR_ARG;
    }
    if (channel != UDB_CHANNEL_TARGET && channel != UDB_CHANNEL_EXT &&
        channel != UDB_CHANNEL_PD) {
        return UDB_BOARD_ERR_ARG;
    }
    if (channel == UDB_CHANNEL_EXT && range != UDB_RANGE_LOW && range != UDB_RANGE_HIGH) {
        return UDB_BOARD_ERR_ARG;
    }
    if (!board->initialized) {
        return UDB_BOARD_ERR_STATE;
    }

    switch (channel) {
        case UDB_CHANNEL_TARGET:
            return measure_ina226_role(board, &board->target, UDB_BOARD_ROLE_TARGET, out);
        case UDB_CHANNEL_PD:
            return measure_ina226_role(board, &board->input, UDB_BOARD_ROLE_INPUT, out);
        case UDB_CHANNEL_EXT:
            if (range == UDB_RANGE_HIGH) {
                return measure_ina228_role(board, &board->ext_high, UDB_BOARD_ROLE_EXT_HIGH,
                                           range, out);
            }
            return measure_ina228_role(board, &board->ext_low, UDB_BOARD_ROLE_EXT_LOW,
                                       range, out);
        default:
            return UDB_BOARD_ERR_ARG;
    }
}

/* ---- Ctrl GPIO over the MCP23017 ---------------------------------------- */

static bool ctrl_role_ready(const udb_board_t *board) {
    return board->initialized && role_ready(board, UDB_BOARD_ROLE_CTRL);
}

udb_board_status_t udb_board_ctrl_gpio_config(udb_board_t *board, uint8_t channel,
                                              udb_dir_t dir) {
    if (board == NULL || channel > 3) {
        return UDB_BOARD_ERR_ARG;
    }
    if (dir != UDB_DIR_IN && dir != UDB_DIR_OUT) {
        return UDB_BOARD_ERR_ARG;
    }
    if (!ctrl_role_ready(board)) {
        return UDB_BOARD_ERR_STATE;
    }

    uint8_t bit = (uint8_t)(1u << channel);
    uint8_t new_iodir = board->ctrl_iodir;
    if (dir == UDB_DIR_OUT) {
        new_iodir &= (uint8_t)~bit;
    } else {
        new_iodir |= bit;
    }
    /* IODIR only: the OLAT latch is preserved across direction changes. */
    udb_mcp23017_status_t status =
        udb_mcp23017_set_direction(&board->ctrl, board->ctrl_port, new_iodir);
    if (status != UDB_MCP23017_OK) {
        return map_mcp_status(status);
    }
    board->ctrl_iodir = new_iodir;
    return UDB_BOARD_OK;
}

udb_board_status_t udb_board_ctrl_gpio_write(udb_board_t *board, uint8_t channel,
                                             bool value) {
    if (board == NULL || channel > 3) {
        return UDB_BOARD_ERR_ARG;
    }
    if (!ctrl_role_ready(board)) {
        return UDB_BOARD_ERR_STATE;
    }

    uint8_t bit = (uint8_t)(1u << channel);
    if ((board->ctrl_iodir & bit) != 0u) {
        /* Input/high-Z: writing is refused, matching HAL/core state rules. */
        return UDB_BOARD_ERR_STATE;
    }
    uint8_t new_olat = value ? (uint8_t)(board->ctrl_olat | bit)
                             : (uint8_t)(board->ctrl_olat & (uint8_t)~bit);
    udb_mcp23017_status_t status =
        udb_mcp23017_write_latch(&board->ctrl, board->ctrl_port, new_olat);
    if (status != UDB_MCP23017_OK) {
        return map_mcp_status(status);
    }
    board->ctrl_olat = new_olat;
    return UDB_BOARD_OK;
}

udb_board_status_t udb_board_ctrl_gpio_read(const udb_board_t *board, uint8_t channel,
                                            bool *value) {
    if (board == NULL || value == NULL || channel > 3) {
        return UDB_BOARD_ERR_ARG;
    }
    if (!ctrl_role_ready(board)) {
        return UDB_BOARD_ERR_STATE;
    }

    uint8_t bit = (uint8_t)(1u << channel);
    uint8_t reg = 0;
    udb_mcp23017_status_t status;
    if ((board->ctrl_iodir & bit) != 0u) {
        /* Input: read the GPIO register (pin level, including pull-up). */
        status = udb_mcp23017_read_gpio(&board->ctrl, board->ctrl_port, &reg);
    } else {
        /* Output: read OLAT (output latch), not the pad/GPIO register. */
        status = udb_mcp23017_read_latch(&board->ctrl, board->ctrl_port, &reg);
    }
    if (status != UDB_MCP23017_OK) {
        return map_mcp_status(status);
    }
    *value = (reg & bit) != 0u;
    return UDB_BOARD_OK;
}
