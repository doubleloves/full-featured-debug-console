/*
 * fake_i2c.h - deterministic fake I2C bus + device models for host unit tests.
 *
 * Not part of the firmware. It provides:
 *   - a transaction log (address, direction, bytes) for register-sequence checks
 *   - a "raw" 16-bit-register device model (INA226-style): 8-bit register
 *     pointer, 16-bit words big-endian on the wire, pointer auto-increments per
 *     word; power-on defaults are INA226 CONFIG=0x4127, manufacturer=0x5449,
 *     die ID=0x2260. Tests write raw measurement registers directly.
 *   - an INA228 model: mixed-width 16/24/40-bit registers with the datasheet
 *     power-on IDs (manufacturer 0x5449, die ID 0x2281), ADC_CONFIG reset
 *     0xFB68 and SHUNT_CAL reset 0x1000. Tests set raw result registers and
 *     the driver applies the datasheet scaling. Register widths follow the
 *     INA228 map (see ina228_width() in fake_i2c.c).
 *   - an MCP23017 model (BANK=0 / sequential only): IODIR, GPPU, OLAT, IOCON
 *     plus GPIO pin semantics (input pins read external level or pull-up,
 *     output pins read the latch; writing GPIO writes OLAT; reads of GPIOA/B
 *     are computed). External input pins can be "driven" to a level or left
 *     floating (then the internal pull-up decides).
 *   - error injection: absent address, persistent NACK on read/write, NACK on
 *     the Nth write/read attempt, or an arbitrary forced bus error code.
 *
 * All state is in the caller-owned fake_i2c_t; no malloc, no threads.
 */
#ifndef UDB_FAKE_I2C_H
#define UDB_FAKE_I2C_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "udb_i2c.h"

#define FAKE_I2C_MAX_DEVICES 8
#define FAKE_I2C_LOG_MAX 128
#define FAKE_I2C_LOG_BYTES 8
#define FAKE_I2C_REG_COUNT 256

typedef enum {
    FAKE_I2C_DEV_RAW = 0,     /* INA226-style 16-bit register device */
    FAKE_I2C_DEV_MCP23017 = 1, /* MCP23017 model, BANK=0/sequential */
    FAKE_I2C_DEV_INA228 = 2   /* INA228 model: 16/24/40-bit registers */
} fake_i2c_kind_t;

typedef struct {
    uint8_t addr7;
    bool is_read;
    size_t len; /* actual transaction length; data[] is truncated to LOG_BYTES */
    uint8_t data[FAKE_I2C_LOG_BYTES];
} fake_i2c_txn_t;

typedef struct {
    bool present;
    fake_i2c_kind_t kind;
    uint8_t addr7;
    uint8_t ptr;

    uint16_t regs16[FAKE_I2C_REG_COUNT]; /* raw device: 16-bit registers */
    uint8_t regs8[FAKE_I2C_REG_COUNT];   /* MCP23017: 8-bit registers */
    uint8_t ina228[FAKE_I2C_REG_COUNT][5]; /* INA228: up to 5 bytes, MSB first */

    /* MCP23017 external input pins: bit=1 in driven[] means externally driven
     * to the corresponding bit of value[]; otherwise the pin floats and a
     * pull-up (if enabled) reads 1. */
    uint8_t mcp_input_value[2];
    uint8_t mcp_input_driven[2];

    /* Error injection. */
    bool nack_write;  /* every write transaction NACKs */
    bool nack_read;   /* every read transaction NACKs */
    int forced_error; /* non-zero => every operation returns this value */
    uint32_t write_attempts;      /* includes pointer writes and failed attempts */
    uint32_t read_attempts;       /* includes failed attempts */
    uint32_t fail_write_number;   /* 1-based write attempt to NACK; 0 = off */
    uint32_t fail_read_number;    /* 1-based read attempt to NACK; 0 = off */
} fake_i2c_device_t;

typedef struct {
    udb_i2c_bus_t iface;
    fake_i2c_device_t devices[FAKE_I2C_MAX_DEVICES];
    fake_i2c_txn_t log[FAKE_I2C_LOG_MAX];
    size_t log_count;
    uint32_t write_calls; /* every bus->write invocation, including NACKed/absent */
    uint32_t read_calls;  /* every bus->read invocation */
} fake_i2c_t;

/* Zero the bus and install the fake callbacks into bus->iface. */
void fake_i2c_init(fake_i2c_t *bus);

/* Return the udb_i2c_bus_t vtable backed by this fake bus. */
const udb_i2c_bus_t *fake_i2c_interface(fake_i2c_t *bus);

/* Attach a device (or reset an existing device at addr7) and return it. */
fake_i2c_device_t *fake_i2c_attach(fake_i2c_t *bus, uint8_t addr7,
                                   fake_i2c_kind_t kind);

/* Find an attached device, or NULL. */
fake_i2c_device_t *fake_i2c_find(fake_i2c_t *bus, uint8_t addr7);

void fake_i2c_reset_log(fake_i2c_t *bus);

/* Raw-device register helpers (bypass the bus; use for setup/assertions). */
void fake_i2c_set_reg16(fake_i2c_device_t *dev, uint8_t reg, uint16_t value);
uint16_t fake_i2c_get_reg16(const fake_i2c_device_t *dev, uint8_t reg);

/* INA228 model register helpers (width-aware: 16, 24 or 40 bits, MSB first). */
void fake_i2c_set_ina228_reg(fake_i2c_device_t *dev, uint8_t reg, uint64_t value);
uint64_t fake_i2c_get_ina228_reg(const fake_i2c_device_t *dev, uint8_t reg);

/* MCP23017 external pin stimulus for port 0 (A) / 1 (B). */
void fake_i2c_set_input(fake_i2c_device_t *dev, int port, uint8_t driven_mask,
                        uint8_t value);

#endif /* UDB_FAKE_I2C_H */
