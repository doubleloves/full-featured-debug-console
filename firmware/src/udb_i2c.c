/*
 * udb_i2c.c - register helpers shared by the INA226 and MCP23017 drivers.
 * See udb_i2c.h for the bus contract.
 */
#include "udb_i2c.h"

#include <string.h>

/* Normalise a bus return value into the documented status set. */
static int normalize_status(int status) {
    if (status == UDB_I2C_OK) {
        return UDB_I2C_OK;
    }
    if (status == UDB_I2C_ERR_ARG || status == UDB_I2C_ERR_NACK ||
        status == UDB_I2C_ERR_TIMEOUT || status == UDB_I2C_ERR_BUS) {
        return status;
    }
    return UDB_I2C_ERR_BUS;
}

int udb_i2c_write_reg(const udb_i2c_bus_t *bus, uint8_t addr7, uint8_t reg,
                      const uint8_t *data, size_t len) {
    if (bus == NULL || bus->write == NULL || data == NULL || len == 0 ||
        len > UDB_I2C_REG_WRITE_MAX || addr7 > UDB_I2C_ADDR7_MAX) {
        return UDB_I2C_ERR_ARG;
    }
    uint8_t buffer[1u + UDB_I2C_REG_WRITE_MAX];
    buffer[0] = reg;
    memcpy(buffer + 1u, data, len);
    return normalize_status(bus->write(bus->ctx, addr7, buffer, len + 1u));
}

int udb_i2c_read_reg(const udb_i2c_bus_t *bus, uint8_t addr7, uint8_t reg,
                     uint8_t *data, size_t len) {
    if (bus == NULL || bus->write == NULL || bus->read == NULL || data == NULL ||
        len == 0 || addr7 > UDB_I2C_ADDR7_MAX) {
        return UDB_I2C_ERR_ARG;
    }
    uint8_t pointer = reg;
    int status = normalize_status(bus->write(bus->ctx, addr7, &pointer, 1u));
    if (status != UDB_I2C_OK) {
        return status;
    }
    return normalize_status(bus->read(bus->ctx, addr7, data, len));
}

int udb_i2c_write_reg16(const udb_i2c_bus_t *bus, uint8_t addr7, uint8_t reg,
                        uint16_t value) {
    uint8_t data[2];
    data[0] = (uint8_t)(value >> 8);
    data[1] = (uint8_t)(value & 0xFFu);
    return udb_i2c_write_reg(bus, addr7, reg, data, sizeof(data));
}

int udb_i2c_read_reg16(const udb_i2c_bus_t *bus, uint8_t addr7, uint8_t reg,
                       uint16_t *value) {
    if (value == NULL) {
        return UDB_I2C_ERR_ARG;
    }
    uint8_t data[2];
    int status = udb_i2c_read_reg(bus, addr7, reg, data, sizeof(data));
    if (status != UDB_I2C_OK) {
        return status;
    }
    *value = (uint16_t)(((uint16_t)data[0] << 8) | (uint16_t)data[1]);
    return UDB_I2C_OK;
}
