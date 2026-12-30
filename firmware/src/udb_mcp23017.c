/*
 * udb_mcp23017.c - MCP23017 GPIO expander driver over udb_i2c.h.
 * See udb_mcp23017.h.
 */
#include "udb_mcp23017.h"

#include <string.h>

static udb_mcp23017_status_t map_bus_status(int status) {
    if (status == UDB_I2C_OK) {
        return UDB_MCP23017_OK;
    }
    if (status == UDB_I2C_ERR_NACK) {
        return UDB_MCP23017_ERR_NACK;
    }
    if (status == UDB_I2C_ERR_ARG) {
        return UDB_MCP23017_ERR_ARG;
    }
    return UDB_MCP23017_ERR_I2C;
}

static bool device_ready(const udb_mcp23017_t *dev) {
    return dev != NULL && dev->initialized && dev->bus != NULL &&
           dev->bus->write != NULL && dev->bus->read != NULL;
}

static bool port_valid(udb_mcp23017_port_t port) {
    return port == UDB_MCP23017_PORT_A || port == UDB_MCP23017_PORT_B;
}

/* Register offsets: port B is the next register after port A in BANK=0. */
static uint8_t port_offset(udb_mcp23017_port_t port) {
    return (port == UDB_MCP23017_PORT_B) ? 1u : 0u;
}

/* Write one 8-bit register. Caller has validated dev/port. */
static udb_mcp23017_status_t write_reg8(udb_mcp23017_t *dev, uint8_t reg,
                                        uint8_t value) {
    int status = udb_i2c_write_reg(dev->bus, dev->addr7, reg, &value, 1u);
    return map_bus_status(status);
}

static udb_mcp23017_status_t read_reg8(const udb_mcp23017_t *dev, uint8_t reg,
                                       uint8_t *value) {
    int status = udb_i2c_read_reg(dev->bus, dev->addr7, reg, value, 1u);
    return map_bus_status(status);
}

/* Write the A/B pair of a register in one sequential transaction. */
static udb_mcp23017_status_t write_pair(udb_mcp23017_t *dev, uint8_t reg_a,
                                        uint8_t value_a, uint8_t value_b) {
    uint8_t values[2] = {value_a, value_b};
    int status = udb_i2c_write_reg(dev->bus, dev->addr7, reg_a, values, sizeof(values));
    return map_bus_status(status);
}

udb_mcp23017_status_t udb_mcp23017_init(udb_mcp23017_t *dev,
                                       const udb_i2c_bus_t *bus, uint8_t addr7) {
    if (dev == NULL) {
        return UDB_MCP23017_ERR_ARG;
    }
    memset(dev, 0, sizeof(*dev));
    if (bus == NULL || bus->write == NULL || bus->read == NULL) {
        return UDB_MCP23017_ERR_ARG;
    }
    if (addr7 < UDB_MCP23017_I2C_ADDR_MIN || addr7 > UDB_MCP23017_I2C_ADDR_MAX) {
        return UDB_MCP23017_ERR_ARG;
    }
    dev->bus = bus;
    dev->addr7 = addr7;

    /* 1. BANK=0, sequential operation enabled, all other IOCON bits clear. */
    udb_mcp23017_status_t status =
        write_reg8(dev, UDB_MCP23017_REG_IOCON_A, 0x00u);
    if (status != UDB_MCP23017_OK) {
        return status;
    }
    /* 2. High-Z inputs first, so any stale output latch cannot drive a pin. */
    status = write_pair(dev, UDB_MCP23017_REG_IODIR_A, UDB_MCP23017_DIR_INPUT,
                        UDB_MCP23017_DIR_INPUT);
    if (status != UDB_MCP23017_OK) {
        return status;
    }
    /* 3. Pull-ups off. */
    status = write_pair(dev, UDB_MCP23017_REG_GPPU_A, 0x00u, 0x00u);
    if (status != UDB_MCP23017_OK) {
        return status;
    }
    /* 4. Latches low. */
    status = write_pair(dev, UDB_MCP23017_REG_OLAT_A, 0x00u, 0x00u);
    if (status != UDB_MCP23017_OK) {
        return status;
    }

    dev->initialized = true;
    return UDB_MCP23017_OK;
}

udb_mcp23017_status_t udb_mcp23017_set_direction(udb_mcp23017_t *dev,
                                                 udb_mcp23017_port_t port,
                                                 uint8_t input_mask) {
    if (!device_ready(dev) || !port_valid(port)) {
        return UDB_MCP23017_ERR_ARG;
    }
    /* IODIR only: OLAT is deliberately untouched so the latch is preserved. */
    return write_reg8(dev, (uint8_t)(UDB_MCP23017_REG_IODIR_A + port_offset(port)),
                      input_mask);
}

udb_mcp23017_status_t udb_mcp23017_set_pullups(udb_mcp23017_t *dev,
                                               udb_mcp23017_port_t port,
                                               uint8_t pullup_mask) {
    if (!device_ready(dev) || !port_valid(port)) {
        return UDB_MCP23017_ERR_ARG;
    }
    return write_reg8(dev, (uint8_t)(UDB_MCP23017_REG_GPPU_A + port_offset(port)),
                      pullup_mask);
}

udb_mcp23017_status_t udb_mcp23017_write_latch(udb_mcp23017_t *dev,
                                               udb_mcp23017_port_t port,
                                               uint8_t value) {
    if (!device_ready(dev) || !port_valid(port)) {
        return UDB_MCP23017_ERR_ARG;
    }
    return write_reg8(dev, (uint8_t)(UDB_MCP23017_REG_OLAT_A + port_offset(port)), value);
}

udb_mcp23017_status_t udb_mcp23017_read_latch(const udb_mcp23017_t *dev,
                                              udb_mcp23017_port_t port,
                                              uint8_t *value) {
    if (!device_ready(dev) || !port_valid(port) || value == NULL) {
        return UDB_MCP23017_ERR_ARG;
    }
    return read_reg8(dev, (uint8_t)(UDB_MCP23017_REG_OLAT_A + port_offset(port)), value);
}

udb_mcp23017_status_t udb_mcp23017_read_gpio(const udb_mcp23017_t *dev,
                                             udb_mcp23017_port_t port,
                                             uint8_t *value) {
    if (!device_ready(dev) || !port_valid(port) || value == NULL) {
        return UDB_MCP23017_ERR_ARG;
    }
    return read_reg8(dev, (uint8_t)(UDB_MCP23017_REG_GPIO_A + port_offset(port)), value);
}

udb_mcp23017_status_t udb_mcp23017_read_input(const udb_mcp23017_t *dev,
                                              udb_mcp23017_port_t port,
                                              uint8_t *value) {
    /* The MCP23017 GPIO register is the input/pin-level register. */
    return udb_mcp23017_read_gpio(dev, port, value);
}
