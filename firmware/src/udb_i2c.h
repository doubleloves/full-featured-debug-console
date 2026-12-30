/*
 * udb_i2c.h - small, transport-agnostic I2C bus abstraction + register helpers.
 *
 * The drivers in this directory (udb_ina226, udb_mcp23017) only depend on this
 * vtable, so they can be exercised on the host with a fake bus and later bound
 * to the RP2040 I2C peripheral (or a bit-banged/isolated bus) behind the same
 * interface. No board pin, bus number or address wiring lives here.
 *
 * Bus callbacks:
 *   - `addr7` is a 7-bit I2C address (the driver validates its device range).
 *   - `write` sends `len` bytes in one START..STOP transaction.
 *   - `read` reads `len` bytes in one START..STOP transaction.
 *   - Return 0 on success or a negative udb_i2c_status_t value. Any other
 *     non-zero return is normalised to UDB_I2C_ERR_BUS by the helpers below.
 *
 * Register helpers use the common "write register pointer, then read/write
 * data" scheme (8-bit register pointer, up to 16 data bytes per write). The
 * read helper emits a pointer write followed by a separate read transaction
 * (STOP + START, no repeated START); both INA226 and MCP23017 support this.
 * A future bus backend may implement combined transactions internally.
 */
#ifndef UDB_I2C_H
#define UDB_I2C_H

#include <stddef.h>
#include <stdint.h>

#define UDB_I2C_ADDR7_MAX 0x7Fu
#define UDB_I2C_REG_WRITE_MAX 16u

typedef enum {
    UDB_I2C_OK = 0,
    UDB_I2C_ERR_ARG = -1,     /* invalid argument / unsupported helper call */
    UDB_I2C_ERR_NACK = -2,    /* address or data not acknowledged */
    UDB_I2C_ERR_TIMEOUT = -3, /* bus timeout / stuck bus */
    UDB_I2C_ERR_BUS = -4      /* any other bus/controller error */
} udb_i2c_status_t;

typedef struct udb_i2c_bus {
    void *ctx;
    int (*write)(void *ctx, uint8_t addr7, const uint8_t *data, size_t len);
    int (*read)(void *ctx, uint8_t addr7, uint8_t *data, size_t len);
} udb_i2c_bus_t;

/*
 * Write `len` data bytes to 8-bit register `reg` of device `addr7`.
 * `len` must be 1..UDB_I2C_REG_WRITE_MAX. Returns 0 or a negative status.
 */
int udb_i2c_write_reg(const udb_i2c_bus_t *bus, uint8_t addr7, uint8_t reg,
                      const uint8_t *data, size_t len);

/*
 * Read `len` bytes starting at 8-bit register `reg` of device `addr7`.
 * `len` must be >= 1. Returns 0 or a negative status.
 */
int udb_i2c_read_reg(const udb_i2c_bus_t *bus, uint8_t addr7, uint8_t reg,
                     uint8_t *data, size_t len);

/* 16-bit big-endian register convenience functions. */
int udb_i2c_write_reg16(const udb_i2c_bus_t *bus, uint8_t addr7, uint8_t reg,
                        uint16_t value);
int udb_i2c_read_reg16(const udb_i2c_bus_t *bus, uint8_t addr7, uint8_t reg,
                       uint16_t *value);

/* 24-bit and 40-bit big-endian register convenience functions (INA228). */
int udb_i2c_write_reg24(const udb_i2c_bus_t *bus, uint8_t addr7, uint8_t reg,
                        uint32_t value);
int udb_i2c_read_reg24(const udb_i2c_bus_t *bus, uint8_t addr7, uint8_t reg,
                       uint32_t *value);
int udb_i2c_write_reg40(const udb_i2c_bus_t *bus, uint8_t addr7, uint8_t reg,
                        uint64_t value);
int udb_i2c_read_reg40(const udb_i2c_bus_t *bus, uint8_t addr7, uint8_t reg,
                       uint64_t *value);

#endif /* UDB_I2C_H */
