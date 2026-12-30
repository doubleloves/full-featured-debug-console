/*
 * driver_tests.c - host unit tests for udb_i2c / udb_ina226 / udb_mcp23017.
 *
 * Uses the deterministic fake bus in fake_i2c.c. No Pico SDK, no hardware.
 *
 * Usage:
 *   udb_driver_tests                 run all tests (TAP-like output)
 *   udb_driver_tests --list          print one test name per line
 *   udb_driver_tests --run <name>    run one test; exit 0/1
 *
 * tests/test_drivers.py discovers cases via --list and runs each one inside
 * the Python unittest suite; the Makefile's `driver-test` target runs the
 * whole binary directly.
 */
#include <stdarg.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "fake_i2c.h"
#include "udb_i2c.h"
#include "udb_board.h"
#include "udb_ina228.h"
#include "udb_ina226.h"
#include "udb_mcp23017.h"

/* -------------------------------------------------------------------------- */
/* Mini test framework                                                        */
/* -------------------------------------------------------------------------- */

static int g_failures;
static const char *g_current = "";

static void t_fail(const char *file, int line, const char *fmt, ...) {
    va_list args;
    printf("# FAIL %s:%d [%s]: ", file, line, g_current);
    va_start(args, fmt);
    vprintf(fmt, args);
    va_end(args);
    printf("\n");
    g_failures++;
}

#define T_REQUIRE(cond)                                                           \
    do {                                                                          \
        if (!(cond)) {                                                            \
            t_fail(__FILE__, __LINE__, "%s", #cond);                              \
            return;                                                               \
        }                                                                         \
    } while (0)

#define T_REQUIRE_EQ_INT(actual, expected)                                        \
    do {                                                                          \
        long long actual_ = (long long)(actual);                                  \
        long long expected_ = (long long)(expected);                              \
        if (actual_ != expected_) {                                               \
            t_fail(__FILE__, __LINE__, "%s == %lld, expected %lld", #actual,      \
                   actual_, expected_);                                           \
            return;                                                               \
        }                                                                         \
    } while (0)

static int hex_nibble(char c) {
    if (c >= '0' && c <= '9') {
        return c - '0';
    }
    if (c >= 'a' && c <= 'f') {
        return c - 'a' + 10;
    }
    if (c >= 'A' && c <= 'F') {
        return c - 'A' + 10;
    }
    return -1;
}

/* Compare one logged transaction against expected hex bytes, e.g. "05 15 BD". */
static bool txn_matches_hex(const fake_i2c_t *bus, size_t index, uint8_t addr7,
                            bool is_read, const char *hex) {
    if (index >= bus->log_count) {
        return false;
    }
    const fake_i2c_txn_t *txn = &bus->log[index];
    if (txn->addr7 != addr7 || txn->is_read != is_read) {
        return false;
    }
    uint8_t expected[FAKE_I2C_LOG_BYTES];
    size_t count = 0;
    const char *p = hex;
    while (*p != '\0') {
        while (*p == ' ') {
            p++;
        }
        if (*p == '\0') {
            break;
        }
        int hi = hex_nibble(p[0]);
        int lo = (p[1] != '\0') ? hex_nibble(p[1]) : -1;
        if (hi < 0 || lo < 0 || count >= FAKE_I2C_LOG_BYTES) {
            return false;
        }
        expected[count++] = (uint8_t)((hi << 4) | lo);
        p += 2;
    }
    if (txn->len != count) {
        return false;
    }
    return memcmp(txn->data, expected, count) == 0;
}

#define T_REQUIRE_TXN(bus_, index_, addr_, is_read_, hex_)                        \
    do {                                                                          \
        if (!txn_matches_hex((bus_), (size_t)(index_), (uint8_t)(addr_),          \
                             (bool)(is_read_), (hex_))) {                         \
            t_fail(__FILE__, __LINE__,                                            \
                   "transaction %zu does not match addr=0x%02X read=%d bytes=\"%s\"", \
                   (size_t)(index_), (unsigned)(addr_), (int)(is_read_), (hex_)); \
            return;                                                               \
        }                                                                         \
    } while (0)

/* INA228 20-bit results live in bits 23:4 of the 24-bit register. These
 * helpers build the raw register values the device would return. */
static uint32_t ina228_raw20(int32_t code) {
    return (((uint32_t)code) & 0xFFFFFu) << 4;
}

static uint32_t ina228_raw20_with_reserved_bits(int32_t code) {
    return ((((uint32_t)code) & 0xFFFFFu) << 4) | 0x0Fu;
}

static uint64_t ina228_raw40(int64_t code) {
    return ((uint64_t)code) & 0xFFFFFFFFFFull;
}

/*
 * Init a default-configured INA228 (range 0, AVG_16, 1052 us, continuous
 * shunt+bus) on a fresh fake bus. Returns the attached device via *chip and
 * the initialized driver via *dev. Used by the read/scaling tests.
 */
static bool ina228_prepare(fake_i2c_t *fake, fake_i2c_device_t **chip,
                           udb_ina228_t *dev, uint8_t addr7, uint32_t shunt_uohm,
                           uint32_t max_current_ma) {
    fake_i2c_init(fake);
    *chip = fake_i2c_attach(fake, addr7, FAKE_I2C_DEV_INA228);
    if (*chip == NULL) {
        return false;
    }
    const udb_i2c_bus_t *bus = fake_i2c_interface(fake);
    udb_ina228_config_t config;
    if (udb_ina228_default_config(&config, shunt_uohm, max_current_ma) !=
        UDB_INA228_OK) {
        return false;
    }
    return udb_ina228_init(dev, bus, addr7, &config) == UDB_INA228_OK;
}

/* Board test addresses/shunts mirror the documented provisional UDB-1 baseline
 * (not hardcoded by udb_board): target INA226 0x40, input INA226 0x41,
 * ext-high INA228 0x44 (10 mOhm/5 A), ext-low INA228 0x45 (1 Ohm/50 mA),
 * MCP23017 ctrl 0x20. */
#define BOARD_TARGET_ADDR 0x40u
#define BOARD_INPUT_ADDR 0x41u
#define BOARD_EXT_HIGH_ADDR 0x44u
#define BOARD_EXT_LOW_ADDR 0x45u
#define BOARD_CTRL_ADDR 0x20u
#define BOARD_CTRL_ALT_ADDR 0x21u

static bool board_attach_defaults(fake_i2c_t *fake) {
    fake_i2c_init(fake);
    return fake_i2c_attach(fake, BOARD_TARGET_ADDR, FAKE_I2C_DEV_RAW) != NULL &&
           fake_i2c_attach(fake, BOARD_INPUT_ADDR, FAKE_I2C_DEV_RAW) != NULL &&
           fake_i2c_attach(fake, BOARD_EXT_HIGH_ADDR, FAKE_I2C_DEV_INA228) != NULL &&
           fake_i2c_attach(fake, BOARD_EXT_LOW_ADDR, FAKE_I2C_DEV_INA228) != NULL &&
           fake_i2c_attach(fake, BOARD_CTRL_ADDR, FAKE_I2C_DEV_MCP23017) != NULL;
}

static udb_board_config_t board_default_config(fake_i2c_t *fake) {
    udb_board_config_t config;
    memset(&config, 0, sizeof(config));
    config.i2c = fake_i2c_interface(fake);
    config.target = (udb_board_ina226_spec_t){BOARD_TARGET_ADDR, 10000u, 3000u};
    config.input = (udb_board_ina226_spec_t){BOARD_INPUT_ADDR, 10000u, 3000u};
    config.ext_high = (udb_board_ina228_spec_t){BOARD_EXT_HIGH_ADDR, 10000u, 5000u,
                                                UDB_INA228_ADC_RANGE_163_84MV};
    config.ext_low = (udb_board_ina228_spec_t){BOARD_EXT_LOW_ADDR, 1000000u, 50u,
                                               UDB_INA228_ADC_RANGE_163_84MV};
    config.ctrl_addr7 = BOARD_CTRL_ADDR;
    config.ctrl_port = UDB_MCP23017_PORT_A;
    config.optional_mask = 0;
    return config;
}

static bool board_prepare_default(fake_i2c_t *fake, udb_board_t *board) {
    if (!board_attach_defaults(fake)) {
        return false;
    }
    udb_board_config_t config = board_default_config(fake);
    return udb_board_init(board, &config) == UDB_BOARD_OK;
}

/* Program INA226 result registers: bus raw (1.25 mV/LSB), current raw (signed),
 * power raw (25 x Current_LSB). */
static void board_set_ina226(fake_i2c_t *fake, uint8_t addr7, uint16_t bus_raw,
                             uint16_t current_raw, uint16_t power_raw) {
    fake_i2c_device_t *chip = fake_i2c_find(fake, addr7);
    if (chip != NULL) {
        fake_i2c_set_reg16(chip, 0x02u, bus_raw);
        fake_i2c_set_reg16(chip, 0x04u, current_raw);
        fake_i2c_set_reg16(chip, 0x03u, power_raw);
    }
}

/* Program INA228 20-bit VSHUNT/VBUS/CURRENT codes and 24-bit POWER. */
static void board_set_ina228(fake_i2c_t *fake, uint8_t addr7, int32_t bus20,
                             int32_t current20, uint32_t power24) {
    fake_i2c_device_t *chip = fake_i2c_find(fake, addr7);
    if (chip != NULL) {
        fake_i2c_set_ina228_reg(chip, UDB_INA228_REG_VBUS, ina228_raw20(bus20));
        fake_i2c_set_ina228_reg(chip, UDB_INA228_REG_CURRENT, ina228_raw20(current20));
        fake_i2c_set_ina228_reg(chip, UDB_INA228_REG_POWER, power24);
    }
}

/* Expected full-scale decimal values for the default board configuration:
 * target: 3300 mV / 110 mA / 11500 mW (1200 * 92 uA = 110.4 mA; 5000 * 2.3 mW)
 * pd:     7680 mV / 74 mA / 6900 mW (800 * 92 uA = 73.6 mA; 3000 * 2.3 mW)
 * ext hi: 48000 mV / 5000 mA / 32000 mW (10 uA/LSB)
 * ext lo: 2500 mV / 50 mA / 50 mW (1 uA/LSB; 15625 * 3.2 uW = 50 mW) */
static void board_set_default_measurements(fake_i2c_t *fake) {
    board_set_ina226(fake, BOARD_TARGET_ADDR, 2640u, 1200u, 5000u);
    board_set_ina226(fake, BOARD_INPUT_ADDR, 6144u, 800u, 3000u);
    board_set_ina228(fake, BOARD_EXT_HIGH_ADDR, 245760, 500000, 1000000u);
    board_set_ina228(fake, BOARD_EXT_LOW_ADDR, 12800, 50000, 15625u);
}

static bool board_sample_equals(const udb_sample_t *sample, uint32_t mv, uint32_t ma,
                                uint32_t mw, udb_range_t range) {
    return sample->mv == mv && sample->ma == ma && sample->mw == mw &&
           sample->range == range;
}

static udb_sample_t board_sentinel(void) {
    udb_sample_t sample;
    sample.mv = 0xDEADBEEFu;
    sample.ma = 0x12345678u;
    sample.mw = 0xCAFEBABEu;
    sample.range = UDB_RANGE_LOW;
    return sample;
}

static bool board_sentinel_unchanged(const udb_sample_t *sample) {
    return sample->mv == 0xDEADBEEFu && sample->ma == 0x12345678u &&
           sample->mw == 0xCAFEBABEu && sample->range == UDB_RANGE_LOW;
}

static bool log_all_addresses(const fake_i2c_t *fake, uint8_t addr7) {
    for (size_t i = 0; i < fake->log_count; i++) {
        if (fake->log[i].addr7 != addr7) {
            return false;
        }
    }
    return true;
}

/* -------------------------------------------------------------------------- */
/* udb_i2c helper tests                                                       */
/* -------------------------------------------------------------------------- */

static void test_i2c_write_reg_pointer_and_data(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x40, FAKE_I2C_DEV_RAW);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    const uint8_t data[2] = {0x12, 0x34};

    T_REQUIRE_EQ_INT(udb_i2c_write_reg(bus, 0x40, 0x05, data, 2), UDB_I2C_OK);
    T_REQUIRE_EQ_INT(fake.log_count, 1);
    T_REQUIRE_TXN(&fake, 0, 0x40, false, "05 12 34");
    T_REQUIRE_EQ_INT(fake_i2c_get_reg16(chip, 0x05), 0x1234);
    T_REQUIRE_EQ_INT(chip->ptr, 0x06);
    T_REQUIRE_EQ_INT(fake.read_calls, 0);
}

static void test_i2c_write_reg16_big_endian(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x40, FAKE_I2C_DEV_RAW);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);

    T_REQUIRE_EQ_INT(udb_i2c_write_reg16(bus, 0x40, 0x00, 0x4527), UDB_I2C_OK);
    T_REQUIRE_TXN(&fake, 0, 0x40, false, "00 45 27");
    T_REQUIRE_EQ_INT(fake_i2c_get_reg16(chip, 0x00), 0x4527);
    T_REQUIRE_EQ_INT(fake.log_count, 1);
}

static void test_i2c_read_reg_pointer_then_read(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x40, FAKE_I2C_DEV_RAW);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    fake_i2c_set_reg16(chip, 0x02, 2640u); /* 0x0A50 */

    uint8_t data[2] = {0, 0};
    T_REQUIRE_EQ_INT(udb_i2c_read_reg(bus, 0x40, 0x02, data, 2), UDB_I2C_OK);
    T_REQUIRE_EQ_INT(data[0], 0x0A);
    T_REQUIRE_EQ_INT(data[1], 0x50);
    T_REQUIRE_EQ_INT(fake.log_count, 2);
    T_REQUIRE_TXN(&fake, 0, 0x40, false, "02");
    T_REQUIRE_TXN(&fake, 1, 0x40, true, "0A 50");
    T_REQUIRE_EQ_INT(chip->ptr, 0x03);
}

static void test_i2c_read_reg16_word_order(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x40, FAKE_I2C_DEV_RAW);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    fake_i2c_set_reg16(chip, UDB_INA226_REG_MANUFACTURER_ID, 0x5449u);
    fake_i2c_set_reg16(chip, UDB_INA226_REG_DEVICE_ID, 0x2260u);

    uint16_t value = 0;
    T_REQUIRE_EQ_INT(udb_i2c_read_reg16(bus, 0x40, 0xFE, &value), UDB_I2C_OK);
    T_REQUIRE_EQ_INT(value, 0x5449);
    T_REQUIRE_TXN(&fake, 0, 0x40, false, "FE");
    T_REQUIRE_TXN(&fake, 1, 0x40, true, "54 49");

    value = 0;
    T_REQUIRE_EQ_INT(udb_i2c_read_reg16(bus, 0x40, 0xFF, &value), UDB_I2C_OK);
    T_REQUIRE_EQ_INT(value, 0x2260);
    T_REQUIRE_TXN(&fake, 2, 0x40, false, "FF");
    T_REQUIRE_TXN(&fake, 3, 0x40, true, "22 60");
}

static void test_i2c_helper_arg_validation(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    udb_i2c_bus_t empty;
    memset(&empty, 0, sizeof(empty));
    const uint8_t data[2] = {0x01, 0x02};
    uint8_t out[2] = {0, 0};
    uint16_t value = 0;

    T_REQUIRE_EQ_INT(udb_i2c_write_reg(NULL, 0x40, 0x00, data, 2), UDB_I2C_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_i2c_write_reg(bus, 0x40, 0x00, NULL, 2), UDB_I2C_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_i2c_write_reg(bus, 0x80, 0x00, data, 2), UDB_I2C_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_i2c_write_reg(bus, 0x40, 0x00, data, 0), UDB_I2C_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_i2c_write_reg(bus, 0x40, 0x00, data, UDB_I2C_REG_WRITE_MAX + 1),
                     UDB_I2C_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_i2c_write_reg(&empty, 0x40, 0x00, data, 2), UDB_I2C_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_i2c_write_reg16(NULL, 0x40, 0x00, 0x1234), UDB_I2C_ERR_ARG);

    T_REQUIRE_EQ_INT(udb_i2c_read_reg(NULL, 0x40, 0x00, out, 2), UDB_I2C_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_i2c_read_reg(bus, 0x40, 0x00, NULL, 2), UDB_I2C_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_i2c_read_reg(bus, 0x80, 0x00, out, 2), UDB_I2C_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_i2c_read_reg(bus, 0x40, 0x00, out, 0), UDB_I2C_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_i2c_read_reg(&empty, 0x40, 0x00, out, 2), UDB_I2C_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_i2c_read_reg16(bus, 0x40, 0x00, NULL), UDB_I2C_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_i2c_read_reg16(NULL, 0x40, 0x00, &value), UDB_I2C_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_i2c_read_reg16(bus, 0x40, 0x00, &value), UDB_I2C_ERR_NACK);

    /* None of the rejected calls reached the bus (the final read reached it
     * only to find no device). */
    T_REQUIRE_EQ_INT(fake.write_calls, 1);
    T_REQUIRE_EQ_INT(fake.read_calls, 0);
    T_REQUIRE_EQ_INT(fake.log_count, 0);
    T_REQUIRE_EQ_INT(value, 0);
}

static void test_i2c_helper_nack_and_error_mapping(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x40, FAKE_I2C_DEV_RAW);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    const uint8_t data[2] = {0x00, 0x00};
    uint16_t value = 0;

    /* Absent address: NACK on the pointer write. */
    T_REQUIRE_EQ_INT(udb_i2c_write_reg(bus, 0x41, 0x00, data, 2), UDB_I2C_ERR_NACK);
    T_REQUIRE_EQ_INT(udb_i2c_read_reg16(bus, 0x41, 0x00, &value), UDB_I2C_ERR_NACK);

    chip->nack_write = true;
    T_REQUIRE_EQ_INT(udb_i2c_write_reg16(bus, 0x40, 0x00, 0x1234), UDB_I2C_ERR_NACK);
    T_REQUIRE_EQ_INT(udb_i2c_read_reg16(bus, 0x40, 0x00, &value), UDB_I2C_ERR_NACK);
    chip->nack_write = false;

    /* Pointer write succeeds, then the data read is NACKed. */
    chip->nack_read = true;
    T_REQUIRE_EQ_INT(udb_i2c_read_reg16(bus, 0x40, 0x00, &value), UDB_I2C_ERR_NACK);
    chip->nack_read = false;

    chip->forced_error = UDB_I2C_ERR_TIMEOUT;
    T_REQUIRE_EQ_INT(udb_i2c_write_reg16(bus, 0x40, 0x00, 0x1234), UDB_I2C_ERR_TIMEOUT);
    T_REQUIRE_EQ_INT(udb_i2c_read_reg16(bus, 0x40, 0x00, &value), UDB_I2C_ERR_TIMEOUT);
    chip->forced_error = UDB_I2C_ERR_BUS;
    T_REQUIRE_EQ_INT(udb_i2c_write_reg16(bus, 0x40, 0x00, 0x1234), UDB_I2C_ERR_BUS);
    chip->forced_error = 1234; /* non-status value is normalised to a bus error */
    T_REQUIRE_EQ_INT(udb_i2c_write_reg16(bus, 0x40, 0x00, 0x1234), UDB_I2C_ERR_BUS);
    T_REQUIRE_EQ_INT(udb_i2c_read_reg16(bus, 0x40, 0x00, &value), UDB_I2C_ERR_BUS);
    chip->forced_error = 0;

    /* Recovers cleanly once the error injection is removed. */
    T_REQUIRE_EQ_INT(udb_i2c_write_reg16(bus, 0x40, 0x00, 0x4527), UDB_I2C_OK);
    T_REQUIRE_EQ_INT(fake_i2c_get_reg16(chip, 0x00), 0x4527);
    T_REQUIRE_EQ_INT(udb_i2c_read_reg16(bus, 0x40, 0x00, &value), UDB_I2C_OK);
    T_REQUIRE_EQ_INT(value, 0x4527);
}

static void test_i2c_max_write_payload(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x40, FAKE_I2C_DEV_RAW);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    uint8_t payload[UDB_I2C_REG_WRITE_MAX];
    for (size_t i = 0; i < sizeof(payload); i++) {
        payload[i] = (uint8_t)(i + 1u);
    }

    T_REQUIRE_EQ_INT(udb_i2c_write_reg(bus, 0x40, 0x10, payload, sizeof(payload)),
                     UDB_I2C_OK);
    T_REQUIRE_EQ_INT(fake.log_count, 1);
    T_REQUIRE_EQ_INT(fake.log[0].len, 17);
    T_REQUIRE_EQ_INT(fake_i2c_get_reg16(chip, 0x10), 0x0102);
    T_REQUIRE_EQ_INT(fake_i2c_get_reg16(chip, 0x11), 0x0304);
    T_REQUIRE_EQ_INT(fake_i2c_get_reg16(chip, 0x17), 0x0F10);
    T_REQUIRE_EQ_INT(chip->ptr, 0x18);
}

/* -------------------------------------------------------------------------- */
/* INA226 tests                                                               */
/* -------------------------------------------------------------------------- */

static void test_ina226_default_config(void) {
    udb_ina226_config_t config;
    memset(&config, 0, sizeof(config));
    T_REQUIRE_EQ_INT(udb_ina226_default_config(&config, 10000u, 3000u), UDB_INA226_OK);
    T_REQUIRE_EQ_INT(config.shunt_uohm, 10000);
    T_REQUIRE_EQ_INT(config.max_current_ma, 3000);
    T_REQUIRE_EQ_INT(config.averaging, UDB_INA226_AVG_16);
    T_REQUIRE_EQ_INT(config.bus_conversion_time, UDB_INA226_CONV_1100US);
    T_REQUIRE_EQ_INT(config.shunt_conversion_time, UDB_INA226_CONV_1100US);
    T_REQUIRE_EQ_INT(config.mode, UDB_INA226_MODE_SHUNT_BUS_CONTINUOUS);
    T_REQUIRE_EQ_INT(udb_ina226_default_config(NULL, 10000u, 3000u), UDB_INA226_ERR_ARG);
}

/*
 * Target monitor example used by the design docs: 10 mOhm shunt, 3 A maximum.
 * Current_LSB = ceil(3,000,000 uA / 32767) = 92 uA.
 * CAL = round(5.12e9 / (92 * 10000)) = 5565 (0x15BD).
 */
static void test_ina226_init_sequence_target_10mohm_3a(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x40, FAKE_I2C_DEV_RAW);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);

    udb_ina226_config_t config;
    T_REQUIRE_EQ_INT(udb_ina226_default_config(&config, 10000u, 3000u), UDB_INA226_OK);
    udb_ina226_t dev;
    T_REQUIRE_EQ_INT(udb_ina226_init(&dev, bus, 0x40, &config), UDB_INA226_OK);

    T_REQUIRE(dev.initialized);
    T_REQUIRE_EQ_INT(dev.addr7, 0x40);
    T_REQUIRE_EQ_INT(dev.config, 0x4527);
    T_REQUIRE_EQ_INT(dev.calibration, 5565);
    T_REQUIRE_EQ_INT(dev.current_lsb_ua, 92);
    T_REQUIRE_EQ_INT(dev.shunt_uohm, 10000);
    T_REQUIRE_EQ_INT(dev.max_current_ma, 3000);

    /* IDs are read first, then CONFIG (0x4527) and CALIBRATION (0x15BD). */
    T_REQUIRE_EQ_INT(fake.log_count, 6);
    T_REQUIRE_TXN(&fake, 0, 0x40, false, "FE");
    T_REQUIRE_TXN(&fake, 1, 0x40, true, "54 49");
    T_REQUIRE_TXN(&fake, 2, 0x40, false, "FF");
    T_REQUIRE_TXN(&fake, 3, 0x40, true, "22 60");
    T_REQUIRE_TXN(&fake, 4, 0x40, false, "00 45 27");
    T_REQUIRE_TXN(&fake, 5, 0x40, false, "05 15 BD");
    T_REQUIRE_EQ_INT(fake_i2c_get_reg16(chip, 0x00), 0x4527);
    T_REQUIRE_EQ_INT(fake_i2c_get_reg16(chip, 0x05), 5565);
    T_REQUIRE_EQ_INT(chip->write_attempts, 4);
    T_REQUIRE_EQ_INT(chip->read_attempts, 2);
}

static void test_ina226_init_calibration_input_5a(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x4F, FAKE_I2C_DEV_RAW);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);

    udb_ina226_config_t config;
    T_REQUIRE_EQ_INT(udb_ina226_default_config(&config, 10000u, 5000u), UDB_INA226_OK);
    udb_ina226_t dev;
    /* 0x4F is the top of the INA226 address range. */
    T_REQUIRE_EQ_INT(udb_ina226_init(&dev, bus, 0x4F, &config), UDB_INA226_OK);
    /* LSB = ceil(5,000,000 / 32767) = 153 uA; CAL = 3346 (0x0D12). */
    T_REQUIRE_EQ_INT(dev.current_lsb_ua, 153);
    T_REQUIRE_EQ_INT(dev.calibration, 3346);
    T_REQUIRE_EQ_INT(fake_i2c_get_reg16(chip, 0x05), 3346);
    T_REQUIRE_EQ_INT(fake.log_count, 6);
    T_REQUIRE_TXN(&fake, 0, 0x4F, false, "FE");
    T_REQUIRE_TXN(&fake, 1, 0x4F, true, "54 49");
    T_REQUIRE_TXN(&fake, 2, 0x4F, false, "FF");
    T_REQUIRE_TXN(&fake, 3, 0x4F, true, "22 60");
    T_REQUIRE_TXN(&fake, 4, 0x4F, false, "00 45 27");
    T_REQUIRE_TXN(&fake, 5, 0x4F, false, "05 0D 12");
}

/*
 * Very small shunt (1 uOhm) with a 1 A maximum: the naive Current_LSB
 * (ceil(1,000,000 / 32767) = 31 uA) would overflow CAL; the driver must pick
 * the smallest LSB that keeps CAL <= 65535, i.e. 78126 uA with CAL = 65535.
 */
static void test_ina226_init_calibration_clamped(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x40, FAKE_I2C_DEV_RAW);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);

    udb_ina226_config_t config;
    T_REQUIRE_EQ_INT(udb_ina226_default_config(&config, 1u, 1000u), UDB_INA226_OK);
    udb_ina226_t dev;
    T_REQUIRE_EQ_INT(udb_ina226_init(&dev, bus, 0x40, &config), UDB_INA226_OK);
    T_REQUIRE_EQ_INT(dev.current_lsb_ua, 78126);
    T_REQUIRE_EQ_INT(dev.calibration, 65535);
    T_REQUIRE_EQ_INT(fake_i2c_get_reg16(chip, 0x05), 65535);
    T_REQUIRE_TXN(&fake, 5, 0x40, false, "05 FF FF");
}

/*
 * 10 mOhm, 8192 mA is exactly the 81.92 mV shunt full scale; 8193 mA must be
 * rejected before any bus traffic. 8192 mA is a power of two, so this also
 * proves the expected-current LSB uses 32767 (not 32768): LSB = 251 uA,
 * CAL = 2040 (0x07F8).
 */
static void test_ina226_init_full_scale_boundary(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x40, FAKE_I2C_DEV_RAW);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);

    udb_ina226_config_t config;
    T_REQUIRE_EQ_INT(udb_ina226_default_config(&config, 10000u, 8192u), UDB_INA226_OK);
    udb_ina226_t dev;
    T_REQUIRE_EQ_INT(udb_ina226_init(&dev, bus, 0x40, &config), UDB_INA226_OK);
    T_REQUIRE_EQ_INT(dev.current_lsb_ua, 251);
    T_REQUIRE_EQ_INT(dev.calibration, 2040);
    T_REQUIRE_TXN(&fake, 5, 0x40, false, "05 07 F8");

    fake_i2c_reset_log(&fake);
    udb_ina226_config_t too_big;
    T_REQUIRE_EQ_INT(udb_ina226_default_config(&too_big, 10000u, 8193u), UDB_INA226_OK);
    udb_ina226_t rejected;
    T_REQUIRE_EQ_INT(udb_ina226_init(&rejected, bus, 0x40, &too_big), UDB_INA226_ERR_RANGE);
    T_REQUIRE(!rejected.initialized);
    T_REQUIRE_EQ_INT(fake.log_count, 0);
    T_REQUIRE_EQ_INT(fake.write_calls, 0);
    T_REQUIRE_EQ_INT(fake.read_calls, 0);
}

static void test_ina226_init_rejects_bad_args(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x40, FAKE_I2C_DEV_RAW);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    udb_ina226_config_t config;
    T_REQUIRE_EQ_INT(udb_ina226_default_config(&config, 10000u, 3000u), UDB_INA226_OK);
    udb_ina226_t dev;

    T_REQUIRE_EQ_INT(udb_ina226_init(NULL, bus, 0x40, &config), UDB_INA226_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_ina226_init(&dev, NULL, 0x40, &config), UDB_INA226_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_ina226_init(&dev, bus, 0x40, NULL), UDB_INA226_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_ina226_init(&dev, bus, 0x3F, &config), UDB_INA226_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_ina226_init(&dev, bus, 0x50, &config), UDB_INA226_ERR_ARG);

    udb_i2c_bus_t partial = *bus;
    partial.write = NULL;
    T_REQUIRE_EQ_INT(udb_ina226_init(&dev, &partial, 0x40, &config), UDB_INA226_ERR_ARG);
    partial = *bus;
    partial.read = NULL;
    T_REQUIRE_EQ_INT(udb_ina226_init(&dev, &partial, 0x40, &config), UDB_INA226_ERR_ARG);

    T_REQUIRE(!dev.initialized);
    T_REQUIRE_EQ_INT(fake.write_calls, 0);
    T_REQUIRE_EQ_INT(fake.read_calls, 0);
    T_REQUIRE_EQ_INT(fake.log_count, 0);
}

static void test_ina226_init_rejects_out_of_range_config(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x40, FAKE_I2C_DEV_RAW);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    udb_ina226_config_t base;
    T_REQUIRE_EQ_INT(udb_ina226_default_config(&base, 10000u, 3000u), UDB_INA226_OK);
    udb_ina226_t dev;

    udb_ina226_config_t bad = base;
    bad.shunt_uohm = 0;
    T_REQUIRE_EQ_INT(udb_ina226_init(&dev, bus, 0x40, &bad), UDB_INA226_ERR_RANGE);
    bad = base;
    bad.max_current_ma = 0;
    T_REQUIRE_EQ_INT(udb_ina226_init(&dev, bus, 0x40, &bad), UDB_INA226_ERR_RANGE);
    bad = base;
    bad.shunt_uohm = UDB_INA226_SHUNT_UOHM_MAX + 1u;
    T_REQUIRE_EQ_INT(udb_ina226_init(&dev, bus, 0x40, &bad), UDB_INA226_ERR_RANGE);
    bad = base;
    bad.max_current_ma = UDB_INA226_MAX_CURRENT_MA_MAX + 1u;
    T_REQUIRE_EQ_INT(udb_ina226_init(&dev, bus, 0x40, &bad), UDB_INA226_ERR_RANGE);
    bad = base;
    bad.max_current_ma = 9000u; /* 90 mV across 10 mOhm > 81.92 mV */
    T_REQUIRE_EQ_INT(udb_ina226_init(&dev, bus, 0x40, &bad), UDB_INA226_ERR_RANGE);

    bad = base;
    bad.averaging = (udb_ina226_avg_t)8;
    T_REQUIRE_EQ_INT(udb_ina226_init(&dev, bus, 0x40, &bad), UDB_INA226_ERR_ARG);
    bad = base;
    bad.bus_conversion_time = (udb_ina226_conv_time_t)8;
    T_REQUIRE_EQ_INT(udb_ina226_init(&dev, bus, 0x40, &bad), UDB_INA226_ERR_ARG);
    bad = base;
    bad.shunt_conversion_time = (udb_ina226_conv_time_t)8;
    T_REQUIRE_EQ_INT(udb_ina226_init(&dev, bus, 0x40, &bad), UDB_INA226_ERR_ARG);
    bad = base;
    bad.mode = (udb_ina226_mode_t)8;
    T_REQUIRE_EQ_INT(udb_ina226_init(&dev, bus, 0x40, &bad), UDB_INA226_ERR_ARG);

    T_REQUIRE(!dev.initialized);
    T_REQUIRE_EQ_INT(fake.write_calls, 0);
    T_REQUIRE_EQ_INT(fake.read_calls, 0);
    T_REQUIRE_EQ_INT(fake.log_count, 0);
}

static void test_ina226_id_verification(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x40, FAKE_I2C_DEV_RAW);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    udb_ina226_config_t config;
    T_REQUIRE_EQ_INT(udb_ina226_default_config(&config, 10000u, 3000u), UDB_INA226_OK);
    udb_ina226_t dev;

    /* Wrong manufacturer ID: rejected before any configuration write. */
    fake_i2c_set_reg16(chip, UDB_INA226_REG_MANUFACTURER_ID, 0x1234u);
    T_REQUIRE_EQ_INT(udb_ina226_init(&dev, bus, 0x40, &config), UDB_INA226_ERR_ID);
    T_REQUIRE(!dev.initialized);
    T_REQUIRE_EQ_INT(fake.log_count, 2);
    T_REQUIRE_TXN(&fake, 0, 0x40, false, "FE");
    T_REQUIRE_TXN(&fake, 1, 0x40, true, "12 34");
    T_REQUIRE_EQ_INT(fake_i2c_get_reg16(chip, 0x00), 0x4127);
    T_REQUIRE_EQ_INT(fake_i2c_get_reg16(chip, 0x05), 0x0000);

    /* Wrong die ID: rejected before any configuration write. */
    fake_i2c_set_reg16(chip, UDB_INA226_REG_MANUFACTURER_ID, 0x5449u);
    fake_i2c_set_reg16(chip, UDB_INA226_REG_DEVICE_ID, 0x2210u);
    fake_i2c_reset_log(&fake);
    T_REQUIRE_EQ_INT(udb_ina226_init(&dev, bus, 0x40, &config), UDB_INA226_ERR_ID);
    T_REQUIRE(!dev.initialized);
    T_REQUIRE_EQ_INT(fake.log_count, 4);
    T_REQUIRE_TXN(&fake, 2, 0x40, false, "FF");
    T_REQUIRE_TXN(&fake, 3, 0x40, true, "22 10");
    T_REQUIRE_EQ_INT(fake_i2c_get_reg16(chip, 0x00), 0x4127);
    T_REQUIRE_EQ_INT(fake_i2c_get_reg16(chip, 0x05), 0x0000);

    /* Die revision 1 (0x2261) is accepted and configuration proceeds. */
    fake_i2c_set_reg16(chip, UDB_INA226_REG_DEVICE_ID, 0x2261u);
    fake_i2c_reset_log(&fake);
    T_REQUIRE_EQ_INT(udb_ina226_init(&dev, bus, 0x40, &config), UDB_INA226_OK);
    T_REQUIRE(dev.initialized);
    T_REQUIRE_EQ_INT(fake.log_count, 6);
    T_REQUIRE_TXN(&fake, 3, 0x40, true, "22 61");
    T_REQUIRE_TXN(&fake, 4, 0x40, false, "00 45 27");
    T_REQUIRE_TXN(&fake, 5, 0x40, false, "05 15 BD");
    T_REQUIRE_EQ_INT(fake_i2c_get_reg16(chip, 0x05), 5565);

    /* Public ID reads after init return the raw registers. */
    uint16_t id = 0;
    T_REQUIRE_EQ_INT(udb_ina226_read_manufacturer_id(&dev, &id), UDB_INA226_OK);
    T_REQUIRE_EQ_INT(id, 0x5449);
    T_REQUIRE_EQ_INT(udb_ina226_read_device_id(&dev, &id), UDB_INA226_OK);
    T_REQUIRE_EQ_INT(id, 0x2261);
}

static void test_ina226_init_absent_and_forced_errors(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x40, FAKE_I2C_DEV_RAW);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    udb_ina226_config_t config;
    T_REQUIRE_EQ_INT(udb_ina226_default_config(&config, 10000u, 3000u), UDB_INA226_OK);
    udb_ina226_t dev;

    /* Valid INA226 address, but no device on the bus. */
    T_REQUIRE_EQ_INT(udb_ina226_init(&dev, bus, 0x41, &config), UDB_INA226_ERR_NACK);
    T_REQUIRE(!dev.initialized);
    T_REQUIRE_EQ_INT(fake_i2c_get_reg16(chip, 0x00), 0x4127);

    chip->nack_write = true;
    T_REQUIRE_EQ_INT(udb_ina226_init(&dev, bus, 0x40, &config), UDB_INA226_ERR_NACK);
    T_REQUIRE(!dev.initialized);
    chip->nack_write = false;

    chip->forced_error = UDB_I2C_ERR_TIMEOUT;
    T_REQUIRE_EQ_INT(udb_ina226_init(&dev, bus, 0x40, &config), UDB_INA226_ERR_I2C);
    T_REQUIRE(!dev.initialized);
    chip->forced_error = UDB_I2C_ERR_BUS;
    T_REQUIRE_EQ_INT(udb_ina226_init(&dev, bus, 0x40, &config), UDB_INA226_ERR_I2C);
    chip->forced_error = UDB_I2C_ERR_NACK;
    T_REQUIRE_EQ_INT(udb_ina226_init(&dev, bus, 0x40, &config), UDB_INA226_ERR_NACK);
    chip->forced_error = 99;
    T_REQUIRE_EQ_INT(udb_ina226_init(&dev, bus, 0x40, &config), UDB_INA226_ERR_I2C);
    chip->forced_error = 0;

    T_REQUIRE_EQ_INT(udb_ina226_init(&dev, bus, 0x40, &config), UDB_INA226_OK);
    T_REQUIRE(dev.initialized);
}

static void test_ina226_init_write_nack_paths(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x40, FAKE_I2C_DEV_RAW);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    udb_ina226_config_t config;
    T_REQUIRE_EQ_INT(udb_ina226_default_config(&config, 10000u, 3000u), UDB_INA226_OK);
    udb_ina226_t dev;

    /* Write attempts: #1 pointer FE, #2 pointer FF, #3 CONFIG, #4 CALIBRATION.
     * NACK the CONFIG write: nothing may be committed. */
    chip->fail_write_number = 3;
    T_REQUIRE_EQ_INT(udb_ina226_init(&dev, bus, 0x40, &config), UDB_INA226_ERR_NACK);
    T_REQUIRE(!dev.initialized);
    T_REQUIRE_EQ_INT(chip->write_attempts, 3);
    T_REQUIRE_EQ_INT(fake.log_count, 4); /* two ID reads (pointer + data each) */
    T_REQUIRE_TXN(&fake, 0, 0x40, false, "FE");
    T_REQUIRE_TXN(&fake, 1, 0x40, true, "54 49");
    T_REQUIRE_TXN(&fake, 2, 0x40, false, "FF");
    T_REQUIRE_TXN(&fake, 3, 0x40, true, "22 60");
    T_REQUIRE_EQ_INT(fake_i2c_get_reg16(chip, 0x00), 0x4127);
    T_REQUIRE_EQ_INT(fake_i2c_get_reg16(chip, 0x05), 0x0000);

    /* NACK the CALIBRATION write: CONFIG was written, but init still fails
     * and the device is reported uninitialized. */
    chip = fake_i2c_attach(&fake, 0x40, FAKE_I2C_DEV_RAW);
    fake_i2c_reset_log(&fake);
    chip->fail_write_number = 4;
    T_REQUIRE_EQ_INT(udb_ina226_init(&dev, bus, 0x40, &config), UDB_INA226_ERR_NACK);
    T_REQUIRE(!dev.initialized);
    T_REQUIRE_EQ_INT(chip->write_attempts, 4);
    T_REQUIRE_EQ_INT(fake.log_count, 5); /* IDs + successful CONFIG write */
    T_REQUIRE_TXN(&fake, 0, 0x40, false, "FE");
    T_REQUIRE_TXN(&fake, 1, 0x40, true, "54 49");
    T_REQUIRE_TXN(&fake, 2, 0x40, false, "FF");
    T_REQUIRE_TXN(&fake, 3, 0x40, true, "22 60");
    T_REQUIRE_TXN(&fake, 4, 0x40, false, "00 45 27");
    T_REQUIRE_EQ_INT(fake_i2c_get_reg16(chip, 0x00), 0x4527);
    T_REQUIRE_EQ_INT(fake_i2c_get_reg16(chip, 0x05), 0x0000);

    /* Re-attaching and retrying succeeds. */
    chip = fake_i2c_attach(&fake, 0x40, FAKE_I2C_DEV_RAW);
    (void)chip;
    T_REQUIRE_EQ_INT(udb_ina226_init(&dev, bus, 0x40, &config), UDB_INA226_OK);
    T_REQUIRE(dev.initialized);
}

static void test_ina226_init_read_nack_paths(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x40, FAKE_I2C_DEV_RAW);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    udb_ina226_config_t config;
    T_REQUIRE_EQ_INT(udb_ina226_default_config(&config, 10000u, 3000u), UDB_INA226_OK);
    udb_ina226_t dev;

    /* Fail the first read (manufacturer ID). */
    chip->fail_read_number = 1;
    T_REQUIRE_EQ_INT(udb_ina226_init(&dev, bus, 0x40, &config), UDB_INA226_ERR_NACK);
    T_REQUIRE(!dev.initialized);
    T_REQUIRE_EQ_INT(chip->write_attempts, 1);
    T_REQUIRE_EQ_INT(chip->read_attempts, 1);
    T_REQUIRE_EQ_INT(fake.log_count, 1);
    T_REQUIRE_TXN(&fake, 0, 0x40, false, "FE");
    T_REQUIRE_EQ_INT(fake_i2c_get_reg16(chip, 0x00), 0x4127);

    /* Fail the second read (die ID): manufacturer read succeeded first. */
    chip = fake_i2c_attach(&fake, 0x40, FAKE_I2C_DEV_RAW);
    fake_i2c_reset_log(&fake);
    chip->fail_read_number = 2;
    T_REQUIRE_EQ_INT(udb_ina226_init(&dev, bus, 0x40, &config), UDB_INA226_ERR_NACK);
    T_REQUIRE(!dev.initialized);
    T_REQUIRE_EQ_INT(chip->write_attempts, 2);
    T_REQUIRE_EQ_INT(chip->read_attempts, 2);
    T_REQUIRE_EQ_INT(fake.log_count, 3);
    T_REQUIRE_TXN(&fake, 0, 0x40, false, "FE");
    T_REQUIRE_TXN(&fake, 1, 0x40, true, "54 49");
    T_REQUIRE_TXN(&fake, 2, 0x40, false, "FF");
    T_REQUIRE_EQ_INT(fake_i2c_get_reg16(chip, 0x00), 0x4127);
    T_REQUIRE_EQ_INT(fake_i2c_get_reg16(chip, 0x05), 0x0000);
}

static void test_ina226_config_encoding(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x40, FAKE_I2C_DEV_RAW);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    udb_ina226_config_t config;
    T_REQUIRE_EQ_INT(udb_ina226_default_config(&config, 10000u, 3000u), UDB_INA226_OK);
    config.averaging = UDB_INA226_AVG_64;              /* 011 << 9 = 0x0600 */
    config.bus_conversion_time = UDB_INA226_CONV_204US; /* 001 << 6 = 0x0040 */
    config.shunt_conversion_time = UDB_INA226_CONV_8244US; /* 111 << 3 = 0x0038 */
    config.mode = UDB_INA226_MODE_SHUNT_BUS_TRIGGERED; /* 011 */
    /* reserved 0x4000 | 0x0600 | 0x0040 | 0x0038 | 0x0003 = 0x467B */
    udb_ina226_t dev;
    T_REQUIRE_EQ_INT(udb_ina226_init(&dev, bus, 0x40, &config), UDB_INA226_OK);
    T_REQUIRE_EQ_INT(dev.config, 0x467B);
    T_REQUIRE_EQ_INT(fake_i2c_get_reg16(chip, 0x00), 0x467B);
    T_REQUIRE_EQ_INT(fake.log_count, 6);
    T_REQUIRE_TXN(&fake, 4, 0x40, false, "00 46 7B");
    T_REQUIRE_TXN(&fake, 5, 0x40, false, "05 15 BD");
}

static void test_ina226_read_bus_voltage_rounding(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x40, FAKE_I2C_DEV_RAW);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    udb_ina226_config_t config;
    T_REQUIRE_EQ_INT(udb_ina226_default_config(&config, 10000u, 3000u), UDB_INA226_OK);
    udb_ina226_t dev;
    T_REQUIRE_EQ_INT(udb_ina226_init(&dev, bus, 0x40, &config), UDB_INA226_OK);
    fake_i2c_reset_log(&fake);

    uint32_t mv = 0;
    fake_i2c_set_reg16(chip, UDB_INA226_REG_BUS_VOLTAGE, 2640u); /* 3300 mV */
    T_REQUIRE_EQ_INT(udb_ina226_read_bus_voltage_mv(&dev, &mv), UDB_INA226_OK);
    T_REQUIRE_EQ_INT(mv, 3300);
    T_REQUIRE_EQ_INT(fake.log_count, 2);
    T_REQUIRE_TXN(&fake, 0, 0x40, false, "02");
    T_REQUIRE_TXN(&fake, 1, 0x40, true, "0A 50");

    fake_i2c_set_reg16(chip, UDB_INA226_REG_BUS_VOLTAGE, 0u);
    T_REQUIRE_EQ_INT(udb_ina226_read_bus_voltage_mv(&dev, &mv), UDB_INA226_OK);
    T_REQUIRE_EQ_INT(mv, 0);

    fake_i2c_set_reg16(chip, UDB_INA226_REG_BUS_VOLTAGE, 1u); /* 1.25 -> 1 */
    T_REQUIRE_EQ_INT(udb_ina226_read_bus_voltage_mv(&dev, &mv), UDB_INA226_OK);
    T_REQUIRE_EQ_INT(mv, 1);

    fake_i2c_set_reg16(chip, UDB_INA226_REG_BUS_VOLTAGE, 2u); /* 2.5 -> 3 */
    T_REQUIRE_EQ_INT(udb_ina226_read_bus_voltage_mv(&dev, &mv), UDB_INA226_OK);
    T_REQUIRE_EQ_INT(mv, 3);

    fake_i2c_set_reg16(chip, UDB_INA226_REG_BUS_VOLTAGE, 3u); /* 3.75 -> 4 */
    T_REQUIRE_EQ_INT(udb_ina226_read_bus_voltage_mv(&dev, &mv), UDB_INA226_OK);
    T_REQUIRE_EQ_INT(mv, 4);

    fake_i2c_set_reg16(chip, UDB_INA226_REG_BUS_VOLTAGE, 0xFFFFu); /* 81918.75 -> 81919 */
    T_REQUIRE_EQ_INT(udb_ina226_read_bus_voltage_mv(&dev, &mv), UDB_INA226_OK);
    T_REQUIRE_EQ_INT(mv, 81919);
}

static void test_ina226_read_shunt_voltage_signed_rounding(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x40, FAKE_I2C_DEV_RAW);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    udb_ina226_config_t config;
    T_REQUIRE_EQ_INT(udb_ina226_default_config(&config, 10000u, 3000u), UDB_INA226_OK);
    udb_ina226_t dev;
    T_REQUIRE_EQ_INT(udb_ina226_init(&dev, bus, 0x40, &config), UDB_INA226_OK);
    fake_i2c_reset_log(&fake);

    static const struct {
        uint16_t raw;
        int32_t expected_uv;
    } cases[] = {
        {0x0190u, 1000},   /* +400 * 2.5 uV */
        {0xFE70u, -1000},  /* -400 * 2.5 uV */
        {0x0000u, 0},
        {0x0001u, 3},      /* +2.5 uV -> +3 */
        {0xFFFFu, -3},     /* -2.5 uV -> -3 */
        {0x0003u, 8},      /* +7.5 uV -> +8 */
        {0xFFFDu, -8},     /* -7.5 uV -> -8 */
        {0x7FFFu, 81918},  /* +32767 * 2.5 uV = 81917.5 -> 81918 */
        {0x8000u, -81920}, /* -32768 * 2.5 uV */
    };
    for (size_t i = 0; i < sizeof(cases) / sizeof(cases[0]); i++) {
        int32_t uv = 0;
        fake_i2c_set_reg16(chip, UDB_INA226_REG_SHUNT_VOLTAGE, cases[i].raw);
        T_REQUIRE_EQ_INT(udb_ina226_read_shunt_voltage_uv(&dev, &uv), UDB_INA226_OK);
        T_REQUIRE_EQ_INT(uv, cases[i].expected_uv);
        if (i == 0) {
            T_REQUIRE_TXN(&fake, 0, 0x40, false, "01");
            T_REQUIRE_TXN(&fake, 1, 0x40, true, "01 90");
        }
    }
}

static void test_ina226_read_current_signed_rounding(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x40, FAKE_I2C_DEV_RAW);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    udb_ina226_config_t config;
    T_REQUIRE_EQ_INT(udb_ina226_default_config(&config, 10000u, 3000u), UDB_INA226_OK);
    udb_ina226_t dev;
    T_REQUIRE_EQ_INT(udb_ina226_init(&dev, bus, 0x40, &config), UDB_INA226_OK);
    T_REQUIRE_EQ_INT(dev.current_lsb_ua, 92);
    fake_i2c_reset_log(&fake);

    static const struct {
        uint16_t raw;
        int32_t expected_ma;
    } cases[] = {
        {0x0000u, 0},
        {0x04B0u, 110},     /* 1200 * 92 uA = 110.4 mA -> 110 */
        {0xFB50u, -110},    /* -1200 * 92 uA -> -110 */
        {0x007Du, 12},      /* 125 * 92 uA = 11.5 mA -> 12 (half away) */
        {0xFF83u, -12},     /* -11.5 mA -> -12 */
        {0x7FFFu, 3015},    /* 32767 * 92 uA = 3014.564 mA -> 3015 */
        {0x8000u, -3015},   /* -32768 * 92 uA = -3014.656 mA -> -3015 */
    };
    for (size_t i = 0; i < sizeof(cases) / sizeof(cases[0]); i++) {
        int32_t ma = 0;
        fake_i2c_set_reg16(chip, UDB_INA226_REG_CURRENT, cases[i].raw);
        T_REQUIRE_EQ_INT(udb_ina226_read_current_ma(&dev, &ma), UDB_INA226_OK);
        T_REQUIRE_EQ_INT(ma, cases[i].expected_ma);
        if (i == 1) {
            /* Log[0..1] belong to the raw==0 read above; this read is 2..3. */
            T_REQUIRE_TXN(&fake, 2, 0x40, false, "04");
            T_REQUIRE_TXN(&fake, 3, 0x40, true, "04 B0");
        }
    }
}

static void test_ina226_read_power_unsigned_scaling(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x40, FAKE_I2C_DEV_RAW);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    udb_ina226_config_t config;
    T_REQUIRE_EQ_INT(udb_ina226_default_config(&config, 10000u, 3000u), UDB_INA226_OK);
    udb_ina226_t dev;
    T_REQUIRE_EQ_INT(udb_ina226_init(&dev, bus, 0x40, &config), UDB_INA226_OK);
    T_REQUIRE_EQ_INT(dev.current_lsb_ua, 92); /* power LSB = 25 * 92 uW = 2.3 mW */
    fake_i2c_reset_log(&fake);

    uint32_t mw = 0;
    fake_i2c_set_reg16(chip, UDB_INA226_REG_POWER, 5000u);
    T_REQUIRE_EQ_INT(udb_ina226_read_power_mw(&dev, &mw), UDB_INA226_OK);
    T_REQUIRE_EQ_INT(mw, 11500); /* 5000 * 2.3 mW */
    T_REQUIRE_EQ_INT(fake.log_count, 2);
    T_REQUIRE_TXN(&fake, 0, 0x40, false, "03");
    T_REQUIRE_TXN(&fake, 1, 0x40, true, "13 88");

    fake_i2c_set_reg16(chip, UDB_INA226_REG_POWER, 0u);
    T_REQUIRE_EQ_INT(udb_ina226_read_power_mw(&dev, &mw), UDB_INA226_OK);
    T_REQUIRE_EQ_INT(mw, 0);

    fake_i2c_set_reg16(chip, UDB_INA226_REG_POWER, 1u);
    T_REQUIRE_EQ_INT(udb_ina226_read_power_mw(&dev, &mw), UDB_INA226_OK);
    T_REQUIRE_EQ_INT(mw, 2); /* 2.3 mW -> 2 */

    fake_i2c_set_reg16(chip, UDB_INA226_REG_POWER, 2u);
    T_REQUIRE_EQ_INT(udb_ina226_read_power_mw(&dev, &mw), UDB_INA226_OK);
    T_REQUIRE_EQ_INT(mw, 5); /* 4.6 mW -> 5 */

    /* 0xFFFF is an unsigned register value, not -1. */
    fake_i2c_set_reg16(chip, UDB_INA226_REG_POWER, 0xFFFFu);
    T_REQUIRE_EQ_INT(udb_ina226_read_power_mw(&dev, &mw), UDB_INA226_OK);
    T_REQUIRE_EQ_INT(mw, 150731);

    /* Negative current must not make power negative/incorrect: power is an
     * unsigned register (0xFFFF here) and current is signed separately. */
    fake_i2c_set_reg16(chip, UDB_INA226_REG_CURRENT, 0x8000u);
    fake_i2c_set_reg16(chip, UDB_INA226_REG_POWER, 0xFFFFu);
    int32_t ma = 0;
    T_REQUIRE_EQ_INT(udb_ina226_read_current_ma(&dev, &ma), UDB_INA226_OK);
    T_REQUIRE_EQ_INT(ma, -3015);
    T_REQUIRE_EQ_INT(udb_ina226_read_power_mw(&dev, &mw), UDB_INA226_OK);
    T_REQUIRE_EQ_INT(mw, 150731);
}

static void test_ina226_read_scaling_follows_calibration(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x4F, FAKE_I2C_DEV_RAW);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    udb_ina226_config_t config;
    T_REQUIRE_EQ_INT(udb_ina226_default_config(&config, 10000u, 5000u), UDB_INA226_OK);
    udb_ina226_t dev;
    T_REQUIRE_EQ_INT(udb_ina226_init(&dev, bus, 0x4F, &config), UDB_INA226_OK);
    T_REQUIRE_EQ_INT(dev.current_lsb_ua, 153); /* 5 A configuration */
    fake_i2c_reset_log(&fake);

    fake_i2c_set_reg16(chip, UDB_INA226_REG_CURRENT, 1000u);
    fake_i2c_set_reg16(chip, UDB_INA226_REG_POWER, 1000u);
    fake_i2c_set_reg16(chip, UDB_INA226_REG_BUS_VOLTAGE, 2640u);
    fake_i2c_set_reg16(chip, UDB_INA226_REG_SHUNT_VOLTAGE, 0x0190u);

    int32_t ma = 0;
    T_REQUIRE_EQ_INT(udb_ina226_read_current_ma(&dev, &ma), UDB_INA226_OK);
    T_REQUIRE_EQ_INT(ma, 153); /* 1000 * 153 uA */
    T_REQUIRE_TXN(&fake, 0, 0x4F, false, "04");
    T_REQUIRE_TXN(&fake, 1, 0x4F, true, "03 E8");

    uint32_t mw = 0;
    T_REQUIRE_EQ_INT(udb_ina226_read_power_mw(&dev, &mw), UDB_INA226_OK);
    T_REQUIRE_EQ_INT(mw, 3825); /* 1000 * 25 * 153 uW */
    T_REQUIRE_TXN(&fake, 2, 0x4F, false, "03");
    T_REQUIRE_TXN(&fake, 3, 0x4F, true, "03 E8");

    uint32_t mv = 0;
    T_REQUIRE_EQ_INT(udb_ina226_read_bus_voltage_mv(&dev, &mv), UDB_INA226_OK);
    T_REQUIRE_EQ_INT(mv, 3300);
    T_REQUIRE_TXN(&fake, 4, 0x4F, false, "02");

    int32_t uv = 0;
    T_REQUIRE_EQ_INT(udb_ina226_read_shunt_voltage_uv(&dev, &uv), UDB_INA226_OK);
    T_REQUIRE_EQ_INT(uv, 1000);
    T_REQUIRE_TXN(&fake, 6, 0x4F, false, "01");
}

static void test_ina226_read_error_paths(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x40, FAKE_I2C_DEV_RAW);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    udb_ina226_config_t config;
    T_REQUIRE_EQ_INT(udb_ina226_default_config(&config, 10000u, 3000u), UDB_INA226_OK);
    udb_ina226_t dev;
    memset(&dev, 0, sizeof(dev));
    uint32_t mv = 0, mw = 0;
    int32_t ma = 0, uv = 0;
    uint16_t id = 0;

    /* Not initialized: rejected before touching the bus. */
    T_REQUIRE_EQ_INT(udb_ina226_read_bus_voltage_mv(&dev, &mv), UDB_INA226_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_ina226_read_shunt_voltage_uv(&dev, &uv), UDB_INA226_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_ina226_read_current_ma(&dev, &ma), UDB_INA226_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_ina226_read_power_mw(&dev, &mw), UDB_INA226_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_ina226_read_manufacturer_id(&dev, &id), UDB_INA226_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_ina226_read_device_id(&dev, &id), UDB_INA226_ERR_ARG);
    T_REQUIRE_EQ_INT(fake.write_calls, 0);
    T_REQUIRE_EQ_INT(fake.read_calls, 0);

    T_REQUIRE_EQ_INT(udb_ina226_init(&dev, bus, 0x40, &config), UDB_INA226_OK);

    /* NULL outputs are rejected before touching the bus. */
    T_REQUIRE_EQ_INT(udb_ina226_read_bus_voltage_mv(&dev, NULL), UDB_INA226_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_ina226_read_shunt_voltage_uv(&dev, NULL), UDB_INA226_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_ina226_read_current_ma(&dev, NULL), UDB_INA226_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_ina226_read_power_mw(&dev, NULL), UDB_INA226_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_ina226_read_manufacturer_id(&dev, NULL), UDB_INA226_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_ina226_read_device_id(&dev, NULL), UDB_INA226_ERR_ARG);

    uint32_t writes_before = chip->write_attempts;
    uint32_t reads_before = chip->read_attempts;
    T_REQUIRE_EQ_INT(chip->write_attempts, writes_before);
    T_REQUIRE_EQ_INT(chip->read_attempts, reads_before);

    chip->nack_read = true;
    T_REQUIRE_EQ_INT(udb_ina226_read_bus_voltage_mv(&dev, &mv), UDB_INA226_ERR_NACK);
    T_REQUIRE_EQ_INT(udb_ina226_read_shunt_voltage_uv(&dev, &uv), UDB_INA226_ERR_NACK);
    T_REQUIRE_EQ_INT(udb_ina226_read_current_ma(&dev, &ma), UDB_INA226_ERR_NACK);
    T_REQUIRE_EQ_INT(udb_ina226_read_power_mw(&dev, &mw), UDB_INA226_ERR_NACK);
    T_REQUIRE_EQ_INT(udb_ina226_read_manufacturer_id(&dev, &id), UDB_INA226_ERR_NACK);
    T_REQUIRE_EQ_INT(udb_ina226_read_device_id(&dev, &id), UDB_INA226_ERR_NACK);
    chip->nack_read = false;

    chip->forced_error = UDB_I2C_ERR_TIMEOUT;
    T_REQUIRE_EQ_INT(udb_ina226_read_bus_voltage_mv(&dev, &mv), UDB_INA226_ERR_I2C);
    T_REQUIRE_EQ_INT(udb_ina226_read_current_ma(&dev, &ma), UDB_INA226_ERR_I2C);
    chip->forced_error = UDB_I2C_ERR_BUS;
    T_REQUIRE_EQ_INT(udb_ina226_read_power_mw(&dev, &mw), UDB_INA226_ERR_I2C);
    chip->forced_error = UDB_I2C_ERR_NACK;
    T_REQUIRE_EQ_INT(udb_ina226_read_manufacturer_id(&dev, &id), UDB_INA226_ERR_NACK);
    chip->forced_error = 0;

    /* NACK the pointer write of a measurement read. */
    chip->fail_write_number = chip->write_attempts + 1u;
    T_REQUIRE_EQ_INT(udb_ina226_read_shunt_voltage_uv(&dev, &uv), UDB_INA226_ERR_NACK);
    chip->fail_write_number = 0;

    /* Pointer write succeeds, data read is NACKed. */
    chip->fail_read_number = chip->read_attempts + 1u;
    T_REQUIRE_EQ_INT(udb_ina226_read_current_ma(&dev, &ma), UDB_INA226_ERR_NACK);
    chip->fail_read_number = 0;

    /* Error injection removed: normal reads work again. */
    fake_i2c_set_reg16(chip, UDB_INA226_REG_BUS_VOLTAGE, 2640u);
    T_REQUIRE_EQ_INT(udb_ina226_read_bus_voltage_mv(&dev, &mv), UDB_INA226_OK);
    T_REQUIRE_EQ_INT(mv, 3300);
    T_REQUIRE_EQ_INT(udb_ina226_read_manufacturer_id(&dev, &id), UDB_INA226_OK);
    T_REQUIRE_EQ_INT(id, 0x5449);
}

/* -------------------------------------------------------------------------- */
/* MCP23017 tests                                                             */
/* -------------------------------------------------------------------------- */

static void test_mcp23017_init_sequence(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x20, FAKE_I2C_DEV_MCP23017);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    udb_mcp23017_t dev;

    T_REQUIRE_EQ_INT(udb_mcp23017_init(&dev, bus, 0x20), UDB_MCP23017_OK);
    T_REQUIRE(dev.initialized);
    T_REQUIRE_EQ_INT(dev.addr7, 0x20);
    T_REQUIRE_EQ_INT(fake.log_count, 4);
    T_REQUIRE_TXN(&fake, 0, 0x20, false, "0A 00");    /* IOCON: BANK=0, SEQOP=0 */
    T_REQUIRE_TXN(&fake, 1, 0x20, false, "00 FF FF"); /* IODIRA/B inputs */
    T_REQUIRE_TXN(&fake, 2, 0x20, false, "0C 00 00"); /* GPPUA/B off */
    T_REQUIRE_TXN(&fake, 3, 0x20, false, "14 00 00"); /* OLATA/B low */
    T_REQUIRE_EQ_INT(fake.write_calls, 4);
    T_REQUIRE_EQ_INT(fake.read_calls, 0);
    T_REQUIRE_EQ_INT(chip->write_attempts, 4);

    T_REQUIRE_EQ_INT(chip->regs8[UDB_MCP23017_REG_IOCON_A], 0x00);
    T_REQUIRE_EQ_INT(chip->regs8[UDB_MCP23017_REG_IODIR_A], 0xFF);
    T_REQUIRE_EQ_INT(chip->regs8[UDB_MCP23017_REG_IODIR_B], 0xFF);
    T_REQUIRE_EQ_INT(chip->regs8[UDB_MCP23017_REG_GPPU_A], 0x00);
    T_REQUIRE_EQ_INT(chip->regs8[UDB_MCP23017_REG_GPPU_B], 0x00);
    T_REQUIRE_EQ_INT(chip->regs8[UDB_MCP23017_REG_OLAT_A], 0x00);
    T_REQUIRE_EQ_INT(chip->regs8[UDB_MCP23017_REG_OLAT_B], 0x00);

    /* Default inputs float with pull-ups off: both ports read 0. */
    uint8_t value = 0xFF;
    T_REQUIRE_EQ_INT(udb_mcp23017_read_gpio(&dev, UDB_MCP23017_PORT_A, &value),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(value, 0x00);
    T_REQUIRE_EQ_INT(udb_mcp23017_read_gpio(&dev, UDB_MCP23017_PORT_B, &value),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(value, 0x00);
    T_REQUIRE_EQ_INT(fake.log_count, 8);
    T_REQUIRE_TXN(&fake, 4, 0x20, false, "12");
    T_REQUIRE_TXN(&fake, 5, 0x20, true, "00");
    T_REQUIRE_TXN(&fake, 6, 0x20, false, "13");
    T_REQUIRE_TXN(&fake, 7, 0x20, true, "00");
}

static void test_mcp23017_alt_address(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x27, FAKE_I2C_DEV_MCP23017);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    udb_mcp23017_t dev;

    /* 0x27 is the top of the MCP23017 address range. */
    T_REQUIRE_EQ_INT(udb_mcp23017_init(&dev, bus, 0x27), UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(fake.log_count, 4);
    T_REQUIRE_TXN(&fake, 0, 0x27, false, "0A 00");
    T_REQUIRE_TXN(&fake, 3, 0x27, false, "14 00 00");

    T_REQUIRE_EQ_INT(udb_mcp23017_set_direction(&dev, UDB_MCP23017_PORT_B, 0x00),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(udb_mcp23017_write_latch(&dev, UDB_MCP23017_PORT_B, 0x81),
                     UDB_MCP23017_OK);
    T_REQUIRE_TXN(&fake, 4, 0x27, false, "01 00");
    T_REQUIRE_TXN(&fake, 5, 0x27, false, "15 81");
    uint8_t value = 0;
    T_REQUIRE_EQ_INT(udb_mcp23017_read_gpio(&dev, UDB_MCP23017_PORT_B, &value),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(value, 0x81);
    T_REQUIRE_EQ_INT(chip->regs8[UDB_MCP23017_REG_GPPU_A], 0x00);
}

static void test_mcp23017_init_bad_args(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x20, FAKE_I2C_DEV_MCP23017);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    udb_mcp23017_t dev;

    T_REQUIRE_EQ_INT(udb_mcp23017_init(NULL, bus, 0x20), UDB_MCP23017_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_mcp23017_init(&dev, NULL, 0x20), UDB_MCP23017_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_mcp23017_init(&dev, bus, 0x1F), UDB_MCP23017_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_mcp23017_init(&dev, bus, 0x28), UDB_MCP23017_ERR_ARG);

    udb_i2c_bus_t partial = *bus;
    partial.write = NULL;
    T_REQUIRE_EQ_INT(udb_mcp23017_init(&dev, &partial, 0x20), UDB_MCP23017_ERR_ARG);
    partial = *bus;
    partial.read = NULL;
    T_REQUIRE_EQ_INT(udb_mcp23017_init(&dev, &partial, 0x20), UDB_MCP23017_ERR_ARG);

    T_REQUIRE(!dev.initialized);
    T_REQUIRE_EQ_INT(fake.write_calls, 0);
    T_REQUIRE_EQ_INT(fake.read_calls, 0);
    T_REQUIRE_EQ_INT(fake.log_count, 0);
}

static void test_mcp23017_init_error_paths(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x20, FAKE_I2C_DEV_MCP23017);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    udb_mcp23017_t dev;

    /* Valid address but no device present. */
    T_REQUIRE_EQ_INT(udb_mcp23017_init(&dev, bus, 0x21), UDB_MCP23017_ERR_NACK);
    T_REQUIRE(!dev.initialized);

    chip = fake_i2c_attach(&fake, 0x20, FAKE_I2C_DEV_MCP23017);
    chip->nack_write = true;
    T_REQUIRE_EQ_INT(udb_mcp23017_init(&dev, bus, 0x20), UDB_MCP23017_ERR_NACK);
    T_REQUIRE(!dev.initialized);

    chip = fake_i2c_attach(&fake, 0x20, FAKE_I2C_DEV_MCP23017);
    chip->forced_error = UDB_I2C_ERR_TIMEOUT;
    T_REQUIRE_EQ_INT(udb_mcp23017_init(&dev, bus, 0x20), UDB_MCP23017_ERR_I2C);
    chip->forced_error = UDB_I2C_ERR_BUS;
    T_REQUIRE_EQ_INT(udb_mcp23017_init(&dev, bus, 0x20), UDB_MCP23017_ERR_I2C);
    chip->forced_error = 55;
    T_REQUIRE_EQ_INT(udb_mcp23017_init(&dev, bus, 0x20), UDB_MCP23017_ERR_I2C);
    T_REQUIRE(!dev.initialized);

    /* Fail the second write (IODIR pair): only IOCON was written. */
    chip = fake_i2c_attach(&fake, 0x20, FAKE_I2C_DEV_MCP23017);
    fake_i2c_reset_log(&fake);
    chip->fail_write_number = 2;
    T_REQUIRE_EQ_INT(udb_mcp23017_init(&dev, bus, 0x20), UDB_MCP23017_ERR_NACK);
    T_REQUIRE(!dev.initialized);
    T_REQUIRE_EQ_INT(chip->write_attempts, 2);
    T_REQUIRE_EQ_INT(fake.log_count, 1);
    T_REQUIRE_TXN(&fake, 0, 0x20, false, "0A 00");
    T_REQUIRE_EQ_INT(chip->regs8[UDB_MCP23017_REG_IOCON_A], 0x00);
    T_REQUIRE_EQ_INT(chip->regs8[UDB_MCP23017_REG_OLAT_A], 0x00);

    /* Fail the fourth write (OLAT pair): IOCON/IODIR/GPPU written, init fails. */
    chip = fake_i2c_attach(&fake, 0x20, FAKE_I2C_DEV_MCP23017);
    fake_i2c_reset_log(&fake);
    chip->fail_write_number = 4;
    T_REQUIRE_EQ_INT(udb_mcp23017_init(&dev, bus, 0x20), UDB_MCP23017_ERR_NACK);
    T_REQUIRE(!dev.initialized);
    T_REQUIRE_EQ_INT(chip->write_attempts, 4);
    T_REQUIRE_EQ_INT(fake.log_count, 3);
    T_REQUIRE_TXN(&fake, 0, 0x20, false, "0A 00");
    T_REQUIRE_TXN(&fake, 1, 0x20, false, "00 FF FF");
    T_REQUIRE_TXN(&fake, 2, 0x20, false, "0C 00 00");
}

static void test_mcp23017_operations_before_init(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x20, FAKE_I2C_DEV_MCP23017);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    udb_mcp23017_t dev;
    memset(&dev, 0, sizeof(dev));
    uint8_t value = 0;

    (void)bus;
    T_REQUIRE_EQ_INT(udb_mcp23017_set_direction(&dev, UDB_MCP23017_PORT_A, 0x00),
                     UDB_MCP23017_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_mcp23017_set_pullups(&dev, UDB_MCP23017_PORT_B, 0x0F),
                     UDB_MCP23017_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_mcp23017_write_latch(&dev, UDB_MCP23017_PORT_A, 0x55),
                     UDB_MCP23017_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_mcp23017_read_latch(&dev, UDB_MCP23017_PORT_A, &value),
                     UDB_MCP23017_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_mcp23017_read_gpio(&dev, UDB_MCP23017_PORT_A, &value),
                     UDB_MCP23017_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_mcp23017_read_input(&dev, UDB_MCP23017_PORT_B, &value),
                     UDB_MCP23017_ERR_ARG);
    T_REQUIRE_EQ_INT(fake.write_calls, 0);
    T_REQUIRE_EQ_INT(fake.read_calls, 0);
    T_REQUIRE_EQ_INT(fake.log_count, 0);
}

static void test_mcp23017_port_a_latch_preservation(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x20, FAKE_I2C_DEV_MCP23017);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    udb_mcp23017_t dev;
    T_REQUIRE_EQ_INT(udb_mcp23017_init(&dev, bus, 0x20), UDB_MCP23017_OK);
    fake_i2c_reset_log(&fake);

    uint8_t value = 0;

    /* Configure A as outputs; this writes IODIR only. */
    T_REQUIRE_EQ_INT(udb_mcp23017_set_direction(&dev, UDB_MCP23017_PORT_A, 0x00),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(fake.log_count, 1);
    T_REQUIRE_TXN(&fake, 0, 0x20, false, "00 00");

    /* Write the latch and read it back / observe it on the pins. */
    T_REQUIRE_EQ_INT(udb_mcp23017_write_latch(&dev, UDB_MCP23017_PORT_A, 0xA5),
                     UDB_MCP23017_OK);
    T_REQUIRE_TXN(&fake, 1, 0x20, false, "14 A5");
    T_REQUIRE_EQ_INT(fake.log_count, 2);

    T_REQUIRE_EQ_INT(udb_mcp23017_read_latch(&dev, UDB_MCP23017_PORT_A, &value),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(value, 0xA5);
    T_REQUIRE_TXN(&fake, 2, 0x20, false, "14");
    T_REQUIRE_TXN(&fake, 3, 0x20, true, "A5");

    T_REQUIRE_EQ_INT(udb_mcp23017_read_gpio(&dev, UDB_MCP23017_PORT_A, &value),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(value, 0xA5);
    T_REQUIRE_TXN(&fake, 4, 0x20, false, "12");
    T_REQUIRE_TXN(&fake, 5, 0x20, true, "A5");

    T_REQUIRE_EQ_INT(udb_mcp23017_read_input(&dev, UDB_MCP23017_PORT_A, &value),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(value, 0xA5);
    T_REQUIRE_TXN(&fake, 6, 0x20, false, "12");
    T_REQUIRE_TXN(&fake, 7, 0x20, true, "A5");

    /* Switch to inputs: only IODIR changes, OLAT stays 0xA5. */
    fake_i2c_reset_log(&fake);
    T_REQUIRE_EQ_INT(udb_mcp23017_set_direction(&dev, UDB_MCP23017_PORT_A, 0xFF),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(fake.log_count, 1);
    T_REQUIRE_TXN(&fake, 0, 0x20, false, "00 FF");
    T_REQUIRE_EQ_INT(chip->regs8[UDB_MCP23017_REG_OLAT_A], 0xA5);
    T_REQUIRE_EQ_INT(udb_mcp23017_read_latch(&dev, UDB_MCP23017_PORT_A, &value),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(value, 0xA5);

    /* Input pins now read the external level. */
    fake_i2c_set_input(chip, 0, 0xFF, 0x3C);
    T_REQUIRE_EQ_INT(udb_mcp23017_read_gpio(&dev, UDB_MCP23017_PORT_A, &value),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(value, 0x3C);
    T_REQUIRE_EQ_INT(udb_mcp23017_read_input(&dev, UDB_MCP23017_PORT_A, &value),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(value, 0x3C);

    /* Back to outputs: the old latch 0xA5 is still there. */
    fake_i2c_reset_log(&fake);
    T_REQUIRE_EQ_INT(udb_mcp23017_set_direction(&dev, UDB_MCP23017_PORT_A, 0x00),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(fake.log_count, 1);
    T_REQUIRE_TXN(&fake, 0, 0x20, false, "00 00");
    T_REQUIRE_EQ_INT(udb_mcp23017_read_gpio(&dev, UDB_MCP23017_PORT_A, &value),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(value, 0xA5);
    T_REQUIRE_TXN(&fake, 1, 0x20, false, "12");
    T_REQUIRE_TXN(&fake, 2, 0x20, true, "A5");
    T_REQUIRE_EQ_INT(chip->regs8[UDB_MCP23017_REG_OLAT_A], 0xA5);
    T_REQUIRE_EQ_INT(chip->regs8[UDB_MCP23017_REG_IODIR_A], 0x00);
}

static void test_mcp23017_port_b_independence(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x20, FAKE_I2C_DEV_MCP23017);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    udb_mcp23017_t dev;
    T_REQUIRE_EQ_INT(udb_mcp23017_init(&dev, bus, 0x20), UDB_MCP23017_OK);
    fake_i2c_reset_log(&fake);

    uint8_t a = 0, b = 0;
    T_REQUIRE_EQ_INT(udb_mcp23017_set_direction(&dev, UDB_MCP23017_PORT_B, 0x00),
                     UDB_MCP23017_OK);
    T_REQUIRE_TXN(&fake, 0, 0x20, false, "01 00");
    T_REQUIRE_EQ_INT(udb_mcp23017_set_direction(&dev, UDB_MCP23017_PORT_A, 0x00),
                     UDB_MCP23017_OK);
    T_REQUIRE_TXN(&fake, 1, 0x20, false, "00 00");
    T_REQUIRE_EQ_INT(udb_mcp23017_write_latch(&dev, UDB_MCP23017_PORT_B, 0x5A),
                     UDB_MCP23017_OK);
    T_REQUIRE_TXN(&fake, 2, 0x20, false, "15 5A");
    T_REQUIRE_EQ_INT(udb_mcp23017_write_latch(&dev, UDB_MCP23017_PORT_A, 0x0F),
                     UDB_MCP23017_OK);
    T_REQUIRE_TXN(&fake, 3, 0x20, false, "14 0F");
    T_REQUIRE_EQ_INT(fake.log_count, 4);

    T_REQUIRE_EQ_INT(udb_mcp23017_read_gpio(&dev, UDB_MCP23017_PORT_A, &a),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(a, 0x0F);
    T_REQUIRE_TXN(&fake, 4, 0x20, false, "12");
    T_REQUIRE_TXN(&fake, 5, 0x20, true, "0F");

    T_REQUIRE_EQ_INT(udb_mcp23017_read_gpio(&dev, UDB_MCP23017_PORT_B, &b),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(b, 0x5A);
    T_REQUIRE_TXN(&fake, 6, 0x20, false, "13");
    T_REQUIRE_TXN(&fake, 7, 0x20, true, "5A");

    T_REQUIRE_EQ_INT(udb_mcp23017_read_latch(&dev, UDB_MCP23017_PORT_A, &a),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(a, 0x0F);
    T_REQUIRE_EQ_INT(udb_mcp23017_read_latch(&dev, UDB_MCP23017_PORT_B, &b),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(b, 0x5A);

    /* Port B mixed direction: high nibble inputs driven to 0x30, low nibble
     * outputs from latch 0x0A -> pin readback 0x3A. Port A must not change. */
    T_REQUIRE_EQ_INT(udb_mcp23017_set_direction(&dev, UDB_MCP23017_PORT_B, 0xF0),
                     UDB_MCP23017_OK);
    fake_i2c_set_input(chip, 1, 0xF0, 0x30);
    T_REQUIRE_EQ_INT(udb_mcp23017_read_gpio(&dev, UDB_MCP23017_PORT_B, &b),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(b, 0x3A);
    T_REQUIRE_EQ_INT(udb_mcp23017_read_gpio(&dev, UDB_MCP23017_PORT_A, &a),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(a, 0x0F);
}

static void test_mcp23017_pullups_and_latch(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x20, FAKE_I2C_DEV_MCP23017);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    udb_mcp23017_t dev;
    T_REQUIRE_EQ_INT(udb_mcp23017_init(&dev, bus, 0x20), UDB_MCP23017_OK);
    fake_i2c_reset_log(&fake);

    uint8_t value = 0;
    T_REQUIRE_EQ_INT(udb_mcp23017_set_pullups(&dev, UDB_MCP23017_PORT_A, 0x0F),
                     UDB_MCP23017_OK);
    T_REQUIRE_TXN(&fake, 0, 0x20, false, "0C 0F");

    /* Floating inputs with pull-ups enabled read 1. */
    T_REQUIRE_EQ_INT(udb_mcp23017_read_gpio(&dev, UDB_MCP23017_PORT_A, &value),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(value, 0x0F);

    /* External drive overrides the pull-up. */
    fake_i2c_set_input(chip, 0, 0x0F, 0x00);
    T_REQUIRE_EQ_INT(udb_mcp23017_read_gpio(&dev, UDB_MCP23017_PORT_A, &value),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(value, 0x00);
    fake_i2c_set_input(chip, 0, 0x0F, 0x05);
    T_REQUIRE_EQ_INT(udb_mcp23017_read_gpio(&dev, UDB_MCP23017_PORT_A, &value),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(value, 0x05);
    fake_i2c_set_input(chip, 0, 0xFF, 0xF5);
    T_REQUIRE_EQ_INT(udb_mcp23017_read_gpio(&dev, UDB_MCP23017_PORT_A, &value),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(value, 0xF5);

    /* Only the high nibble pulled up; low nibble floats low. */
    fake_i2c_set_input(chip, 0, 0x00, 0x00);
    T_REQUIRE_EQ_INT(udb_mcp23017_set_pullups(&dev, UDB_MCP23017_PORT_A, 0xF0),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(udb_mcp23017_read_gpio(&dev, UDB_MCP23017_PORT_A, &value),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(value, 0xF0);

    /* Port B is independent. */
    T_REQUIRE_EQ_INT(udb_mcp23017_set_pullups(&dev, UDB_MCP23017_PORT_B, 0x80),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(udb_mcp23017_read_gpio(&dev, UDB_MCP23017_PORT_B, &value),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(value, 0x80);
    T_REQUIRE_EQ_INT(udb_mcp23017_read_gpio(&dev, UDB_MCP23017_PORT_A, &value),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(value, 0xF0);

    /* Pull-up changes must not disturb the output latch. */
    T_REQUIRE_EQ_INT(udb_mcp23017_write_latch(&dev, UDB_MCP23017_PORT_A, 0xAA),
                     UDB_MCP23017_OK);
    fake_i2c_reset_log(&fake);
    T_REQUIRE_EQ_INT(udb_mcp23017_set_pullups(&dev, UDB_MCP23017_PORT_A, 0x00),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(fake.log_count, 1);
    T_REQUIRE_TXN(&fake, 0, 0x20, false, "0C 00");
    T_REQUIRE_EQ_INT(chip->regs8[UDB_MCP23017_REG_OLAT_A], 0xAA);
    T_REQUIRE_EQ_INT(udb_mcp23017_read_latch(&dev, UDB_MCP23017_PORT_A, &value),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(value, 0xAA);
}

static void test_mcp23017_mixed_direction_gpio_read(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x20, FAKE_I2C_DEV_MCP23017);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    udb_mcp23017_t dev;
    T_REQUIRE_EQ_INT(udb_mcp23017_init(&dev, bus, 0x20), UDB_MCP23017_OK);
    fake_i2c_reset_log(&fake);

    uint8_t value = 0;
    T_REQUIRE_EQ_INT(udb_mcp23017_set_direction(&dev, UDB_MCP23017_PORT_A, 0xF0),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(udb_mcp23017_write_latch(&dev, UDB_MCP23017_PORT_A, 0x0A),
                     UDB_MCP23017_OK);
    fake_i2c_set_input(chip, 0, 0xF0, 0xA0);
    T_REQUIRE_EQ_INT(udb_mcp23017_read_gpio(&dev, UDB_MCP23017_PORT_A, &value),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(value, 0xAA); /* inputs 0xA0 | outputs 0x0A */
    T_REQUIRE_TXN(&fake, 2, 0x20, false, "12");
    T_REQUIRE_TXN(&fake, 3, 0x20, true, "AA");

    T_REQUIRE_EQ_INT(udb_mcp23017_read_input(&dev, UDB_MCP23017_PORT_A, &value),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(value, 0xAA);
    T_REQUIRE_TXN(&fake, 4, 0x20, false, "12");
    T_REQUIRE_TXN(&fake, 5, 0x20, true, "AA");

    T_REQUIRE_EQ_INT(udb_mcp23017_set_direction(&dev, UDB_MCP23017_PORT_B, 0x00),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(udb_mcp23017_write_latch(&dev, UDB_MCP23017_PORT_B, 0x55),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(udb_mcp23017_read_gpio(&dev, UDB_MCP23017_PORT_B, &value),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(value, 0x55);
    T_REQUIRE_EQ_INT(udb_mcp23017_read_gpio(&dev, UDB_MCP23017_PORT_A, &value),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(value, 0xAA);
}

static void test_mcp23017_register_sequences(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x20, FAKE_I2C_DEV_MCP23017);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    udb_mcp23017_t dev;
    T_REQUIRE_EQ_INT(udb_mcp23017_init(&dev, bus, 0x20), UDB_MCP23017_OK);
    fake_i2c_reset_log(&fake);

    uint8_t value = 0;
    T_REQUIRE_EQ_INT(udb_mcp23017_set_direction(&dev, UDB_MCP23017_PORT_A, 0x00),
                     UDB_MCP23017_OK);
    T_REQUIRE_TXN(&fake, 0, 0x20, false, "00 00");
    T_REQUIRE_EQ_INT(udb_mcp23017_set_direction(&dev, UDB_MCP23017_PORT_B, 0xFF),
                     UDB_MCP23017_OK);
    T_REQUIRE_TXN(&fake, 1, 0x20, false, "01 FF");
    T_REQUIRE_EQ_INT(udb_mcp23017_set_pullups(&dev, UDB_MCP23017_PORT_A, 0x0F),
                     UDB_MCP23017_OK);
    T_REQUIRE_TXN(&fake, 2, 0x20, false, "0C 0F");
    T_REQUIRE_EQ_INT(udb_mcp23017_set_pullups(&dev, UDB_MCP23017_PORT_B, 0x00),
                     UDB_MCP23017_OK);
    T_REQUIRE_TXN(&fake, 3, 0x20, false, "0D 00");
    T_REQUIRE_EQ_INT(udb_mcp23017_write_latch(&dev, UDB_MCP23017_PORT_A, 0x5A),
                     UDB_MCP23017_OK);
    T_REQUIRE_TXN(&fake, 4, 0x20, false, "14 5A");
    T_REQUIRE_EQ_INT(udb_mcp23017_write_latch(&dev, UDB_MCP23017_PORT_B, 0xA5),
                     UDB_MCP23017_OK);
    T_REQUIRE_TXN(&fake, 5, 0x20, false, "15 A5");

    T_REQUIRE_EQ_INT(udb_mcp23017_read_latch(&dev, UDB_MCP23017_PORT_A, &value),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(value, 0x5A);
    T_REQUIRE_TXN(&fake, 6, 0x20, false, "14");
    T_REQUIRE_TXN(&fake, 7, 0x20, true, "5A");
    T_REQUIRE_EQ_INT(udb_mcp23017_read_latch(&dev, UDB_MCP23017_PORT_B, &value),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(value, 0xA5);
    T_REQUIRE_TXN(&fake, 8, 0x20, false, "15");
    T_REQUIRE_TXN(&fake, 9, 0x20, true, "A5");

    T_REQUIRE_EQ_INT(udb_mcp23017_read_gpio(&dev, UDB_MCP23017_PORT_A, &value),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(value, 0x5A);
    T_REQUIRE_TXN(&fake, 10, 0x20, false, "12");
    T_REQUIRE_TXN(&fake, 11, 0x20, true, "5A");
    T_REQUIRE_EQ_INT(udb_mcp23017_read_input(&dev, UDB_MCP23017_PORT_B, &value),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(value, 0x00); /* inputs, floating, no pull-ups */
    T_REQUIRE_TXN(&fake, 12, 0x20, false, "13");
    T_REQUIRE_TXN(&fake, 13, 0x20, true, "00");
    T_REQUIRE_EQ_INT(fake.log_count, 14);
    T_REQUIRE_EQ_INT(chip->regs8[UDB_MCP23017_REG_IODIR_A], 0x00);
    T_REQUIRE_EQ_INT(chip->regs8[UDB_MCP23017_REG_IODIR_B], 0xFF);
    T_REQUIRE_EQ_INT(chip->regs8[UDB_MCP23017_REG_OLAT_A], 0x5A);
    T_REQUIRE_EQ_INT(chip->regs8[UDB_MCP23017_REG_OLAT_B], 0xA5);
}

static void test_mcp23017_write_latch_while_input(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x20, FAKE_I2C_DEV_MCP23017);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    udb_mcp23017_t dev;
    T_REQUIRE_EQ_INT(udb_mcp23017_init(&dev, bus, 0x20), UDB_MCP23017_OK);

    uint8_t value = 0;
    /* Latch can be preloaded while all pins are inputs; pins must stay high-Z. */
    T_REQUIRE_EQ_INT(udb_mcp23017_write_latch(&dev, UDB_MCP23017_PORT_A, 0x5A),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(udb_mcp23017_read_gpio(&dev, UDB_MCP23017_PORT_A, &value),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(value, 0x00); /* floating inputs, pull-ups off */
    T_REQUIRE_EQ_INT(udb_mcp23017_read_latch(&dev, UDB_MCP23017_PORT_A, &value),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(value, 0x5A);

    /* Enabling outputs drives the preloaded latch. */
    T_REQUIRE_EQ_INT(udb_mcp23017_set_direction(&dev, UDB_MCP23017_PORT_A, 0x00),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(udb_mcp23017_read_gpio(&dev, UDB_MCP23017_PORT_A, &value),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(value, 0x5A);

    /* Going back to inputs hides the latch again but does not erase it. */
    T_REQUIRE_EQ_INT(udb_mcp23017_set_direction(&dev, UDB_MCP23017_PORT_A, 0xFF),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(udb_mcp23017_read_gpio(&dev, UDB_MCP23017_PORT_A, &value),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(value, 0x00);
    T_REQUIRE_EQ_INT(udb_mcp23017_read_latch(&dev, UDB_MCP23017_PORT_A, &value),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(value, 0x5A);
    T_REQUIRE_EQ_INT(udb_mcp23017_set_direction(&dev, UDB_MCP23017_PORT_A, 0x00),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(udb_mcp23017_read_gpio(&dev, UDB_MCP23017_PORT_A, &value),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(value, 0x5A);
    T_REQUIRE_EQ_INT(chip->regs8[UDB_MCP23017_REG_OLAT_A], 0x5A);
}

static void test_mcp23017_read_error_paths(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x20, FAKE_I2C_DEV_MCP23017);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    udb_mcp23017_t dev;
    T_REQUIRE_EQ_INT(udb_mcp23017_init(&dev, bus, 0x20), UDB_MCP23017_OK);
    fake_i2c_reset_log(&fake);

    uint8_t value = 0;
    chip->nack_read = true;
    T_REQUIRE_EQ_INT(udb_mcp23017_read_gpio(&dev, UDB_MCP23017_PORT_A, &value),
                     UDB_MCP23017_ERR_NACK);
    T_REQUIRE_EQ_INT(udb_mcp23017_read_input(&dev, UDB_MCP23017_PORT_B, &value),
                     UDB_MCP23017_ERR_NACK);
    T_REQUIRE_EQ_INT(udb_mcp23017_read_latch(&dev, UDB_MCP23017_PORT_A, &value),
                     UDB_MCP23017_ERR_NACK);
    chip->nack_read = false;

    chip->nack_write = true;
    T_REQUIRE_EQ_INT(udb_mcp23017_set_direction(&dev, UDB_MCP23017_PORT_A, 0x00),
                     UDB_MCP23017_ERR_NACK);
    T_REQUIRE_EQ_INT(udb_mcp23017_set_pullups(&dev, UDB_MCP23017_PORT_B, 0x0F),
                     UDB_MCP23017_ERR_NACK);
    T_REQUIRE_EQ_INT(udb_mcp23017_write_latch(&dev, UDB_MCP23017_PORT_A, 0x55),
                     UDB_MCP23017_ERR_NACK);
    chip->nack_write = false;

    chip->forced_error = UDB_I2C_ERR_TIMEOUT;
    T_REQUIRE_EQ_INT(udb_mcp23017_set_direction(&dev, UDB_MCP23017_PORT_A, 0x00),
                     UDB_MCP23017_ERR_I2C);
    T_REQUIRE_EQ_INT(udb_mcp23017_read_gpio(&dev, UDB_MCP23017_PORT_A, &value),
                     UDB_MCP23017_ERR_I2C);
    chip->forced_error = UDB_I2C_ERR_BUS;
    T_REQUIRE_EQ_INT(udb_mcp23017_write_latch(&dev, UDB_MCP23017_PORT_A, 0x55),
                     UDB_MCP23017_ERR_I2C);
    chip->forced_error = 77;
    T_REQUIRE_EQ_INT(udb_mcp23017_read_gpio(&dev, UDB_MCP23017_PORT_A, &value),
                     UDB_MCP23017_ERR_I2C);
    chip->forced_error = 0;

    /* A failed latch write must not change the latch. */
    chip->fail_write_number = chip->write_attempts + 1u;
    T_REQUIRE_EQ_INT(udb_mcp23017_write_latch(&dev, UDB_MCP23017_PORT_A, 0x77),
                     UDB_MCP23017_ERR_NACK);
    chip->fail_write_number = 0;
    T_REQUIRE_EQ_INT(chip->regs8[UDB_MCP23017_REG_OLAT_A], 0x00);

    /* Pointer write succeeds, data read is NACKed. */
    chip->fail_read_number = chip->read_attempts + 1u;
    T_REQUIRE_EQ_INT(udb_mcp23017_read_gpio(&dev, UDB_MCP23017_PORT_A, &value),
                     UDB_MCP23017_ERR_NACK);
    chip->fail_read_number = 0;

    /* Invalid arguments: no bus traffic. */
    fake_i2c_reset_log(&fake);
    T_REQUIRE_EQ_INT(udb_mcp23017_set_direction(&dev, (udb_mcp23017_port_t)2, 0x00),
                     UDB_MCP23017_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_mcp23017_set_pullups(&dev, (udb_mcp23017_port_t)2, 0x00),
                     UDB_MCP23017_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_mcp23017_write_latch(&dev, (udb_mcp23017_port_t)2, 0x00),
                     UDB_MCP23017_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_mcp23017_read_latch(&dev, (udb_mcp23017_port_t)2, &value),
                     UDB_MCP23017_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_mcp23017_read_gpio(&dev, (udb_mcp23017_port_t)2, &value),
                     UDB_MCP23017_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_mcp23017_read_input(&dev, (udb_mcp23017_port_t)2, &value),
                     UDB_MCP23017_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_mcp23017_read_gpio(&dev, UDB_MCP23017_PORT_A, NULL),
                     UDB_MCP23017_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_mcp23017_read_latch(&dev, UDB_MCP23017_PORT_A, NULL),
                     UDB_MCP23017_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_mcp23017_read_input(&dev, UDB_MCP23017_PORT_A, NULL),
                     UDB_MCP23017_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_mcp23017_set_direction(NULL, UDB_MCP23017_PORT_A, 0x00),
                     UDB_MCP23017_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_mcp23017_write_latch(NULL, UDB_MCP23017_PORT_A, 0x00),
                     UDB_MCP23017_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_mcp23017_read_gpio(NULL, UDB_MCP23017_PORT_A, &value),
                     UDB_MCP23017_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_mcp23017_read_input(NULL, UDB_MCP23017_PORT_A, &value),
                     UDB_MCP23017_ERR_ARG);
    T_REQUIRE_EQ_INT(fake.write_calls, 0);
    T_REQUIRE_EQ_INT(fake.read_calls, 0);
    T_REQUIRE_EQ_INT(fake.log_count, 0);

    /* Error injection removed: normal operation resumes. */
    T_REQUIRE_EQ_INT(udb_mcp23017_set_direction(&dev, UDB_MCP23017_PORT_A, 0x00),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(udb_mcp23017_write_latch(&dev, UDB_MCP23017_PORT_A, 0x3C),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(udb_mcp23017_read_gpio(&dev, UDB_MCP23017_PORT_A, &value),
                     UDB_MCP23017_OK);
    T_REQUIRE_EQ_INT(value, 0x3C);
}

/* -------------------------------------------------------------------------- */
/* udb_i2c 24-bit / 40-bit helper tests (INA228 additions)                    */
/* -------------------------------------------------------------------------- */

static void test_i2c_reg24_and_reg40_byte_order(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x40, FAKE_I2C_DEV_INA228);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);

    fake_i2c_set_ina228_reg(chip, 0x04u, 0x123456u);
    uint32_t value24 = 0;
    T_REQUIRE_EQ_INT(udb_i2c_read_reg24(bus, 0x40, 0x04, &value24), UDB_I2C_OK);
    T_REQUIRE_EQ_INT(value24, 0x123456);
    T_REQUIRE_EQ_INT(fake.log_count, 2);
    T_REQUIRE_TXN(&fake, 0, 0x40, false, "04");
    T_REQUIRE_TXN(&fake, 1, 0x40, true, "12 34 56");

    fake_i2c_set_ina228_reg(chip, 0x09u, 0x0102030405ull);
    uint64_t value40 = 0;
    T_REQUIRE_EQ_INT(udb_i2c_read_reg40(bus, 0x40, 0x09, &value40), UDB_I2C_OK);
    T_REQUIRE_EQ_INT(value40, 0x0102030405LL);
    T_REQUIRE_EQ_INT(fake.log_count, 4);
    T_REQUIRE_TXN(&fake, 2, 0x40, false, "09");
    T_REQUIRE_TXN(&fake, 3, 0x40, true, "01 02 03 04 05");

    T_REQUIRE_EQ_INT(udb_i2c_write_reg24(bus, 0x40, 0x08u, 0xABCDEFu), UDB_I2C_OK);
    T_REQUIRE_EQ_INT(fake_i2c_get_ina228_reg(chip, 0x08u), 0xABCDEF);
    T_REQUIRE_EQ_INT(fake.log_count, 5);
    T_REQUIRE_TXN(&fake, 4, 0x40, false, "08 AB CD EF");

    value24 = 0;
    T_REQUIRE_EQ_INT(udb_i2c_read_reg24(bus, 0x40, 0x08, &value24), UDB_I2C_OK);
    T_REQUIRE_EQ_INT(value24, 0xABCDEF);
    T_REQUIRE_TXN(&fake, 5, 0x40, false, "08");
    T_REQUIRE_TXN(&fake, 6, 0x40, true, "AB CD EF");

    T_REQUIRE_EQ_INT(udb_i2c_write_reg40(bus, 0x40, 0x0Au, 0x0102030405ull), UDB_I2C_OK);
    T_REQUIRE_EQ_INT(fake_i2c_get_ina228_reg(chip, 0x0Au), 0x0102030405LL);
    T_REQUIRE_EQ_INT(fake.log_count, 8);
    T_REQUIRE_TXN(&fake, 7, 0x40, false, "0A 01 02 03 04 05");
}

static void test_i2c_reg24_40_arg_validation(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    uint32_t value24 = 0;
    uint64_t value40 = 0;

    T_REQUIRE_EQ_INT(udb_i2c_write_reg24(NULL, 0x40, 0x00, 0x123456u), UDB_I2C_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_i2c_write_reg24(bus, 0x80, 0x00, 0x123456u), UDB_I2C_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_i2c_write_reg40(NULL, 0x40, 0x00, 0x0102030405ull),
                     UDB_I2C_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_i2c_write_reg40(bus, 0x80, 0x00, 0x0102030405ull),
                     UDB_I2C_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_i2c_read_reg24(NULL, 0x40, 0x00, &value24), UDB_I2C_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_i2c_read_reg24(bus, 0x80, 0x00, &value24), UDB_I2C_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_i2c_read_reg24(bus, 0x40, 0x00, NULL), UDB_I2C_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_i2c_read_reg40(NULL, 0x40, 0x00, &value40), UDB_I2C_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_i2c_read_reg40(bus, 0x80, 0x00, &value40), UDB_I2C_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_i2c_read_reg40(bus, 0x40, 0x00, NULL), UDB_I2C_ERR_ARG);
    T_REQUIRE_EQ_INT(fake.write_calls, 0);
    T_REQUIRE_EQ_INT(fake.read_calls, 0);
    T_REQUIRE_EQ_INT(value24, 0);
    T_REQUIRE_EQ_INT(value40, 0);
}

/* -------------------------------------------------------------------------- */
/* INA228 tests                                                               */
/* -------------------------------------------------------------------------- */

static void test_ina228_default_config(void) {
    udb_ina228_config_t config;
    memset(&config, 0, sizeof(config));
    T_REQUIRE_EQ_INT(udb_ina228_default_config(&config, 1000000u, 50u), UDB_INA228_OK);
    T_REQUIRE_EQ_INT(config.shunt_uohm, 1000000);
    T_REQUIRE_EQ_INT(config.max_current_ma, 50);
    T_REQUIRE_EQ_INT(config.adc_range, UDB_INA228_ADC_RANGE_163_84MV);
    T_REQUIRE_EQ_INT(config.averaging, UDB_INA228_AVG_16);
    T_REQUIRE_EQ_INT(config.bus_conversion_time, UDB_INA228_CONV_1052US);
    T_REQUIRE_EQ_INT(config.shunt_conversion_time, UDB_INA228_CONV_1052US);
    T_REQUIRE_EQ_INT(config.temp_conversion_time, UDB_INA228_CONV_1052US);
    T_REQUIRE_EQ_INT(config.mode, UDB_INA228_MODE_CONTINUOUS_SHUNT_BUS);
    T_REQUIRE_EQ_INT(udb_ina228_default_config(NULL, 10000u, 5000u), UDB_INA228_ERR_ARG);
}

/*
 * External-supply high range baseline: 10 mOhm, 5 A, ADCRANGE=0.
 * CURRENT_LSB = ceil(5,000,000 uA / 524287) = 10 uA.
 * SHUNT_CAL = round(131072 * 10 * 10000 / 1e7) = 1311 (0x051F).
 * CONFIG = 0x0000, ADC_CONFIG = 0xBB6A (AVG_16, 1052 us, continuous shunt+bus).
 */
static void test_ina228_init_sequence_high_range_5a(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x40, FAKE_I2C_DEV_INA228);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    udb_ina228_config_t config;
    T_REQUIRE_EQ_INT(udb_ina228_default_config(&config, 10000u, 5000u), UDB_INA228_OK);
    udb_ina228_t dev;
    T_REQUIRE_EQ_INT(udb_ina228_init(&dev, bus, 0x40, &config), UDB_INA228_OK);

    T_REQUIRE(dev.initialized);
    T_REQUIRE_EQ_INT(dev.addr7, 0x40);
    T_REQUIRE_EQ_INT(dev.config, 0x0000);
    T_REQUIRE_EQ_INT(dev.adc_config, 0xBB6A);
    T_REQUIRE_EQ_INT(dev.shunt_cal, 1311);
    T_REQUIRE_EQ_INT(dev.current_lsb_ua, 10);
    T_REQUIRE_EQ_INT(dev.shunt_uohm, 10000);
    T_REQUIRE_EQ_INT(dev.max_current_ma, 5000);
    T_REQUIRE_EQ_INT(dev.adc_range, UDB_INA228_ADC_RANGE_163_84MV);

    /* IDs first, then CONFIG, ADC_CONFIG, SHUNT_CAL. */
    T_REQUIRE_EQ_INT(fake.log_count, 7);
    T_REQUIRE_TXN(&fake, 0, 0x40, false, "3E");
    T_REQUIRE_TXN(&fake, 1, 0x40, true, "54 49");
    T_REQUIRE_TXN(&fake, 2, 0x40, false, "3F");
    T_REQUIRE_TXN(&fake, 3, 0x40, true, "22 81");
    T_REQUIRE_TXN(&fake, 4, 0x40, false, "00 00 00");
    T_REQUIRE_TXN(&fake, 5, 0x40, false, "01 BB 6A");
    T_REQUIRE_TXN(&fake, 6, 0x40, false, "02 05 1F");
    T_REQUIRE_EQ_INT(fake_i2c_get_ina228_reg(chip, 0x00u), 0x0000);
    T_REQUIRE_EQ_INT(fake_i2c_get_ina228_reg(chip, 0x01u), 0xBB6A);
    T_REQUIRE_EQ_INT(fake_i2c_get_ina228_reg(chip, 0x02u), 1311);
    T_REQUIRE_EQ_INT(chip->write_attempts, 5);
    T_REQUIRE_EQ_INT(chip->read_attempts, 2);
}

/*
 * External-supply low range baseline: 1 Ohm, 50 mA, ADCRANGE=0.
 * CURRENT_LSB = ceil(50,000 / 524287) = 1 uA.
 * SHUNT_CAL = round(131072 * 1 * 1,000,000 / 1e7) = 13107 (0x3333).
 * 50 mA x 1 Ohm = 50 mV, inside the +/-163.84 mV range 0.
 */
static void test_ina228_init_sequence_low_range_1ohm(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x4F, FAKE_I2C_DEV_INA228);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    udb_ina228_config_t config;
    T_REQUIRE_EQ_INT(udb_ina228_default_config(&config, 1000000u, 50u), UDB_INA228_OK);
    udb_ina228_t dev;
    /* 0x4F is the top of the INA228 address range. */
    T_REQUIRE_EQ_INT(udb_ina228_init(&dev, bus, 0x4F, &config), UDB_INA228_OK);
    T_REQUIRE(dev.initialized);
    T_REQUIRE_EQ_INT(dev.current_lsb_ua, 1);
    T_REQUIRE_EQ_INT(dev.shunt_cal, 13107);
    T_REQUIRE_EQ_INT(dev.config, 0x0000);
    T_REQUIRE_EQ_INT(dev.adc_config, 0xBB6A);
    T_REQUIRE_EQ_INT(fake_i2c_get_ina228_reg(chip, 0x02u), 13107);
    T_REQUIRE_EQ_INT(fake.log_count, 7);
    T_REQUIRE_TXN(&fake, 0, 0x4F, false, "3E");
    T_REQUIRE_TXN(&fake, 1, 0x4F, true, "54 49");
    T_REQUIRE_TXN(&fake, 2, 0x4F, false, "3F");
    T_REQUIRE_TXN(&fake, 3, 0x4F, true, "22 81");
    T_REQUIRE_TXN(&fake, 4, 0x4F, false, "00 00 00");
    T_REQUIRE_TXN(&fake, 5, 0x4F, false, "01 BB 6A");
    T_REQUIRE_TXN(&fake, 6, 0x4F, false, "02 33 33");
}

static void test_ina228_init_calibration_3a(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x40, FAKE_I2C_DEV_INA228);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    udb_ina228_config_t config;
    T_REQUIRE_EQ_INT(udb_ina228_default_config(&config, 10000u, 3000u), UDB_INA228_OK);
    udb_ina228_t dev;
    /* CURRENT_LSB = ceil(3,000,000 / 524287) = 6 uA; CAL = 786 (0x0312). */
    T_REQUIRE_EQ_INT(udb_ina228_init(&dev, bus, 0x40, &config), UDB_INA228_OK);
    T_REQUIRE_EQ_INT(dev.current_lsb_ua, 6);
    T_REQUIRE_EQ_INT(dev.shunt_cal, 786);
    T_REQUIRE_EQ_INT(fake_i2c_get_ina228_reg(chip, 0x02u), 786);
    T_REQUIRE_TXN(&fake, 6, 0x40, false, "02 03 12");
}

/*
 * ADCRANGE=1 (+/-40.96 mV): 10 mOhm, 4 A fits exactly at 40 mV.
 * CURRENT_LSB = 8 uA; base CAL = round(131072*8*10000/1e7) = 1049;
 * register value = base x 4 = 4196 (0x1064); CONFIG.ADCRANGE bit 4 = 0x0010.
 */
static void test_ina228_init_adcrange1_calibration(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x40, FAKE_I2C_DEV_INA228);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    udb_ina228_config_t config;
    T_REQUIRE_EQ_INT(udb_ina228_default_config(&config, 10000u, 4000u), UDB_INA228_OK);
    config.adc_range = UDB_INA228_ADC_RANGE_40_96MV;
    udb_ina228_t dev;
    T_REQUIRE_EQ_INT(udb_ina228_init(&dev, bus, 0x40, &config), UDB_INA228_OK);
    T_REQUIRE(dev.initialized);
    T_REQUIRE_EQ_INT(dev.current_lsb_ua, 8);
    T_REQUIRE_EQ_INT(dev.config, 0x0010);
    T_REQUIRE_EQ_INT(dev.shunt_cal, 4196);
    T_REQUIRE_EQ_INT(dev.adc_range, UDB_INA228_ADC_RANGE_40_96MV);
    T_REQUIRE_EQ_INT(fake_i2c_get_ina228_reg(chip, 0x00u), 0x0010);
    T_REQUIRE_EQ_INT(fake_i2c_get_ina228_reg(chip, 0x01u), 0xBB6A);
    T_REQUIRE_EQ_INT(fake_i2c_get_ina228_reg(chip, 0x02u), 4196);
    T_REQUIRE_TXN(&fake, 4, 0x40, false, "00 00 10");
    T_REQUIRE_TXN(&fake, 5, 0x40, false, "01 BB 6A");
    T_REQUIRE_TXN(&fake, 6, 0x40, false, "02 10 64");
}

/*
 * 1 uOhm at 1 A: the max-current LSB would be 2 uA, but SHUNT_CAL would round
 * to zero; the driver raises CURRENT_LSB to 39 uA so base CAL is 1.
 */
static void test_ina228_init_calibration_floor(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x40, FAKE_I2C_DEV_INA228);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    udb_ina228_config_t config;
    T_REQUIRE_EQ_INT(udb_ina228_default_config(&config, 1u, 1000u), UDB_INA228_OK);
    udb_ina228_t dev;
    T_REQUIRE_EQ_INT(udb_ina228_init(&dev, bus, 0x40, &config), UDB_INA228_OK);
    T_REQUIRE_EQ_INT(dev.current_lsb_ua, 39);
    T_REQUIRE_EQ_INT(dev.shunt_cal, 1);
    T_REQUIRE_EQ_INT(fake_i2c_get_ina228_reg(chip, 0x02u), 1);
    T_REQUIRE_TXN(&fake, 6, 0x40, false, "02 00 01");
}

static void test_ina228_init_full_scale_boundary(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x40, FAKE_I2C_DEV_INA228);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    udb_ina228_config_t config;
    udb_ina228_t dev;

    /* 10 mOhm x 16,384 mA = 163.84 mV exactly: accepted. */
    T_REQUIRE_EQ_INT(udb_ina228_default_config(&config, 10000u, 16384u), UDB_INA228_OK);
    T_REQUIRE_EQ_INT(udb_ina228_init(&dev, bus, 0x40, &config), UDB_INA228_OK);
    T_REQUIRE_EQ_INT(dev.current_lsb_ua, 32);
    T_REQUIRE_EQ_INT(dev.shunt_cal, 4194);
    T_REQUIRE_TXN(&fake, 6, 0x40, false, "02 10 62");

    /* One mA more exceeds +/-163.84 mV: rejected before any bus traffic. */
    fake_i2c_reset_log(&fake);
    udb_ina228_config_t too_big;
    T_REQUIRE_EQ_INT(udb_ina228_default_config(&too_big, 10000u, 16385u), UDB_INA228_OK);
    udb_ina228_t rejected;
    T_REQUIRE_EQ_INT(udb_ina228_init(&rejected, bus, 0x40, &too_big),
                     UDB_INA228_ERR_RANGE);
    T_REQUIRE(!rejected.initialized);
    T_REQUIRE_EQ_INT(fake.log_count, 0);
    T_REQUIRE_EQ_INT(fake.write_calls, 0);
    T_REQUIRE_EQ_INT(fake.read_calls, 0);

    /* ADCRANGE=1: 10 mOhm x 4096 mA = 40.96 mV exactly: accepted. */
    T_REQUIRE_EQ_INT(udb_ina228_default_config(&config, 10000u, 4096u), UDB_INA228_OK);
    config.adc_range = UDB_INA228_ADC_RANGE_40_96MV;
    T_REQUIRE_EQ_INT(udb_ina228_init(&dev, bus, 0x40, &config), UDB_INA228_OK);
    T_REQUIRE_EQ_INT(dev.current_lsb_ua, 8);
    T_REQUIRE_EQ_INT(dev.shunt_cal, 4196);
    T_REQUIRE_EQ_INT(dev.config, 0x0010);

    /* 4097 mA and 5000 mA both exceed +/-40.96 mV. */
    fake_i2c_reset_log(&fake);
    T_REQUIRE_EQ_INT(udb_ina228_default_config(&too_big, 10000u, 4097u), UDB_INA228_OK);
    too_big.adc_range = UDB_INA228_ADC_RANGE_40_96MV;
    T_REQUIRE_EQ_INT(udb_ina228_init(&rejected, bus, 0x40, &too_big),
                     UDB_INA228_ERR_RANGE);
    T_REQUIRE_EQ_INT(udb_ina228_default_config(&too_big, 10000u, 5000u), UDB_INA228_OK);
    too_big.adc_range = UDB_INA228_ADC_RANGE_40_96MV;
    T_REQUIRE_EQ_INT(udb_ina228_init(&rejected, bus, 0x40, &too_big),
                     UDB_INA228_ERR_RANGE);
    T_REQUIRE(!rejected.initialized);
    T_REQUIRE_EQ_INT(fake.log_count, 0);
    T_REQUIRE_EQ_INT(fake.write_calls, 0);
    T_REQUIRE_EQ_INT(fake.read_calls, 0);
}

static void test_ina228_init_shunt_cal_limits(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x40, FAKE_I2C_DEV_INA228);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    udb_ina228_config_t config;
    udb_ina228_t dev;

    /* 131072 * 1 * 2,499,900 / 1e7 = 32766.7 -> 32767, the 15-bit maximum. */
    T_REQUIRE_EQ_INT(udb_ina228_default_config(&config, 2499900u, 65u), UDB_INA228_OK);
    T_REQUIRE_EQ_INT(udb_ina228_init(&dev, bus, 0x40, &config), UDB_INA228_OK);
    T_REQUIRE_EQ_INT(dev.current_lsb_ua, 1);
    T_REQUIRE_EQ_INT(dev.shunt_cal, 32767);
    T_REQUIRE_EQ_INT(fake_i2c_get_ina228_reg(chip, 0x02u), 32767);
    T_REQUIRE_TXN(&fake, 6, 0x40, false, "02 7F FF");

    /* 2,500,000 uOhm would need 32768: rejected, no bus traffic. */
    fake_i2c_reset_log(&fake);
    udb_ina228_config_t bad;
    udb_ina228_t rejected;
    T_REQUIRE_EQ_INT(udb_ina228_default_config(&bad, 2500000u, 65u), UDB_INA228_OK);
    T_REQUIRE_EQ_INT(udb_ina228_init(&rejected, bus, 0x40, &bad), UDB_INA228_ERR_RANGE);
    T_REQUIRE(!rejected.initialized);

    /* 1 Ohm with ADCRANGE=1: base 13107 x 4 = 52428 > 32767: rejected. */
    T_REQUIRE_EQ_INT(udb_ina228_default_config(&bad, 1000000u, 40u), UDB_INA228_OK);
    bad.adc_range = UDB_INA228_ADC_RANGE_40_96MV;
    T_REQUIRE_EQ_INT(udb_ina228_init(&rejected, bus, 0x40, &bad), UDB_INA228_ERR_RANGE);
    T_REQUIRE_EQ_INT(fake.log_count, 0);
    T_REQUIRE_EQ_INT(fake.write_calls, 0);
    T_REQUIRE_EQ_INT(fake.read_calls, 0);
}

static void test_ina228_init_rejects_bad_args(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x40, FAKE_I2C_DEV_INA228);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    udb_ina228_config_t config;
    T_REQUIRE_EQ_INT(udb_ina228_default_config(&config, 10000u, 5000u), UDB_INA228_OK);
    udb_ina228_t dev;

    T_REQUIRE_EQ_INT(udb_ina228_init(NULL, bus, 0x40, &config), UDB_INA228_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_ina228_init(&dev, NULL, 0x40, &config), UDB_INA228_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_ina228_init(&dev, bus, 0x40, NULL), UDB_INA228_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_ina228_init(&dev, bus, 0x3F, &config), UDB_INA228_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_ina228_init(&dev, bus, 0x50, &config), UDB_INA228_ERR_ARG);

    udb_i2c_bus_t partial = *bus;
    partial.write = NULL;
    T_REQUIRE_EQ_INT(udb_ina228_init(&dev, &partial, 0x40, &config), UDB_INA228_ERR_ARG);
    partial = *bus;
    partial.read = NULL;
    T_REQUIRE_EQ_INT(udb_ina228_init(&dev, &partial, 0x40, &config), UDB_INA228_ERR_ARG);

    udb_ina228_config_t bad = config;
    bad.adc_range = (udb_ina228_adc_range_t)2;
    T_REQUIRE_EQ_INT(udb_ina228_init(&dev, bus, 0x40, &bad), UDB_INA228_ERR_ARG);
    bad = config;
    bad.averaging = (udb_ina228_avg_t)8;
    T_REQUIRE_EQ_INT(udb_ina228_init(&dev, bus, 0x40, &bad), UDB_INA228_ERR_ARG);
    bad = config;
    bad.bus_conversion_time = (udb_ina228_conv_time_t)8;
    T_REQUIRE_EQ_INT(udb_ina228_init(&dev, bus, 0x40, &bad), UDB_INA228_ERR_ARG);
    bad = config;
    bad.shunt_conversion_time = (udb_ina228_conv_time_t)8;
    T_REQUIRE_EQ_INT(udb_ina228_init(&dev, bus, 0x40, &bad), UDB_INA228_ERR_ARG);
    bad = config;
    bad.temp_conversion_time = (udb_ina228_conv_time_t)8;
    T_REQUIRE_EQ_INT(udb_ina228_init(&dev, bus, 0x40, &bad), UDB_INA228_ERR_ARG);
    bad = config;
    bad.mode = (udb_ina228_mode_t)16;
    T_REQUIRE_EQ_INT(udb_ina228_init(&dev, bus, 0x40, &bad), UDB_INA228_ERR_ARG);

    T_REQUIRE(!dev.initialized);
    T_REQUIRE_EQ_INT(fake.write_calls, 0);
    T_REQUIRE_EQ_INT(fake.read_calls, 0);
    T_REQUIRE_EQ_INT(fake.log_count, 0);
}

static void test_ina228_init_rejects_out_of_range_config(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x40, FAKE_I2C_DEV_INA228);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    udb_ina228_config_t base;
    T_REQUIRE_EQ_INT(udb_ina228_default_config(&base, 10000u, 5000u), UDB_INA228_OK);
    udb_ina228_t dev;

    udb_ina228_config_t bad = base;
    bad.shunt_uohm = 0;
    T_REQUIRE_EQ_INT(udb_ina228_init(&dev, bus, 0x40, &bad), UDB_INA228_ERR_RANGE);
    bad = base;
    bad.max_current_ma = 0;
    T_REQUIRE_EQ_INT(udb_ina228_init(&dev, bus, 0x40, &bad), UDB_INA228_ERR_RANGE);
    bad = base;
    bad.shunt_uohm = UDB_INA228_SHUNT_UOHM_MAX + 1u;
    T_REQUIRE_EQ_INT(udb_ina228_init(&dev, bus, 0x40, &bad), UDB_INA228_ERR_RANGE);
    bad = base;
    bad.max_current_ma = UDB_INA228_MAX_CURRENT_MA_MAX + 1u;
    T_REQUIRE_EQ_INT(udb_ina228_init(&dev, bus, 0x40, &bad), UDB_INA228_ERR_RANGE);
    bad = base;
    bad.max_current_ma = 20000u; /* 200 mV across 10 mOhm > 163.84 mV */
    T_REQUIRE_EQ_INT(udb_ina228_init(&dev, bus, 0x40, &bad), UDB_INA228_ERR_RANGE);

    T_REQUIRE(!dev.initialized);
    T_REQUIRE_EQ_INT(fake.write_calls, 0);
    T_REQUIRE_EQ_INT(fake.read_calls, 0);
    T_REQUIRE_EQ_INT(fake.log_count, 0);
}

static void test_ina228_id_verification(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x40, FAKE_I2C_DEV_INA228);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    udb_ina228_config_t config;
    T_REQUIRE_EQ_INT(udb_ina228_default_config(&config, 10000u, 5000u), UDB_INA228_OK);
    udb_ina228_t dev;

    /* Wrong manufacturer ID: rejected before any write. */
    fake_i2c_set_ina228_reg(chip, UDB_INA228_REG_MANUFACTURER_ID, 0x1234u);
    T_REQUIRE_EQ_INT(udb_ina228_init(&dev, bus, 0x40, &config), UDB_INA228_ERR_ID);
    T_REQUIRE(!dev.initialized);
    T_REQUIRE_EQ_INT(fake.log_count, 2);
    T_REQUIRE_TXN(&fake, 0, 0x40, false, "3E");
    T_REQUIRE_TXN(&fake, 1, 0x40, true, "12 34");
    T_REQUIRE_EQ_INT(fake_i2c_get_ina228_reg(chip, 0x00u), 0x0000);
    T_REQUIRE_EQ_INT(fake_i2c_get_ina228_reg(chip, 0x01u), 0xFB68);
    T_REQUIRE_EQ_INT(fake_i2c_get_ina228_reg(chip, 0x02u), 0x1000);

    /* Wrong die ID (DIEID 0x229): rejected before any write. */
    fake_i2c_set_ina228_reg(chip, UDB_INA228_REG_MANUFACTURER_ID, 0x5449u);
    fake_i2c_set_ina228_reg(chip, UDB_INA228_REG_DEVICE_ID, 0x2290u);
    fake_i2c_reset_log(&fake);
    T_REQUIRE_EQ_INT(udb_ina228_init(&dev, bus, 0x40, &config), UDB_INA228_ERR_ID);
    T_REQUIRE(!dev.initialized);
    T_REQUIRE_EQ_INT(fake.log_count, 4);
    T_REQUIRE_TXN(&fake, 2, 0x40, false, "3F");
    T_REQUIRE_TXN(&fake, 3, 0x40, true, "22 90");
    T_REQUIRE_EQ_INT(fake_i2c_get_ina228_reg(chip, 0x01u), 0xFB68);
    T_REQUIRE_EQ_INT(fake_i2c_get_ina228_reg(chip, 0x02u), 0x1000);

    /* Device ID 0x2280 (revision 0) is accepted as well as reset 0x2281. */
    fake_i2c_set_ina228_reg(chip, UDB_INA228_REG_DEVICE_ID, 0x2280u);
    fake_i2c_reset_log(&fake);
    T_REQUIRE_EQ_INT(udb_ina228_init(&dev, bus, 0x40, &config), UDB_INA228_OK);
    T_REQUIRE(dev.initialized);
    T_REQUIRE_EQ_INT(fake.log_count, 7);
    T_REQUIRE_TXN(&fake, 3, 0x40, true, "22 80");
    T_REQUIRE_TXN(&fake, 4, 0x40, false, "00 00 00");
    T_REQUIRE_TXN(&fake, 5, 0x40, false, "01 BB 6A");
    T_REQUIRE_TXN(&fake, 6, 0x40, false, "02 05 1F");
    T_REQUIRE_EQ_INT(fake_i2c_get_ina228_reg(chip, 0x02u), 1311);

    uint16_t id = 0;
    T_REQUIRE_EQ_INT(udb_ina228_read_manufacturer_id(&dev, &id), UDB_INA228_OK);
    T_REQUIRE_EQ_INT(id, 0x5449);
    T_REQUIRE_EQ_INT(udb_ina228_read_device_id(&dev, &id), UDB_INA228_OK);
    T_REQUIRE_EQ_INT(id, 0x2280);
}

static void test_ina228_init_read_nack_paths(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x40, FAKE_I2C_DEV_INA228);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    udb_ina228_config_t config;
    T_REQUIRE_EQ_INT(udb_ina228_default_config(&config, 10000u, 5000u), UDB_INA228_OK);
    udb_ina228_t dev;

    /* Fail the first read (manufacturer ID, register 0x3E). */
    chip->fail_read_number = 1;
    T_REQUIRE_EQ_INT(udb_ina228_init(&dev, bus, 0x40, &config), UDB_INA228_ERR_NACK);
    T_REQUIRE(!dev.initialized);
    T_REQUIRE_EQ_INT(chip->write_attempts, 1);
    T_REQUIRE_EQ_INT(chip->read_attempts, 1);
    T_REQUIRE_EQ_INT(fake.log_count, 1);
    T_REQUIRE_TXN(&fake, 0, 0x40, false, "3E");
    T_REQUIRE_EQ_INT(fake_i2c_get_ina228_reg(chip, 0x01u), 0xFB68);
    T_REQUIRE_EQ_INT(fake_i2c_get_ina228_reg(chip, 0x02u), 0x1000);

    /* Fail the second read (device ID, register 0x3F). */
    chip = fake_i2c_attach(&fake, 0x40, FAKE_I2C_DEV_INA228);
    fake_i2c_reset_log(&fake);
    chip->fail_read_number = 2;
    T_REQUIRE_EQ_INT(udb_ina228_init(&dev, bus, 0x40, &config), UDB_INA228_ERR_NACK);
    T_REQUIRE(!dev.initialized);
    T_REQUIRE_EQ_INT(chip->write_attempts, 2);
    T_REQUIRE_EQ_INT(chip->read_attempts, 2);
    T_REQUIRE_EQ_INT(fake.log_count, 3);
    T_REQUIRE_TXN(&fake, 0, 0x40, false, "3E");
    T_REQUIRE_TXN(&fake, 1, 0x40, true, "54 49");
    T_REQUIRE_TXN(&fake, 2, 0x40, false, "3F");
    T_REQUIRE_EQ_INT(fake_i2c_get_ina228_reg(chip, 0x02u), 0x1000);
}

static void test_ina228_init_write_nack_paths(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x40, FAKE_I2C_DEV_INA228);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    udb_ina228_config_t config;
    T_REQUIRE_EQ_INT(udb_ina228_default_config(&config, 10000u, 5000u), UDB_INA228_OK);
    udb_ina228_t dev;

    /* Write attempts: #1 pointer 3E, #2 pointer 3F, #3 CONFIG, #4 ADC_CONFIG,
     * #5 SHUNT_CAL. NACK CONFIG: only the two ID reads were logged. */
    chip->fail_write_number = 3;
    T_REQUIRE_EQ_INT(udb_ina228_init(&dev, bus, 0x40, &config), UDB_INA228_ERR_NACK);
    T_REQUIRE(!dev.initialized);
    T_REQUIRE_EQ_INT(chip->write_attempts, 3);
    T_REQUIRE_EQ_INT(fake.log_count, 4);
    T_REQUIRE_TXN(&fake, 0, 0x40, false, "3E");
    T_REQUIRE_TXN(&fake, 1, 0x40, true, "54 49");
    T_REQUIRE_TXN(&fake, 2, 0x40, false, "3F");
    T_REQUIRE_TXN(&fake, 3, 0x40, true, "22 81");
    T_REQUIRE_EQ_INT(fake_i2c_get_ina228_reg(chip, 0x00u), 0x0000);
    T_REQUIRE_EQ_INT(fake_i2c_get_ina228_reg(chip, 0x01u), 0xFB68);
    T_REQUIRE_EQ_INT(fake_i2c_get_ina228_reg(chip, 0x02u), 0x1000);

    /* NACK ADC_CONFIG: CONFIG was written, ADC_CONFIG and SHUNT_CAL were not. */
    chip = fake_i2c_attach(&fake, 0x40, FAKE_I2C_DEV_INA228);
    fake_i2c_reset_log(&fake);
    chip->fail_write_number = 4;
    T_REQUIRE_EQ_INT(udb_ina228_init(&dev, bus, 0x40, &config), UDB_INA228_ERR_NACK);
    T_REQUIRE(!dev.initialized);
    T_REQUIRE_EQ_INT(chip->write_attempts, 4);
    T_REQUIRE_EQ_INT(fake.log_count, 5);
    T_REQUIRE_TXN(&fake, 4, 0x40, false, "00 00 00");
    T_REQUIRE_EQ_INT(fake_i2c_get_ina228_reg(chip, 0x01u), 0xFB68);
    T_REQUIRE_EQ_INT(fake_i2c_get_ina228_reg(chip, 0x02u), 0x1000);

    /* NACK SHUNT_CAL: CONFIG and ADC_CONFIG were written, calibration was not. */
    chip = fake_i2c_attach(&fake, 0x40, FAKE_I2C_DEV_INA228);
    fake_i2c_reset_log(&fake);
    chip->fail_write_number = 5;
    T_REQUIRE_EQ_INT(udb_ina228_init(&dev, bus, 0x40, &config), UDB_INA228_ERR_NACK);
    T_REQUIRE(!dev.initialized);
    T_REQUIRE_EQ_INT(chip->write_attempts, 5);
    T_REQUIRE_EQ_INT(fake.log_count, 6);
    T_REQUIRE_TXN(&fake, 5, 0x40, false, "01 BB 6A");
    T_REQUIRE_EQ_INT(fake_i2c_get_ina228_reg(chip, 0x01u), 0xBB6A);
    T_REQUIRE_EQ_INT(fake_i2c_get_ina228_reg(chip, 0x02u), 0x1000);

    /* Re-attached device and removed injection: init succeeds. */
    chip = fake_i2c_attach(&fake, 0x40, FAKE_I2C_DEV_INA228);
    (void)chip;
    T_REQUIRE_EQ_INT(udb_ina228_init(&dev, bus, 0x40, &config), UDB_INA228_OK);
    T_REQUIRE(dev.initialized);
}

static void test_ina228_init_absent_and_forced_errors(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x40, FAKE_I2C_DEV_INA228);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    udb_ina228_config_t config;
    T_REQUIRE_EQ_INT(udb_ina228_default_config(&config, 10000u, 5000u), UDB_INA228_OK);
    udb_ina228_t dev;

    /* Valid INA228 address, but no device on the bus. */
    T_REQUIRE_EQ_INT(udb_ina228_init(&dev, bus, 0x41, &config), UDB_INA228_ERR_NACK);
    T_REQUIRE(!dev.initialized);
    T_REQUIRE_EQ_INT(fake_i2c_get_ina228_reg(chip, 0x01u), 0xFB68);

    chip->nack_write = true;
    T_REQUIRE_EQ_INT(udb_ina228_init(&dev, bus, 0x40, &config), UDB_INA228_ERR_NACK);
    T_REQUIRE(!dev.initialized);
    chip->nack_write = false;

    chip->forced_error = UDB_I2C_ERR_TIMEOUT;
    T_REQUIRE_EQ_INT(udb_ina228_init(&dev, bus, 0x40, &config), UDB_INA228_ERR_I2C);
    T_REQUIRE(!dev.initialized);
    chip->forced_error = UDB_I2C_ERR_BUS;
    T_REQUIRE_EQ_INT(udb_ina228_init(&dev, bus, 0x40, &config), UDB_INA228_ERR_I2C);
    chip->forced_error = UDB_I2C_ERR_NACK;
    T_REQUIRE_EQ_INT(udb_ina228_init(&dev, bus, 0x40, &config), UDB_INA228_ERR_NACK);
    chip->forced_error = 99;
    T_REQUIRE_EQ_INT(udb_ina228_init(&dev, bus, 0x40, &config), UDB_INA228_ERR_I2C);
    chip->forced_error = 0;

    T_REQUIRE_EQ_INT(udb_ina228_init(&dev, bus, 0x40, &config), UDB_INA228_OK);
    T_REQUIRE(dev.initialized);
}

static void test_ina228_adc_config_encoding(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x40, FAKE_I2C_DEV_INA228);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    udb_ina228_config_t config;
    T_REQUIRE_EQ_INT(udb_ina228_default_config(&config, 10000u, 5000u), UDB_INA228_OK);
    config.mode = UDB_INA228_MODE_CONTINUOUS_ALL;           /* 1111 << 12 = 0xF000 */
    config.bus_conversion_time = UDB_INA228_CONV_50US;      /* 000 << 9 */
    config.shunt_conversion_time = UDB_INA228_CONV_4120US;  /* 111 << 6 = 0x01C0 */
    config.temp_conversion_time = UDB_INA228_CONV_280US;    /* 011 << 3 = 0x0018 */
    config.averaging = UDB_INA228_AVG_1024;                 /* 111 */
    /* ADC_CONFIG = 0xF000 | 0x01C0 | 0x0018 | 0x0007 = 0xF1DF. */
    udb_ina228_t dev;
    T_REQUIRE_EQ_INT(udb_ina228_init(&dev, bus, 0x40, &config), UDB_INA228_OK);
    T_REQUIRE_EQ_INT(dev.adc_config, 0xF1DF);
    T_REQUIRE_EQ_INT(dev.config, 0x0000);
    T_REQUIRE_EQ_INT(dev.shunt_cal, 1311);
    T_REQUIRE_EQ_INT(fake_i2c_get_ina228_reg(chip, 0x01u), 0xF1DF);
    T_REQUIRE_EQ_INT(fake.log_count, 7);
    T_REQUIRE_TXN(&fake, 5, 0x40, false, "01 F1 DF");
    T_REQUIRE_TXN(&fake, 6, 0x40, false, "02 05 1F");
}

static void test_ina228_read_bus_voltage(void) {
    fake_i2c_t fake;
    fake_i2c_device_t *chip = NULL;
    udb_ina228_t dev;
    T_REQUIRE(ina228_prepare(&fake, &chip, &dev, 0x40, 10000u, 5000u));
    fake_i2c_reset_log(&fake);

    uint32_t mv = 0;
    fake_i2c_set_ina228_reg(chip, UDB_INA228_REG_VBUS, ina228_raw20(245760));
    T_REQUIRE_EQ_INT(udb_ina228_read_bus_voltage_mv(&dev, &mv), UDB_INA228_OK);
    T_REQUIRE_EQ_INT(mv, 48000);
    T_REQUIRE_EQ_INT(fake.log_count, 2);
    T_REQUIRE_TXN(&fake, 0, 0x40, false, "05");
    T_REQUIRE_TXN(&fake, 1, 0x40, true, "3C 00 00");

    static const struct {
        int32_t code;
        uint32_t expected_mv;
    } cases[] = {
        {435200, 85000},  /* 85 V */
        {0, 0},
        {1, 0},          /* 0.1953 mV -> 0 */
        {3, 1},          /* 0.5859 mV -> 1 */
        {8, 2},          /* 1.5625 mV -> 2 */
        {1048575, 204800} /* full 20-bit code: 204,799.8 mV */
    };
    for (size_t i = 0; i < sizeof(cases) / sizeof(cases[0]); i++) {
        fake_i2c_set_ina228_reg(chip, UDB_INA228_REG_VBUS, ina228_raw20(cases[i].code));
        T_REQUIRE_EQ_INT(udb_ina228_read_bus_voltage_mv(&dev, &mv), UDB_INA228_OK);
        T_REQUIRE_EQ_INT(mv, cases[i].expected_mv);
    }
}

static void test_ina228_read_shunt_voltage_range0(void) {
    fake_i2c_t fake;
    fake_i2c_device_t *chip = NULL;
    udb_ina228_t dev;
    T_REQUIRE(ina228_prepare(&fake, &chip, &dev, 0x40, 10000u, 5000u));
    fake_i2c_reset_log(&fake);

    int32_t uv = 0;
    fake_i2c_set_ina228_reg(chip, UDB_INA228_REG_VSHUNT, ina228_raw20(400));
    T_REQUIRE_EQ_INT(udb_ina228_read_shunt_voltage_uv(&dev, &uv), UDB_INA228_OK);
    T_REQUIRE_EQ_INT(uv, 125);
    T_REQUIRE_EQ_INT(fake.log_count, 2);
    T_REQUIRE_TXN(&fake, 0, 0x40, false, "04");
    T_REQUIRE_TXN(&fake, 1, 0x40, true, "00 19 00");

    static const struct {
        int32_t code;
        int32_t expected_uv;
    } cases[] = {
        {400, 125},      /* 400 * 312.5 nV = 125 uV */
        {-400, -125},
        {0, 0},
        {1, 0},          /* 0.3125 uV -> 0 */
        {3, 1},          /* 0.9375 uV -> 1 */
        {-3, -1},
        {8, 3},          /* 2.5 uV -> 3 (half away from zero) */
        {-8, -3},
        {24, 8},         /* 7.5 uV -> 8 */
        {-24, -8},
        {524287, 163840},  /* +full scale 163.84 mV */
        {-524288, -163840} /* -full scale */
    };
    for (size_t i = 0; i < sizeof(cases) / sizeof(cases[0]); i++) {
        fake_i2c_set_ina228_reg(chip, UDB_INA228_REG_VSHUNT, ina228_raw20(cases[i].code));
        T_REQUIRE_EQ_INT(udb_ina228_read_shunt_voltage_uv(&dev, &uv), UDB_INA228_OK);
        T_REQUIRE_EQ_INT(uv, cases[i].expected_uv);
    }
}

static void test_ina228_read_shunt_voltage_range1(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x40, FAKE_I2C_DEV_INA228);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    udb_ina228_config_t config;
    T_REQUIRE_EQ_INT(udb_ina228_default_config(&config, 10000u, 4000u), UDB_INA228_OK);
    config.adc_range = UDB_INA228_ADC_RANGE_40_96MV;
    udb_ina228_t dev;
    T_REQUIRE_EQ_INT(udb_ina228_init(&dev, bus, 0x40, &config), UDB_INA228_OK);
    fake_i2c_reset_log(&fake);

    static const struct {
        int32_t code;
        int32_t expected_uv;
    } cases[] = {
        {400, 31},       /* 400 * 78.125 nV = 31.25 uV -> 31 */
        {-400, -31},
        {3, 0},          /* 0.234375 uV -> 0 */
        {8, 1},          /* 0.625 uV -> 1 */
        {-8, -1},
        {24, 2},         /* 1.875 uV -> 2 */
        {32, 3},         /* 2.5 uV -> 3 */
        {524287, 40960},   /* +40.96 mV */
        {-524288, -40960}  /* -40.96 mV */
    };
    int32_t uv = 0;
    for (size_t i = 0; i < sizeof(cases) / sizeof(cases[0]); i++) {
        fake_i2c_set_ina228_reg(chip, UDB_INA228_REG_VSHUNT, ina228_raw20(cases[i].code));
        T_REQUIRE_EQ_INT(udb_ina228_read_shunt_voltage_uv(&dev, &uv), UDB_INA228_OK);
        T_REQUIRE_EQ_INT(uv, cases[i].expected_uv);
    }
}

static void test_ina228_read_current_scaling(void) {
    fake_i2c_t fake;
    fake_i2c_device_t *chip = NULL;
    udb_ina228_t dev;
    T_REQUIRE(ina228_prepare(&fake, &chip, &dev, 0x40, 10000u, 5000u));
    T_REQUIRE_EQ_INT(dev.current_lsb_ua, 10);
    fake_i2c_reset_log(&fake);

    int32_t ma = 0;
    fake_i2c_set_ina228_reg(chip, UDB_INA228_REG_CURRENT, ina228_raw20(500000));
    T_REQUIRE_EQ_INT(udb_ina228_read_current_ma(&dev, &ma), UDB_INA228_OK);
    T_REQUIRE_EQ_INT(ma, 5000);
    T_REQUIRE_EQ_INT(fake.log_count, 2);
    T_REQUIRE_TXN(&fake, 0, 0x40, false, "07");
    T_REQUIRE_TXN(&fake, 1, 0x40, true, "7A 12 00");

    static const struct {
        int32_t code;
        int32_t expected_ma;
    } cases[] = {
        {500000, 5000},   /* 500000 * 10 uA = 5 A */
        {-500000, -5000},
        {0, 0},
        {125, 1},         /* 1.25 mA -> 1 */
        {150, 2},         /* 1.5 mA -> 2 (half away from zero) */
        {-150, -2},
        {524287, 5243},   /* 5,242,870 uA -> 5243 mA */
        {-524288, -5243}
    };
    for (size_t i = 0; i < sizeof(cases) / sizeof(cases[0]); i++) {
        fake_i2c_set_ina228_reg(chip, UDB_INA228_REG_CURRENT, ina228_raw20(cases[i].code));
        T_REQUIRE_EQ_INT(udb_ina228_read_current_ma(&dev, &ma), UDB_INA228_OK);
        T_REQUIRE_EQ_INT(ma, cases[i].expected_ma);
    }
}

static void test_ina228_read_current_low_range(void) {
    fake_i2c_t fake;
    fake_i2c_device_t *chip = NULL;
    udb_ina228_t dev;
    T_REQUIRE(ina228_prepare(&fake, &chip, &dev, 0x4F, 1000000u, 50u));
    T_REQUIRE_EQ_INT(dev.current_lsb_ua, 1);
    fake_i2c_reset_log(&fake);

    static const struct {
        int32_t code;
        int32_t expected_ma;
    } cases[] = {
        {50000, 50},      /* 50 mA at 1 uA/LSB */
        {-12345, -12},    /* 12.345 mA -> 12 */
        {500, 1},         /* 0.5 mA -> 1 (half away from zero) */
        {-500, -1},
        {0, 0}
    };
    int32_t ma = 0;
    for (size_t i = 0; i < sizeof(cases) / sizeof(cases[0]); i++) {
        fake_i2c_set_ina228_reg(chip, UDB_INA228_REG_CURRENT, ina228_raw20(cases[i].code));
        T_REQUIRE_EQ_INT(udb_ina228_read_current_ma(&dev, &ma), UDB_INA228_OK);
        T_REQUIRE_EQ_INT(ma, cases[i].expected_ma);
    }
    T_REQUIRE_TXN(&fake, 0, 0x4F, false, "07");
}

static void test_ina228_read_power_scaling(void) {
    fake_i2c_t fake;
    fake_i2c_device_t *chip = NULL;
    udb_ina228_t dev;
    T_REQUIRE(ina228_prepare(&fake, &chip, &dev, 0x40, 10000u, 5000u));
    T_REQUIRE_EQ_INT(dev.current_lsb_ua, 10);
    fake_i2c_reset_log(&fake);

    uint32_t mw = 0;
    fake_i2c_set_ina228_reg(chip, UDB_INA228_REG_POWER, 1000000u);
    T_REQUIRE_EQ_INT(udb_ina228_read_power_mw(&dev, &mw), UDB_INA228_OK);
    T_REQUIRE_EQ_INT(mw, 32000);
    T_REQUIRE_EQ_INT(fake.log_count, 2);
    T_REQUIRE_TXN(&fake, 0, 0x40, false, "08");
    T_REQUIRE_TXN(&fake, 1, 0x40, true, "0F 42 40");

    static const struct {
        uint32_t raw;
        uint32_t expected_mw;
    } cases[] = {
        {0, 0},
        {1, 0},            /* 0.032 mW -> 0 */
        {15, 0},           /* 0.48 mW -> 0 */
        {16, 1},           /* 0.512 mW -> 1 */
        {0xFFFFFFu, 536871} /* unsigned 24-bit maximum */
    };
    for (size_t i = 0; i < sizeof(cases) / sizeof(cases[0]); i++) {
        fake_i2c_set_ina228_reg(chip, UDB_INA228_REG_POWER, cases[i].raw);
        T_REQUIRE_EQ_INT(udb_ina228_read_power_mw(&dev, &mw), UDB_INA228_OK);
        T_REQUIRE_EQ_INT(mw, cases[i].expected_mw);
    }
}

static void test_ina228_read_power_low_range(void) {
    fake_i2c_t fake;
    fake_i2c_device_t *chip = NULL;
    udb_ina228_t dev;
    T_REQUIRE(ina228_prepare(&fake, &chip, &dev, 0x4F, 1000000u, 50u));
    T_REQUIRE_EQ_INT(dev.current_lsb_ua, 1);

    static const struct {
        uint32_t raw;
        uint32_t expected_mw;
    } cases[] = {
        {1000000u, 3200}, /* power LSB = 3.2 uW per uA */
        {15625u, 50},
        {16u, 0},         /* 0.0512 mW -> 0 */
        {0xFFFFFFu, 53687}
    };
    uint32_t mw = 0;
    for (size_t i = 0; i < sizeof(cases) / sizeof(cases[0]); i++) {
        fake_i2c_set_ina228_reg(chip, UDB_INA228_REG_POWER, cases[i].raw);
        T_REQUIRE_EQ_INT(udb_ina228_read_power_mw(&dev, &mw), UDB_INA228_OK);
        T_REQUIRE_EQ_INT(mw, cases[i].expected_mw);
    }
}

static void test_ina228_read_die_temperature(void) {
    fake_i2c_t fake;
    fake_i2c_device_t *chip = NULL;
    udb_ina228_t dev;
    T_REQUIRE(ina228_prepare(&fake, &chip, &dev, 0x40, 10000u, 5000u));
    fake_i2c_reset_log(&fake);

    int32_t mc = 0;
    fake_i2c_set_ina228_reg(chip, UDB_INA228_REG_DIETEMP, 4000u);
    T_REQUIRE_EQ_INT(udb_ina228_read_die_temperature_mc(&dev, &mc), UDB_INA228_OK);
    T_REQUIRE_EQ_INT(mc, 31250);
    T_REQUIRE_EQ_INT(fake.log_count, 2);
    T_REQUIRE_TXN(&fake, 0, 0x40, false, "06");
    T_REQUIRE_TXN(&fake, 1, 0x40, true, "0F A0");

    static const struct {
        uint16_t raw;
        int32_t expected_mc;
    } cases[] = {
        {0x0000u, 0},
        {0x0FA0u, 31250},   /* 4000 * 7.8125 m degC = 31.25 degC */
        {0xF060u, -31250},  /* -4000 */
        {0x0001u, 8},       /* 7.8125 -> 8 (half away from zero) */
        {0xFFFFu, -8},
        {0x7FFFu, 255992},  /* +255.992 degC */
        {0x8000u, -256000}  /* -256 degC */
    };
    for (size_t i = 0; i < sizeof(cases) / sizeof(cases[0]); i++) {
        fake_i2c_set_ina228_reg(chip, UDB_INA228_REG_DIETEMP, cases[i].raw);
        T_REQUIRE_EQ_INT(udb_ina228_read_die_temperature_mc(&dev, &mc), UDB_INA228_OK);
        T_REQUIRE_EQ_INT(mc, cases[i].expected_mc);
    }
}

static void test_ina228_read_energy(void) {
    fake_i2c_t fake;
    fake_i2c_device_t *chip = NULL;
    udb_ina228_t dev;
    T_REQUIRE(ina228_prepare(&fake, &chip, &dev, 0x40, 10000u, 5000u));
    T_REQUIRE_EQ_INT(dev.current_lsb_ua, 10);
    fake_i2c_reset_log(&fake);

    uint64_t uj = 0;
    fake_i2c_set_ina228_reg(chip, UDB_INA228_REG_ENERGY, 1000000000ull);
    T_REQUIRE_EQ_INT(udb_ina228_read_energy_uj(&dev, &uj), UDB_INA228_OK);
    T_REQUIRE_EQ_INT(uj, 512000000000LL);
    T_REQUIRE_EQ_INT(fake.log_count, 2);
    T_REQUIRE_TXN(&fake, 0, 0x40, false, "09");
    T_REQUIRE_TXN(&fake, 1, 0x40, true, "00 3B 9A CA 00");

    static const struct {
        uint64_t raw;
        uint64_t expected_uj;
    } cases[] = {
        {0, 0},
        {1, 512},                    /* 51.2 uJ x 10 uA -> 512 uJ */
        {2, 1024},
        {3, 1536},
        {0xFFFFFFFFFFull, 562949953420800LL} /* unsigned 40-bit maximum */
    };
    for (size_t i = 0; i < sizeof(cases) / sizeof(cases[0]); i++) {
        fake_i2c_set_ina228_reg(chip, UDB_INA228_REG_ENERGY, cases[i].raw);
        T_REQUIRE_EQ_INT(udb_ina228_read_energy_uj(&dev, &uj), UDB_INA228_OK);
        T_REQUIRE_EQ_INT(uj, cases[i].expected_uj);
    }
}

static void test_ina228_read_charge(void) {
    fake_i2c_t fake;
    fake_i2c_device_t *chip = NULL;
    udb_ina228_t dev;
    T_REQUIRE(ina228_prepare(&fake, &chip, &dev, 0x40, 10000u, 5000u));
    T_REQUIRE_EQ_INT(dev.current_lsb_ua, 10);
    fake_i2c_reset_log(&fake);

    int64_t uc = 0;
    fake_i2c_set_ina228_reg(chip, UDB_INA228_REG_CHARGE, ina228_raw40(123456789LL));
    T_REQUIRE_EQ_INT(udb_ina228_read_charge_uc(&dev, &uc), UDB_INA228_OK);
    T_REQUIRE_EQ_INT(uc, 1234567890LL);
    T_REQUIRE_EQ_INT(fake.log_count, 2);
    T_REQUIRE_TXN(&fake, 0, 0x40, false, "0A");
    T_REQUIRE_TXN(&fake, 1, 0x40, true, "00 07 5B CD 15");

    static const struct {
        int64_t raw;
        int64_t expected_uc;
    } cases[] = {
        {0, 0},
        {-1, -10},                        /* signed 40-bit -1 x 10 uA */
        {-123456789LL, -1234567890LL},
        {-549755813888LL, -5497558138880LL}, /* -2^39, signed 40-bit minimum */
        {549755813887LL, 5497558138870LL}    /* +2^39-1, maximum */
    };
    for (size_t i = 0; i < sizeof(cases) / sizeof(cases[0]); i++) {
        fake_i2c_set_ina228_reg(chip, UDB_INA228_REG_CHARGE, ina228_raw40(cases[i].raw));
        T_REQUIRE_EQ_INT(udb_ina228_read_charge_uc(&dev, &uc), UDB_INA228_OK);
        T_REQUIRE_EQ_INT(uc, cases[i].expected_uc);
    }
}

static void test_ina228_reserved_low_nibble_ignored(void) {
    fake_i2c_t fake;
    fake_i2c_device_t *chip = NULL;
    udb_ina228_t dev;
    T_REQUIRE(ina228_prepare(&fake, &chip, &dev, 0x40, 10000u, 5000u));

    /* Bits 3:0 are reserved; a driver that did not right-shift by 4 (or that
     * treated the 24-bit raw value as the 20-bit result) would fail here. */
    fake_i2c_set_ina228_reg(chip, UDB_INA228_REG_VSHUNT,
                            ina228_raw20_with_reserved_bits(400));
    fake_i2c_set_ina228_reg(chip, UDB_INA228_REG_VBUS,
                            ina228_raw20_with_reserved_bits(245760));
    fake_i2c_set_ina228_reg(chip, UDB_INA228_REG_CURRENT,
                            ina228_raw20_with_reserved_bits(150));
    fake_i2c_set_ina228_reg(chip, UDB_INA228_REG_VSHUNT,
                            ina228_raw20_with_reserved_bits(400));
    fake_i2c_set_ina228_reg(chip, UDB_INA228_REG_POWER, 1000000u);

    int32_t uv = 0;
    int32_t ma = 0;
    uint32_t mv = 0;
    uint32_t mw = 0;
    T_REQUIRE_EQ_INT(udb_ina228_read_shunt_voltage_uv(&dev, &uv), UDB_INA228_OK);
    T_REQUIRE_EQ_INT(uv, 125);
    T_REQUIRE_EQ_INT(udb_ina228_read_bus_voltage_mv(&dev, &mv), UDB_INA228_OK);
    T_REQUIRE_EQ_INT(mv, 48000);
    T_REQUIRE_EQ_INT(udb_ina228_read_current_ma(&dev, &ma), UDB_INA228_OK);
    T_REQUIRE_EQ_INT(ma, 2); /* 150 * 10 uA = 1.5 mA -> 2 */
    T_REQUIRE_EQ_INT(udb_ina228_read_power_mw(&dev, &mw), UDB_INA228_OK);
    T_REQUIRE_EQ_INT(mw, 32000);

    /* Negative 20-bit code with reserved bits set: -400 -> -125 uV. */
    fake_i2c_set_ina228_reg(chip, UDB_INA228_REG_VSHUNT,
                            ina228_raw20_with_reserved_bits(-400));
    T_REQUIRE_EQ_INT(udb_ina228_read_shunt_voltage_uv(&dev, &uv), UDB_INA228_OK);
    T_REQUIRE_EQ_INT(uv, -125);
    fake_i2c_set_ina228_reg(chip, UDB_INA228_REG_CURRENT,
                            ina228_raw20_with_reserved_bits(-150));
    T_REQUIRE_EQ_INT(udb_ina228_read_current_ma(&dev, &ma), UDB_INA228_OK);
    T_REQUIRE_EQ_INT(ma, -2);
}

static void test_ina228_read_error_paths(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    fake_i2c_device_t *chip = fake_i2c_attach(&fake, 0x40, FAKE_I2C_DEV_INA228);
    T_REQUIRE(chip != NULL);
    const udb_i2c_bus_t *bus = fake_i2c_interface(&fake);
    udb_ina228_config_t config;
    T_REQUIRE_EQ_INT(udb_ina228_default_config(&config, 10000u, 5000u), UDB_INA228_OK);
    udb_ina228_t dev;
    memset(&dev, 0, sizeof(dev));

    int32_t uv = 0;
    uint32_t mv = 0;
    int32_t ma = 0;
    uint32_t mw = 0;
    int32_t mc = 0;
    uint64_t uj = 0;
    int64_t uc = 0;
    uint16_t id = 0;

    /* Not initialized: rejected before touching the bus. */
    T_REQUIRE_EQ_INT(udb_ina228_read_shunt_voltage_uv(&dev, &uv), UDB_INA228_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_ina228_read_bus_voltage_mv(&dev, &mv), UDB_INA228_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_ina228_read_current_ma(&dev, &ma), UDB_INA228_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_ina228_read_power_mw(&dev, &mw), UDB_INA228_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_ina228_read_die_temperature_mc(&dev, &mc), UDB_INA228_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_ina228_read_energy_uj(&dev, &uj), UDB_INA228_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_ina228_read_charge_uc(&dev, &uc), UDB_INA228_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_ina228_read_manufacturer_id(&dev, &id), UDB_INA228_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_ina228_read_device_id(&dev, &id), UDB_INA228_ERR_ARG);
    T_REQUIRE_EQ_INT(fake.write_calls, 0);
    T_REQUIRE_EQ_INT(fake.read_calls, 0);

    T_REQUIRE_EQ_INT(udb_ina228_init(&dev, bus, 0x40, &config), UDB_INA228_OK);

    /* NULL outputs are rejected before touching the bus. */
    T_REQUIRE_EQ_INT(udb_ina228_read_shunt_voltage_uv(&dev, NULL), UDB_INA228_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_ina228_read_bus_voltage_mv(&dev, NULL), UDB_INA228_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_ina228_read_current_ma(&dev, NULL), UDB_INA228_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_ina228_read_power_mw(&dev, NULL), UDB_INA228_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_ina228_read_die_temperature_mc(&dev, NULL), UDB_INA228_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_ina228_read_energy_uj(&dev, NULL), UDB_INA228_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_ina228_read_charge_uc(&dev, NULL), UDB_INA228_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_ina228_read_manufacturer_id(&dev, NULL), UDB_INA228_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_ina228_read_device_id(&dev, NULL), UDB_INA228_ERR_ARG);

    chip->nack_read = true;
    T_REQUIRE_EQ_INT(udb_ina228_read_shunt_voltage_uv(&dev, &uv), UDB_INA228_ERR_NACK);
    T_REQUIRE_EQ_INT(udb_ina228_read_bus_voltage_mv(&dev, &mv), UDB_INA228_ERR_NACK);
    T_REQUIRE_EQ_INT(udb_ina228_read_current_ma(&dev, &ma), UDB_INA228_ERR_NACK);
    T_REQUIRE_EQ_INT(udb_ina228_read_power_mw(&dev, &mw), UDB_INA228_ERR_NACK);
    T_REQUIRE_EQ_INT(udb_ina228_read_die_temperature_mc(&dev, &mc), UDB_INA228_ERR_NACK);
    T_REQUIRE_EQ_INT(udb_ina228_read_energy_uj(&dev, &uj), UDB_INA228_ERR_NACK);
    T_REQUIRE_EQ_INT(udb_ina228_read_charge_uc(&dev, &uc), UDB_INA228_ERR_NACK);
    T_REQUIRE_EQ_INT(udb_ina228_read_manufacturer_id(&dev, &id), UDB_INA228_ERR_NACK);
    T_REQUIRE_EQ_INT(udb_ina228_read_device_id(&dev, &id), UDB_INA228_ERR_NACK);
    chip->nack_read = false;

    chip->forced_error = UDB_I2C_ERR_TIMEOUT;
    T_REQUIRE_EQ_INT(udb_ina228_read_bus_voltage_mv(&dev, &mv), UDB_INA228_ERR_I2C);
    T_REQUIRE_EQ_INT(udb_ina228_read_energy_uj(&dev, &uj), UDB_INA228_ERR_I2C);
    chip->forced_error = UDB_I2C_ERR_BUS;
    T_REQUIRE_EQ_INT(udb_ina228_read_current_ma(&dev, &ma), UDB_INA228_ERR_I2C);
    chip->forced_error = UDB_I2C_ERR_NACK;
    T_REQUIRE_EQ_INT(udb_ina228_read_power_mw(&dev, &mw), UDB_INA228_ERR_NACK);
    chip->forced_error = 99;
    T_REQUIRE_EQ_INT(udb_ina228_read_shunt_voltage_uv(&dev, &uv), UDB_INA228_ERR_I2C);
    chip->forced_error = 0;

    /* NACK the pointer write of a measurement read. */
    chip->fail_write_number = chip->write_attempts + 1u;
    T_REQUIRE_EQ_INT(udb_ina228_read_bus_voltage_mv(&dev, &mv), UDB_INA228_ERR_NACK);
    chip->fail_write_number = 0;

    /* Pointer write succeeds, data read is NACKed. */
    chip->fail_read_number = chip->read_attempts + 1u;
    T_REQUIRE_EQ_INT(udb_ina228_read_current_ma(&dev, &ma), UDB_INA228_ERR_NACK);
    chip->fail_read_number = 0;

    /* Error injection removed: normal reads work again. */
    fake_i2c_set_ina228_reg(chip, UDB_INA228_REG_VBUS, ina228_raw20(245760));
    T_REQUIRE_EQ_INT(udb_ina228_read_bus_voltage_mv(&dev, &mv), UDB_INA228_OK);
    T_REQUIRE_EQ_INT(mv, 48000);
    fake_i2c_set_ina228_reg(chip, UDB_INA228_REG_CURRENT, ina228_raw20(500000));
    T_REQUIRE_EQ_INT(udb_ina228_read_current_ma(&dev, &ma), UDB_INA228_OK);
    T_REQUIRE_EQ_INT(ma, 5000);
    T_REQUIRE_EQ_INT(udb_ina228_read_energy_uj(&dev, &uj), UDB_INA228_OK);
    T_REQUIRE_EQ_INT(uj, 0);
    T_REQUIRE_EQ_INT(udb_ina228_read_charge_uc(&dev, &uc), UDB_INA228_OK);
    T_REQUIRE_EQ_INT(uc, 0);
    T_REQUIRE_EQ_INT(udb_ina228_read_manufacturer_id(&dev, &id), UDB_INA228_OK);
    T_REQUIRE_EQ_INT(id, 0x5449);
    T_REQUIRE_EQ_INT(udb_ina228_read_device_id(&dev, &id), UDB_INA228_OK);
    T_REQUIRE_EQ_INT(id, 0x2281);
}

/* -------------------------------------------------------------------------- */
/* udb_board tests                                                            */
/* -------------------------------------------------------------------------- */

static void test_board_init_all_devices(void) {
    fake_i2c_t fake;
    T_REQUIRE(board_attach_defaults(&fake));
    udb_board_config_t config = board_default_config(&fake);
    udb_board_t board;
    T_REQUIRE_EQ_INT(udb_board_init(&board, &config), UDB_BOARD_OK);
    T_REQUIRE(board.initialized);
    T_REQUIRE_EQ_INT(board.ready_mask, UDB_BOARD_OPTIONAL_ALL);
    for (int role = 0; role < (int)UDB_BOARD_ROLE_COUNT; role++) {
        T_REQUIRE_EQ_INT(board.dev_status[role], UDB_BOARD_OK);
    }
    T_REQUIRE_EQ_INT(board.ctrl_port, UDB_MCP23017_PORT_A);
    T_REQUIRE_EQ_INT(board.ctrl_iodir, 0xFF);
    T_REQUIRE_EQ_INT(board.ctrl_olat, 0x00);

    /* Per-role driver configuration is derived from the caller's specs. */
    T_REQUIRE_EQ_INT(board.target.current_lsb_ua, 92);
    T_REQUIRE_EQ_INT(board.target.calibration, 5565);
    T_REQUIRE_EQ_INT(board.input.current_lsb_ua, 92);
    T_REQUIRE_EQ_INT(board.ext_high.current_lsb_ua, 10);
    T_REQUIRE_EQ_INT(board.ext_high.shunt_cal, 1311);
    T_REQUIRE_EQ_INT(board.ext_high.adc_range, UDB_INA228_ADC_RANGE_163_84MV);
    T_REQUIRE_EQ_INT(board.ext_high.config, 0x0000);
    T_REQUIRE_EQ_INT(board.ext_low.current_lsb_ua, 1);
    T_REQUIRE_EQ_INT(board.ext_low.shunt_cal, 13107);
    T_REQUIRE_EQ_INT(board.ctrl.addr7, BOARD_CTRL_ADDR);
    T_REQUIRE_EQ_INT(board.ctrl.initialized, true);

    fake_i2c_device_t *target = fake_i2c_find(&fake, BOARD_TARGET_ADDR);
    fake_i2c_device_t *input = fake_i2c_find(&fake, BOARD_INPUT_ADDR);
    fake_i2c_device_t *ext_high = fake_i2c_find(&fake, BOARD_EXT_HIGH_ADDR);
    fake_i2c_device_t *ext_low = fake_i2c_find(&fake, BOARD_EXT_LOW_ADDR);
    fake_i2c_device_t *mcp = fake_i2c_find(&fake, BOARD_CTRL_ADDR);
    T_REQUIRE(target != NULL && input != NULL && ext_high != NULL && ext_low != NULL &&
              mcp != NULL);
    T_REQUIRE_EQ_INT(fake_i2c_get_reg16(target, 0x00), 0x4527);
    T_REQUIRE_EQ_INT(fake_i2c_get_reg16(target, 0x05), 5565);
    T_REQUIRE_EQ_INT(fake_i2c_get_reg16(input, 0x00), 0x4527);
    T_REQUIRE_EQ_INT(fake_i2c_get_reg16(input, 0x05), 5565);
    T_REQUIRE_EQ_INT(fake_i2c_get_ina228_reg(ext_high, 0x00), 0x0000);
    T_REQUIRE_EQ_INT(fake_i2c_get_ina228_reg(ext_high, 0x01), 0xBB6A);
    T_REQUIRE_EQ_INT(fake_i2c_get_ina228_reg(ext_high, 0x02), 1311);
    T_REQUIRE_EQ_INT(fake_i2c_get_ina228_reg(ext_low, 0x01), 0xBB6A);
    T_REQUIRE_EQ_INT(fake_i2c_get_ina228_reg(ext_low, 0x02), 13107);
    T_REQUIRE_EQ_INT(mcp->regs8[UDB_MCP23017_REG_IOCON_A], 0x00);
    T_REQUIRE_EQ_INT(mcp->regs8[UDB_MCP23017_REG_IODIR_A], 0xFF);
    T_REQUIRE_EQ_INT(mcp->regs8[UDB_MCP23017_REG_IODIR_B], 0xFF);
    T_REQUIRE_EQ_INT(mcp->regs8[UDB_MCP23017_REG_GPPU_A], 0x00);
    T_REQUIRE_EQ_INT(mcp->regs8[UDB_MCP23017_REG_GPPU_B], 0x00);
    T_REQUIRE_EQ_INT(mcp->regs8[UDB_MCP23017_REG_OLAT_A], 0x00);
    T_REQUIRE_EQ_INT(mcp->regs8[UDB_MCP23017_REG_OLAT_B], 0x00);
}

static void test_board_init_rejects_bad_config(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake); /* no devices: any bus access would NACK */
    udb_board_config_t config = board_default_config(&fake);
    udb_board_t board;

    T_REQUIRE_EQ_INT(udb_board_init(NULL, &config), UDB_BOARD_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_board_init(&board, NULL), UDB_BOARD_ERR_ARG);
    T_REQUIRE(!board.initialized);
    for (int role = 0; role < (int)UDB_BOARD_ROLE_COUNT; role++) {
        T_REQUIRE_EQ_INT(board.dev_status[role], UDB_BOARD_ERR_STATE);
    }

    config.i2c = NULL;
    T_REQUIRE_EQ_INT(udb_board_init(&board, &config), UDB_BOARD_ERR_ARG);
    config = board_default_config(&fake);
    T_REQUIRE(config.i2c != NULL);
    udb_i2c_bus_t partial = *config.i2c;
    partial.read = NULL;
    config.i2c = &partial;
    T_REQUIRE_EQ_INT(udb_board_init(&board, &config), UDB_BOARD_ERR_ARG);
    config = board_default_config(&fake);
    partial = *config.i2c;
    partial.write = NULL;
    config.i2c = &partial;
    T_REQUIRE_EQ_INT(udb_board_init(&board, &config), UDB_BOARD_ERR_ARG);

    config = board_default_config(&fake);
    config.optional_mask = 0x20u; /* bit outside the five roles */
    T_REQUIRE_EQ_INT(udb_board_init(&board, &config), UDB_BOARD_ERR_ARG);
    config = board_default_config(&fake);
    config.optional_mask = 0xFFu;
    T_REQUIRE_EQ_INT(udb_board_init(&board, &config), UDB_BOARD_ERR_ARG);
    config = board_default_config(&fake);
    config.ctrl_port = (udb_mcp23017_port_t)2;
    T_REQUIRE_EQ_INT(udb_board_init(&board, &config), UDB_BOARD_ERR_ARG);

    T_REQUIRE(!board.initialized);
    T_REQUIRE_EQ_INT(fake.write_calls, 0);
    T_REQUIRE_EQ_INT(fake.read_calls, 0);
    T_REQUIRE_EQ_INT(fake.log_count, 0);
}

/*
 * First required error in role order (target) is returned; the later missing
 * ctrl role is still attempted and recorded. Optional failures are tolerated
 * separately. A failed required role makes the whole board unusable.
 */
static void test_board_init_first_required_error_and_id(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    T_REQUIRE(fake_i2c_attach(&fake, BOARD_TARGET_ADDR, FAKE_I2C_DEV_RAW) != NULL);
    T_REQUIRE(fake_i2c_attach(&fake, BOARD_INPUT_ADDR, FAKE_I2C_DEV_RAW) != NULL);
    T_REQUIRE(fake_i2c_attach(&fake, BOARD_EXT_HIGH_ADDR, FAKE_I2C_DEV_INA228) != NULL);
    T_REQUIRE(fake_i2c_attach(&fake, BOARD_EXT_LOW_ADDR, FAKE_I2C_DEV_INA228) != NULL);
    /* ctrl device intentionally absent */
    fake_i2c_device_t *target = fake_i2c_find(&fake, BOARD_TARGET_ADDR);
    fake_i2c_set_reg16(target, UDB_INA226_REG_MANUFACTURER_ID, 0x1234u);

    udb_board_config_t config = board_default_config(&fake);
    udb_board_t board;
    T_REQUIRE_EQ_INT(udb_board_init(&board, &config), UDB_BOARD_ERR_ID);
    T_REQUIRE(!board.initialized);
    T_REQUIRE_EQ_INT(board.dev_status[UDB_BOARD_ROLE_TARGET], UDB_BOARD_ERR_ID);
    T_REQUIRE_EQ_INT(board.dev_status[UDB_BOARD_ROLE_INPUT], UDB_BOARD_OK);
    T_REQUIRE_EQ_INT(board.dev_status[UDB_BOARD_ROLE_EXT_HIGH], UDB_BOARD_OK);
    T_REQUIRE_EQ_INT(board.dev_status[UDB_BOARD_ROLE_EXT_LOW], UDB_BOARD_OK);
    T_REQUIRE_EQ_INT(board.dev_status[UDB_BOARD_ROLE_CTRL], UDB_BOARD_ERR_NACK);
    T_REQUIRE_EQ_INT(board.ready_mask, 0x0E); /* input, ext high, ext low */

    udb_sample_t out = board_sentinel();
    T_REQUIRE_EQ_INT(udb_board_measure(&board, UDB_CHANNEL_TARGET, UDB_RANGE_HIGH, &out),
                     UDB_BOARD_ERR_STATE);
    T_REQUIRE_EQ_INT(udb_board_measure(&board, UDB_CHANNEL_PD, UDB_RANGE_HIGH, &out),
                     UDB_BOARD_ERR_STATE);
    T_REQUIRE_EQ_INT(udb_board_measure(&board, UDB_CHANNEL_EXT, UDB_RANGE_HIGH, &out),
                     UDB_BOARD_ERR_STATE);
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_config(&board, 0, UDB_DIR_OUT),
                     UDB_BOARD_ERR_STATE);
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_read(&board, 0, &(bool){false}),
                     UDB_BOARD_ERR_STATE);
    T_REQUIRE(board_sentinel_unchanged(&out));
}

static void test_board_init_required_ctrl_failure_and_recovery(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    T_REQUIRE(fake_i2c_attach(&fake, BOARD_TARGET_ADDR, FAKE_I2C_DEV_RAW) != NULL);
    T_REQUIRE(fake_i2c_attach(&fake, BOARD_INPUT_ADDR, FAKE_I2C_DEV_RAW) != NULL);
    T_REQUIRE(fake_i2c_attach(&fake, BOARD_EXT_HIGH_ADDR, FAKE_I2C_DEV_INA228) != NULL);
    T_REQUIRE(fake_i2c_attach(&fake, BOARD_EXT_LOW_ADDR, FAKE_I2C_DEV_INA228) != NULL);
    /* MCP23017 ctrl intentionally absent. */
    udb_board_config_t config = board_default_config(&fake);
    udb_board_t board;
    T_REQUIRE_EQ_INT(udb_board_init(&board, &config), UDB_BOARD_ERR_NACK);
    T_REQUIRE(!board.initialized);
    T_REQUIRE_EQ_INT(board.dev_status[UDB_BOARD_ROLE_CTRL], UDB_BOARD_ERR_NACK);
    T_REQUIRE_EQ_INT(board.dev_status[UDB_BOARD_ROLE_TARGET], UDB_BOARD_OK);
    T_REQUIRE_EQ_INT(board.ready_mask, 0x0F);

    bool value = true;
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_read(&board, 0, &value), UDB_BOARD_ERR_STATE);
    T_REQUIRE_EQ_INT(udb_board_measure(&board, UDB_CHANNEL_TARGET, UDB_RANGE_HIGH,
                                       &(udb_sample_t){0}),
                     UDB_BOARD_ERR_STATE);

    /* Attach the missing expander and re-init all roles. */
    T_REQUIRE(fake_i2c_attach(&fake, BOARD_CTRL_ADDR, FAKE_I2C_DEV_MCP23017) != NULL);
    T_REQUIRE_EQ_INT(udb_board_init(&board, &config), UDB_BOARD_OK);
    T_REQUIRE(board.initialized);
    T_REQUIRE_EQ_INT(board.ready_mask, UDB_BOARD_OPTIONAL_ALL);
    udb_sample_t out = board_sentinel();
    T_REQUIRE_EQ_INT(udb_board_measure(&board, UDB_CHANNEL_TARGET, UDB_RANGE_HIGH, &out),
                     UDB_BOARD_OK);
    T_REQUIRE(board_sample_equals(&out, 0, 0, 0, UDB_RANGE_HIGH));
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_read(&board, 0, &value), UDB_BOARD_OK);
    T_REQUIRE_EQ_INT(value, false);
}

static void test_board_init_optional_ext_low(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    T_REQUIRE(fake_i2c_attach(&fake, BOARD_TARGET_ADDR, FAKE_I2C_DEV_RAW) != NULL);
    T_REQUIRE(fake_i2c_attach(&fake, BOARD_INPUT_ADDR, FAKE_I2C_DEV_RAW) != NULL);
    T_REQUIRE(fake_i2c_attach(&fake, BOARD_EXT_HIGH_ADDR, FAKE_I2C_DEV_INA228) != NULL);
    T_REQUIRE(fake_i2c_attach(&fake, BOARD_CTRL_ADDR, FAKE_I2C_DEV_MCP23017) != NULL);
    /* ext-low INA228 intentionally absent and marked optional. */
    udb_board_config_t config = board_default_config(&fake);
    config.optional_mask = UDB_BOARD_OPTIONAL_EXT_LOW;
    udb_board_t board;
    T_REQUIRE_EQ_INT(udb_board_init(&board, &config), UDB_BOARD_OK);
    T_REQUIRE(board.initialized);
    T_REQUIRE_EQ_INT(board.dev_status[UDB_BOARD_ROLE_EXT_LOW], UDB_BOARD_ERR_NACK);
    T_REQUIRE_EQ_INT(board.ready_mask,
                     UDB_BOARD_OPTIONAL_TARGET | UDB_BOARD_OPTIONAL_INPUT |
                         UDB_BOARD_OPTIONAL_EXT_HIGH | UDB_BOARD_OPTIONAL_CTRL);

    board_set_default_measurements(&fake);
    udb_sample_t out = board_sentinel();
    T_REQUIRE_EQ_INT(udb_board_measure(&board, UDB_CHANNEL_TARGET, UDB_RANGE_HIGH, &out),
                     UDB_BOARD_OK);
    T_REQUIRE(board_sample_equals(&out, 3300, 110, 11500, UDB_RANGE_HIGH));
    out = board_sentinel();
    T_REQUIRE_EQ_INT(udb_board_measure(&board, UDB_CHANNEL_EXT, UDB_RANGE_HIGH, &out),
                     UDB_BOARD_OK);
    T_REQUIRE(board_sample_equals(&out, 48000, 5000, 32000, UDB_RANGE_HIGH));
    out = board_sentinel();
    T_REQUIRE_EQ_INT(udb_board_measure(&board, UDB_CHANNEL_EXT, UDB_RANGE_LOW, &out),
                     UDB_BOARD_ERR_STATE);
    T_REQUIRE(board_sentinel_unchanged(&out));
    bool value = true;
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_read(&board, 0, &value), UDB_BOARD_OK);
    T_REQUIRE_EQ_INT(value, false);
}

static void test_board_init_optional_ctrl(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    T_REQUIRE(fake_i2c_attach(&fake, BOARD_TARGET_ADDR, FAKE_I2C_DEV_RAW) != NULL);
    T_REQUIRE(fake_i2c_attach(&fake, BOARD_INPUT_ADDR, FAKE_I2C_DEV_RAW) != NULL);
    T_REQUIRE(fake_i2c_attach(&fake, BOARD_EXT_HIGH_ADDR, FAKE_I2C_DEV_INA228) != NULL);
    T_REQUIRE(fake_i2c_attach(&fake, BOARD_EXT_LOW_ADDR, FAKE_I2C_DEV_INA228) != NULL);
    /* MCP23017 ctrl intentionally absent and marked optional. */
    udb_board_config_t config = board_default_config(&fake);
    config.optional_mask = UDB_BOARD_OPTIONAL_CTRL;
    udb_board_t board;
    T_REQUIRE_EQ_INT(udb_board_init(&board, &config), UDB_BOARD_OK);
    T_REQUIRE(board.initialized);
    T_REQUIRE_EQ_INT(board.dev_status[UDB_BOARD_ROLE_CTRL], UDB_BOARD_ERR_NACK);
    T_REQUIRE_EQ_INT(board.ready_mask, 0x0F); /* all but ctrl */

    bool value = true;
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_config(&board, 0, UDB_DIR_OUT),
                     UDB_BOARD_ERR_STATE);
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_write(&board, 0, true), UDB_BOARD_ERR_STATE);
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_read(&board, 0, &value), UDB_BOARD_ERR_STATE);
    T_REQUIRE_EQ_INT(value, true); /* unchanged on error */

    board_set_default_measurements(&fake);
    udb_sample_t out = board_sentinel();
    T_REQUIRE_EQ_INT(udb_board_measure(&board, UDB_CHANNEL_EXT, UDB_RANGE_LOW, &out),
                     UDB_BOARD_OK);
    T_REQUIRE(board_sample_equals(&out, 2500, 50, 50, UDB_RANGE_LOW));
}

static void test_board_measure_target_and_pd(void) {
    fake_i2c_t fake;
    udb_board_t board;
    T_REQUIRE(board_prepare_default(&fake, &board));
    board_set_default_measurements(&fake);

    udb_sample_t out = board_sentinel();
    fake_i2c_reset_log(&fake);
    /* Target ignores the range argument and reports HIGH (HAL mock semantics). */
    T_REQUIRE_EQ_INT(udb_board_measure(&board, UDB_CHANNEL_TARGET, UDB_RANGE_LOW, &out),
                     UDB_BOARD_OK);
    T_REQUIRE(board_sample_equals(&out, 3300, 110, 11500, UDB_RANGE_HIGH));
    T_REQUIRE_EQ_INT(fake.log_count, 6);
    T_REQUIRE(log_all_addresses(&fake, BOARD_TARGET_ADDR));

    fake_i2c_reset_log(&fake);
    out = board_sentinel();
    T_REQUIRE_EQ_INT(udb_board_measure(&board, UDB_CHANNEL_PD, UDB_RANGE_HIGH, &out),
                     UDB_BOARD_OK);
    T_REQUIRE(board_sample_equals(&out, 7680, 74, 6900, UDB_RANGE_HIGH));
    T_REQUIRE_EQ_INT(fake.log_count, 6);
    T_REQUIRE(log_all_addresses(&fake, BOARD_INPUT_ADDR));

    /* A second range value must still select the same input INA226 for PD. */
    fake_i2c_reset_log(&fake);
    out = board_sentinel();
    T_REQUIRE_EQ_INT(udb_board_measure(&board, UDB_CHANNEL_PD, UDB_RANGE_LOW, &out),
                     UDB_BOARD_OK);
    T_REQUIRE(board_sample_equals(&out, 7680, 74, 6900, UDB_RANGE_HIGH));
    T_REQUIRE(log_all_addresses(&fake, BOARD_INPUT_ADDR));
}

static void test_board_measure_ext_range_selection(void) {
    fake_i2c_t fake;
    udb_board_t board;
    T_REQUIRE(board_prepare_default(&fake, &board));
    board_set_default_measurements(&fake);

    udb_sample_t out = board_sentinel();
    fake_i2c_reset_log(&fake);
    T_REQUIRE_EQ_INT(udb_board_measure(&board, UDB_CHANNEL_EXT, UDB_RANGE_HIGH, &out),
                     UDB_BOARD_OK);
    T_REQUIRE(board_sample_equals(&out, 48000, 5000, 32000, UDB_RANGE_HIGH));
    T_REQUIRE_EQ_INT(fake.log_count, 6);
    T_REQUIRE(log_all_addresses(&fake, BOARD_EXT_HIGH_ADDR));

    fake_i2c_reset_log(&fake);
    out = board_sentinel();
    T_REQUIRE_EQ_INT(udb_board_measure(&board, UDB_CHANNEL_EXT, UDB_RANGE_LOW, &out),
                     UDB_BOARD_OK);
    T_REQUIRE(board_sample_equals(&out, 2500, 50, 50, UDB_RANGE_LOW));
    T_REQUIRE_EQ_INT(fake.log_count, 6);
    T_REQUIRE(log_all_addresses(&fake, BOARD_EXT_LOW_ADDR));
}

static void test_board_measure_ext_adcrange1(void) {
    fake_i2c_t fake;
    T_REQUIRE(board_attach_defaults(&fake));
    udb_board_config_t config = board_default_config(&fake);
    config.ext_high.max_current_ma = 4000u;
    config.ext_high.adc_range = UDB_INA228_ADC_RANGE_40_96MV;
    udb_board_t board;
    T_REQUIRE_EQ_INT(udb_board_init(&board, &config), UDB_BOARD_OK);
    T_REQUIRE(board.ext_high.adc_range == UDB_INA228_ADC_RANGE_40_96MV);
    T_REQUIRE_EQ_INT(board.ext_high.current_lsb_ua, 8);
    T_REQUIRE_EQ_INT(board.ext_high.shunt_cal, 4196);
    T_REQUIRE_EQ_INT(board.ext_high.config, 0x0010);

    board_set_ina228(&fake, BOARD_EXT_HIGH_ADDR, 245760, 500000, 1000000u);
    udb_sample_t out = board_sentinel();
    T_REQUIRE_EQ_INT(udb_board_measure(&board, UDB_CHANNEL_EXT, UDB_RANGE_HIGH, &out),
                     UDB_BOARD_OK);
    /* 500000 * 8 uA = 4000 mA; power raw 1e6 * 3.2 * 8 uA = 25.6 W. */
    T_REQUIRE(board_sample_equals(&out, 48000, 4000, 25600, UDB_RANGE_HIGH));
}

static void test_board_measure_negative_current(void) {
    fake_i2c_t fake;
    udb_board_t board;
    T_REQUIRE(board_prepare_default(&fake, &board));
    board_set_default_measurements(&fake);
    udb_sample_t out = board_sentinel();

    /* INA226 target: -1200 * 92 uA = -110.4 mA -> -110 mA. */
    board_set_ina226(&fake, BOARD_TARGET_ADDR, 2640u, 0xFB50u, 5000u);
    T_REQUIRE_EQ_INT(udb_board_measure(&board, UDB_CHANNEL_TARGET, UDB_RANGE_HIGH, &out),
                     UDB_BOARD_ERR_RANGE);
    T_REQUIRE(board_sentinel_unchanged(&out));

    /* INA226 input/PD: negative current is rejected the same way. */
    board_set_ina226(&fake, BOARD_INPUT_ADDR, 6144u, 0xFB50u, 3000u);
    T_REQUIRE_EQ_INT(udb_board_measure(&board, UDB_CHANNEL_PD, UDB_RANGE_HIGH, &out),
                     UDB_BOARD_ERR_RANGE);
    T_REQUIRE(board_sentinel_unchanged(&out));

    /* INA228 ext high: -500000 * 10 uA = -5000 mA. */
    board_set_ina228(&fake, BOARD_EXT_HIGH_ADDR, 245760, -500000, 1000000u);
    T_REQUIRE_EQ_INT(udb_board_measure(&board, UDB_CHANNEL_EXT, UDB_RANGE_HIGH, &out),
                     UDB_BOARD_ERR_RANGE);
    T_REQUIRE(board_sentinel_unchanged(&out));

    /* INA228 ext low: -1000 * 1 uA = -1 mA. */
    board_set_ina228(&fake, BOARD_EXT_LOW_ADDR, 12800, -1000, 15625u);
    T_REQUIRE_EQ_INT(udb_board_measure(&board, UDB_CHANNEL_EXT, UDB_RANGE_LOW, &out),
                     UDB_BOARD_ERR_RANGE);
    T_REQUIRE(board_sentinel_unchanged(&out));
}

static void test_board_measure_current_out_of_range(void) {
    fake_i2c_t fake;
    udb_board_t board;
    T_REQUIRE(board_prepare_default(&fake, &board));
    board_set_default_measurements(&fake);
    udb_sample_t out = board_sentinel();

    /* Target max is 3000 mA: 32767 * 92 uA = 3014.564 -> 3015 mA. */
    board_set_ina226(&fake, BOARD_TARGET_ADDR, 2640u, 0x7FFFu, 5000u);
    T_REQUIRE_EQ_INT(udb_board_measure(&board, UDB_CHANNEL_TARGET, UDB_RANGE_HIGH, &out),
                     UDB_BOARD_ERR_RANGE);
    T_REQUIRE(board_sentinel_unchanged(&out));

    /* Ext-high max is 5000 mA: 524287 * 10 uA -> 5243 mA. */
    board_set_ina228(&fake, BOARD_EXT_HIGH_ADDR, 245760, 524287, 1000000u);
    T_REQUIRE_EQ_INT(udb_board_measure(&board, UDB_CHANNEL_EXT, UDB_RANGE_HIGH, &out),
                     UDB_BOARD_ERR_RANGE);
    T_REQUIRE(board_sentinel_unchanged(&out));

    /* Ext-low max is 50 mA: 60000 * 1 uA = 60 mA. */
    board_set_ina228(&fake, BOARD_EXT_LOW_ADDR, 12800, 60000, 15625u);
    T_REQUIRE_EQ_INT(udb_board_measure(&board, UDB_CHANNEL_EXT, UDB_RANGE_LOW, &out),
                     UDB_BOARD_ERR_RANGE);
    T_REQUIRE(board_sentinel_unchanged(&out));

    /* Exactly the configured maximum is accepted (32608 * 92 uA -> 3000 mA). */
    board_set_ina226(&fake, BOARD_TARGET_ADDR, 2640u, 32608u, 5000u);
    out = board_sentinel();
    T_REQUIRE_EQ_INT(udb_board_measure(&board, UDB_CHANNEL_TARGET, UDB_RANGE_HIGH, &out),
                     UDB_BOARD_OK);
    T_REQUIRE(board_sample_equals(&out, 3300, 3000, 11500, UDB_RANGE_HIGH));
}

static void test_board_measure_read_errors_no_partial(void) {
    fake_i2c_t fake;
    udb_board_t board;
    T_REQUIRE(board_prepare_default(&fake, &board));
    board_set_default_measurements(&fake);
    fake_i2c_device_t *target = fake_i2c_find(&fake, BOARD_TARGET_ADDR);
    T_REQUIRE(target != NULL);
    udb_sample_t out = board_sentinel();

    /* Init performed two ID reads. Make the *second* measurement read (current)
     * fail: bus voltage was read successfully, but no partial sample may be
     * published. */
    T_REQUIRE_EQ_INT(target->read_attempts, 2);
    target->fail_read_number = target->read_attempts + 2u;
    T_REQUIRE_EQ_INT(udb_board_measure(&board, UDB_CHANNEL_TARGET, UDB_RANGE_HIGH, &out),
                     UDB_BOARD_ERR_NACK);
    T_REQUIRE(board_sentinel_unchanged(&out));
    target->fail_read_number = 0;

    /* Make the third measurement read (power) fail. */
    target->fail_read_number = target->read_attempts + 3u;
    T_REQUIRE_EQ_INT(udb_board_measure(&board, UDB_CHANNEL_TARGET, UDB_RANGE_HIGH, &out),
                     UDB_BOARD_ERR_NACK);
    T_REQUIRE(board_sentinel_unchanged(&out));
    target->fail_read_number = 0;

    target->nack_read = true;
    T_REQUIRE_EQ_INT(udb_board_measure(&board, UDB_CHANNEL_TARGET, UDB_RANGE_HIGH, &out),
                     UDB_BOARD_ERR_NACK);
    T_REQUIRE(board_sentinel_unchanged(&out));
    target->nack_read = false;

    target->forced_error = UDB_I2C_ERR_TIMEOUT;
    T_REQUIRE_EQ_INT(udb_board_measure(&board, UDB_CHANNEL_TARGET, UDB_RANGE_HIGH, &out),
                     UDB_BOARD_ERR_I2C);
    T_REQUIRE(board_sentinel_unchanged(&out));
    target->forced_error = UDB_I2C_ERR_BUS;
    T_REQUIRE_EQ_INT(udb_board_measure(&board, UDB_CHANNEL_TARGET, UDB_RANGE_HIGH, &out),
                     UDB_BOARD_ERR_I2C);
    target->forced_error = UDB_I2C_ERR_NACK;
    T_REQUIRE_EQ_INT(udb_board_measure(&board, UDB_CHANNEL_TARGET, UDB_RANGE_HIGH, &out),
                     UDB_BOARD_ERR_NACK);
    target->forced_error = 0;

    /* Ext channel error propagation (selected INA228 only). */
    fake_i2c_device_t *ext_high = fake_i2c_find(&fake, BOARD_EXT_HIGH_ADDR);
    T_REQUIRE(ext_high != NULL);
    ext_high->nack_read = true;
    T_REQUIRE_EQ_INT(udb_board_measure(&board, UDB_CHANNEL_EXT, UDB_RANGE_HIGH, &out),
                     UDB_BOARD_ERR_NACK);
    T_REQUIRE(board_sentinel_unchanged(&out));
    ext_high->nack_read = false;

    /* Recovery: all reads work again and report the programmed values. */
    fake_i2c_reset_log(&fake);
    out = board_sentinel();
    T_REQUIRE_EQ_INT(udb_board_measure(&board, UDB_CHANNEL_TARGET, UDB_RANGE_HIGH, &out),
                     UDB_BOARD_OK);
    T_REQUIRE(board_sample_equals(&out, 3300, 110, 11500, UDB_RANGE_HIGH));
    T_REQUIRE_EQ_INT(fake.log_count, 6);
    T_REQUIRE(log_all_addresses(&fake, BOARD_TARGET_ADDR));
}

static void test_board_measure_invalid_args_and_state(void) {
    fake_i2c_t fake;
    fake_i2c_init(&fake);
    udb_board_t board;
    memset(&board, 0, sizeof(board));
    udb_sample_t out = board_sentinel();

    T_REQUIRE_EQ_INT(udb_board_measure(NULL, UDB_CHANNEL_TARGET, UDB_RANGE_HIGH, &out),
                     UDB_BOARD_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_board_measure(&board, UDB_CHANNEL_TARGET, UDB_RANGE_HIGH, NULL),
                     UDB_BOARD_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_board_measure(&board, (udb_channel_t)3, UDB_RANGE_HIGH, &out),
                     UDB_BOARD_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_board_measure(&board, UDB_CHANNEL_TARGET, UDB_RANGE_HIGH, &out),
                     UDB_BOARD_ERR_STATE);
    T_REQUIRE(board_sentinel_unchanged(&out));

    T_REQUIRE(board_prepare_default(&fake, &board));
    board_set_default_measurements(&fake);
    fake_i2c_reset_log(&fake);

    T_REQUIRE_EQ_INT(udb_board_measure(&board, (udb_channel_t)99, UDB_RANGE_HIGH, &out),
                     UDB_BOARD_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_board_measure(&board, UDB_CHANNEL_EXT, (udb_range_t)2, &out),
                     UDB_BOARD_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_board_measure(&board, UDB_CHANNEL_EXT, (udb_range_t)-1, &out),
                     UDB_BOARD_ERR_ARG);
    T_REQUIRE_EQ_INT(fake.write_calls, 0);
    T_REQUIRE_EQ_INT(fake.read_calls, 0);
    T_REQUIRE_EQ_INT(fake.log_count, 0);
    T_REQUIRE(board_sentinel_unchanged(&out));
}

/* ---- Ctrl GPIO ---------------------------------------------------------- */

static void test_board_ctrl_gpio_defaults_and_arguments(void) {
    fake_i2c_t fake;
    udb_board_t board;
    T_REQUIRE(board_prepare_default(&fake, &board));
    fake_i2c_device_t *mcp = fake_i2c_find(&fake, BOARD_CTRL_ADDR);
    T_REQUIRE(mcp != NULL);
    T_REQUIRE_EQ_INT(board.ctrl_iodir, 0xFF);
    T_REQUIRE_EQ_INT(board.ctrl_olat, 0x00);

    bool value = true;
    fake_i2c_reset_log(&fake);
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_read(&board, 0, &value), UDB_BOARD_OK);
    T_REQUIRE_EQ_INT(value, false);
    T_REQUIRE_EQ_INT(fake.log_count, 2);
    /* Input channel: reads GPIOA (0x12), not OLATA (0x14). */
    T_REQUIRE_TXN(&fake, 0, BOARD_CTRL_ADDR, false, "12");
    T_REQUIRE_TXN(&fake, 1, BOARD_CTRL_ADDR, true, "00");

    /* Externally driven input pin. */
    fake_i2c_set_input(mcp, 0, 0x01u, 0x01u);
    fake_i2c_reset_log(&fake);
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_read(&board, 0, &value), UDB_BOARD_OK);
    T_REQUIRE_EQ_INT(value, true);
    T_REQUIRE_EQ_INT(fake.log_count, 2);
    T_REQUIRE_TXN(&fake, 0, BOARD_CTRL_ADDR, false, "12");
    T_REQUIRE_TXN(&fake, 1, BOARD_CTRL_ADDR, true, "01");

    /* Writes require an output; default channel is high-Z input. */
    fake_i2c_reset_log(&fake);
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_write(&board, 0, true), UDB_BOARD_ERR_STATE);
    T_REQUIRE_EQ_INT(fake.write_calls, 0);
    T_REQUIRE_EQ_INT(fake.read_calls, 0);
    T_REQUIRE_EQ_INT(board.ctrl_iodir, 0xFF);
    T_REQUIRE_EQ_INT(board.ctrl_olat, 0x00);

    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_config(&board, 4, UDB_DIR_OUT),
                     UDB_BOARD_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_config(&board, 0, (udb_dir_t)2),
                     UDB_BOARD_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_config(NULL, 0, UDB_DIR_OUT),
                     UDB_BOARD_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_write(&board, 4, true), UDB_BOARD_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_write(NULL, 0, true), UDB_BOARD_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_read(&board, 4, &value), UDB_BOARD_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_read(&board, 0, NULL), UDB_BOARD_ERR_ARG);
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_read(NULL, 0, &value), UDB_BOARD_ERR_ARG);

    /* Uninitialized board (or unavailable ctrl role): STATE, no bus traffic. */
    udb_board_t uninitialized;
    memset(&uninitialized, 0, sizeof(uninitialized));
    fake_i2c_reset_log(&fake);
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_config(&uninitialized, 0, UDB_DIR_OUT),
                     UDB_BOARD_ERR_STATE);
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_write(&uninitialized, 0, true),
                     UDB_BOARD_ERR_STATE);
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_read(&uninitialized, 0, &value),
                     UDB_BOARD_ERR_STATE);
    T_REQUIRE_EQ_INT(fake.write_calls, 0);
    T_REQUIRE_EQ_INT(fake.read_calls, 0);
}

static void test_board_ctrl_gpio_outputs_and_latch_preservation(void) {
    fake_i2c_t fake;
    udb_board_t board;
    T_REQUIRE(board_prepare_default(&fake, &board));
    fake_i2c_device_t *mcp = fake_i2c_find(&fake, BOARD_CTRL_ADDR);
    T_REQUIRE(mcp != NULL);
    bool value = false;

    /* Channel 0 -> output: IODIR bit 0 clears, OLAT is not written. */
    fake_i2c_reset_log(&fake);
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_config(&board, 0, UDB_DIR_OUT),
                     UDB_BOARD_OK);
    T_REQUIRE_EQ_INT(board.ctrl_iodir, 0xFE);
    T_REQUIRE_EQ_INT(board.ctrl_olat, 0x00);
    T_REQUIRE_EQ_INT(mcp->regs8[UDB_MCP23017_REG_IODIR_A], 0xFE);
    T_REQUIRE_EQ_INT(fake.log_count, 1);
    T_REQUIRE_TXN(&fake, 0, BOARD_CTRL_ADDR, false, "00 FE");

    /* Output channel read uses OLATA (0x14). */
    fake_i2c_reset_log(&fake);
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_read(&board, 0, &value), UDB_BOARD_OK);
    T_REQUIRE_EQ_INT(value, false);
    T_REQUIRE_EQ_INT(fake.log_count, 2);
    T_REQUIRE_TXN(&fake, 0, BOARD_CTRL_ADDR, false, "14");
    T_REQUIRE_TXN(&fake, 1, BOARD_CTRL_ADDR, true, "00");

    /* Write channel 0 latch high. */
    fake_i2c_reset_log(&fake);
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_write(&board, 0, true), UDB_BOARD_OK);
    T_REQUIRE_EQ_INT(board.ctrl_olat, 0x01);
    T_REQUIRE_EQ_INT(mcp->regs8[UDB_MCP23017_REG_OLAT_A], 0x01);
    T_REQUIRE_EQ_INT(fake.log_count, 1);
    T_REQUIRE_TXN(&fake, 0, BOARD_CTRL_ADDR, false, "14 01");
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_read(&board, 0, &value), UDB_BOARD_OK);
    T_REQUIRE_EQ_INT(value, true);

    /* Channel 1 output + latch; channel 0 latch is preserved. */
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_config(&board, 1, UDB_DIR_OUT),
                     UDB_BOARD_OK);
    T_REQUIRE_EQ_INT(board.ctrl_iodir, 0xFC);
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_write(&board, 1, true), UDB_BOARD_OK);
    T_REQUIRE_EQ_INT(board.ctrl_olat, 0x03);
    T_REQUIRE_EQ_INT(mcp->regs8[UDB_MCP23017_REG_IODIR_A], 0xFC);
    T_REQUIRE_EQ_INT(mcp->regs8[UDB_MCP23017_REG_OLAT_A], 0x03);

    /* Channel 2 is still an input: writing is refused and changes nothing. */
    fake_i2c_reset_log(&fake);
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_write(&board, 2, true), UDB_BOARD_ERR_STATE);
    T_REQUIRE_EQ_INT(fake.write_calls, 0);
    T_REQUIRE_EQ_INT(board.ctrl_olat, 0x03);
    T_REQUIRE_EQ_INT(mcp->regs8[UDB_MCP23017_REG_OLAT_A], 0x03);

    /* Externally drive input channel 2 and read it from GPIOA. */
    fake_i2c_set_input(mcp, 0, 0x04u, 0x04u);
    fake_i2c_reset_log(&fake);
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_read(&board, 2, &value), UDB_BOARD_OK);
    T_REQUIRE_EQ_INT(value, true);
    T_REQUIRE_EQ_INT(fake.log_count, 2);
    T_REQUIRE_TXN(&fake, 0, BOARD_CTRL_ADDR, false, "12");
    /* Outputs ch0/ch1 latched high (0x03) plus the driven input ch2 (0x04). */
    T_REQUIRE_TXN(&fake, 1, BOARD_CTRL_ADDR, true, "07");

    /* Output -> input: only IODIR changes; latch 0x03 survives. */
    fake_i2c_set_input(mcp, 0, 0x00u, 0x00u);
    fake_i2c_reset_log(&fake);
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_config(&board, 0, UDB_DIR_IN),
                     UDB_BOARD_OK);
    T_REQUIRE_EQ_INT(board.ctrl_iodir, 0xFD);
    T_REQUIRE_EQ_INT(board.ctrl_olat, 0x03);
    T_REQUIRE_EQ_INT(mcp->regs8[UDB_MCP23017_REG_IODIR_A], 0xFD);
    T_REQUIRE_EQ_INT(mcp->regs8[UDB_MCP23017_REG_OLAT_A], 0x03);
    T_REQUIRE_EQ_INT(fake.log_count, 1);
    T_REQUIRE_TXN(&fake, 0, BOARD_CTRL_ADDR, false, "00 FD");

    /* Channel 0 now reads the pin (externally driven), not the latch. */
    fake_i2c_set_input(mcp, 0, 0x01u, 0x01u);
    fake_i2c_reset_log(&fake);
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_read(&board, 0, &value), UDB_BOARD_OK);
    T_REQUIRE_EQ_INT(value, true);
    T_REQUIRE_EQ_INT(fake.log_count, 2);
    T_REQUIRE_TXN(&fake, 0, BOARD_CTRL_ADDR, false, "12");
    /* Output ch1 latch high (0x02) plus the driven input ch0 (0x01). */
    T_REQUIRE_TXN(&fake, 1, BOARD_CTRL_ADDR, true, "03");

    /* Input -> output: latch 0x03 is still there; channel 0 reads high via OLAT. */
    fake_i2c_reset_log(&fake);
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_config(&board, 0, UDB_DIR_OUT),
                     UDB_BOARD_OK);
    T_REQUIRE_EQ_INT(board.ctrl_iodir, 0xFC);
    T_REQUIRE_EQ_INT(board.ctrl_olat, 0x03);
    T_REQUIRE_EQ_INT(mcp->regs8[UDB_MCP23017_REG_OLAT_A], 0x03);
    T_REQUIRE_TXN(&fake, 0, BOARD_CTRL_ADDR, false, "00 FC");
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_read(&board, 0, &value), UDB_BOARD_OK);
    T_REQUIRE_EQ_INT(value, true);
    T_REQUIRE_TXN(&fake, 1, BOARD_CTRL_ADDR, false, "14");
    T_REQUIRE_TXN(&fake, 2, BOARD_CTRL_ADDR, true, "03");
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_read(&board, 1, &value), UDB_BOARD_OK);
    T_REQUIRE_EQ_INT(value, true);
}

static void test_board_ctrl_gpio_port_b(void) {
    fake_i2c_t fake;
    T_REQUIRE(board_attach_defaults(&fake));
    T_REQUIRE(fake_i2c_attach(&fake, BOARD_CTRL_ALT_ADDR, FAKE_I2C_DEV_MCP23017) != NULL);
    udb_board_config_t config = board_default_config(&fake);
    config.ctrl_addr7 = BOARD_CTRL_ALT_ADDR;
    config.ctrl_port = UDB_MCP23017_PORT_B;
    udb_board_t board;
    T_REQUIRE_EQ_INT(udb_board_init(&board, &config), UDB_BOARD_OK);
    T_REQUIRE_EQ_INT(board.ctrl_port, UDB_MCP23017_PORT_B);
    fake_i2c_device_t *mcp = fake_i2c_find(&fake, BOARD_CTRL_ALT_ADDR);
    fake_i2c_device_t *other = fake_i2c_find(&fake, BOARD_CTRL_ADDR);
    T_REQUIRE(mcp != NULL && other != NULL);
    bool value = false;

    fake_i2c_reset_log(&fake);
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_config(&board, 2, UDB_DIR_OUT),
                     UDB_BOARD_OK);
    T_REQUIRE_EQ_INT(board.ctrl_iodir, 0xFB);
    T_REQUIRE_EQ_INT(mcp->regs8[UDB_MCP23017_REG_IODIR_B], 0xFB);
    T_REQUIRE_EQ_INT(fake.log_count, 1);
    T_REQUIRE_TXN(&fake, 0, BOARD_CTRL_ALT_ADDR, false, "01 FB");

    fake_i2c_reset_log(&fake);
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_write(&board, 2, true), UDB_BOARD_OK);
    T_REQUIRE_EQ_INT(board.ctrl_olat, 0x04);
    T_REQUIRE_EQ_INT(mcp->regs8[UDB_MCP23017_REG_OLAT_B], 0x04);
    T_REQUIRE_EQ_INT(fake.log_count, 1);
    T_REQUIRE_TXN(&fake, 0, BOARD_CTRL_ALT_ADDR, false, "15 04");

    fake_i2c_reset_log(&fake);
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_read(&board, 2, &value), UDB_BOARD_OK);
    T_REQUIRE_EQ_INT(value, true);
    T_REQUIRE_EQ_INT(fake.log_count, 2);
    T_REQUIRE_TXN(&fake, 0, BOARD_CTRL_ALT_ADDR, false, "15");
    T_REQUIRE_TXN(&fake, 1, BOARD_CTRL_ALT_ADDR, true, "04");

    /* Input channel 3 on port B reads GPIOB (0x13). */
    fake_i2c_set_input(mcp, 1, 0x08u, 0x08u);
    fake_i2c_reset_log(&fake);
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_read(&board, 3, &value), UDB_BOARD_OK);
    T_REQUIRE_EQ_INT(value, true);
    T_REQUIRE_EQ_INT(fake.log_count, 2);
    T_REQUIRE_TXN(&fake, 0, BOARD_CTRL_ALT_ADDR, false, "13");
    /* Output ch2 latch high (0x04) plus driven input ch3 (0x08). */
    T_REQUIRE_TXN(&fake, 1, BOARD_CTRL_ALT_ADDR, true, "0C");

    /* Port A of the configured expander and the other expander are untouched. */
    T_REQUIRE_EQ_INT(mcp->regs8[UDB_MCP23017_REG_IODIR_A], 0xFF);
    T_REQUIRE_EQ_INT(mcp->regs8[UDB_MCP23017_REG_OLAT_A], 0x00);
    T_REQUIRE_EQ_INT(other->regs8[UDB_MCP23017_REG_IODIR_B], 0xFF);
    T_REQUIRE_EQ_INT(other->regs8[UDB_MCP23017_REG_OLAT_B], 0x00);
}

static void test_board_ctrl_gpio_error_propagation(void) {
    fake_i2c_t fake;
    udb_board_t board;
    T_REQUIRE(board_prepare_default(&fake, &board));
    fake_i2c_device_t *mcp = fake_i2c_find(&fake, BOARD_CTRL_ADDR);
    T_REQUIRE(mcp != NULL);

    /* Failed direction change: shadow and hardware stay high-Z. */
    mcp->nack_write = true;
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_config(&board, 0, UDB_DIR_OUT),
                     UDB_BOARD_ERR_NACK);
    T_REQUIRE_EQ_INT(board.ctrl_iodir, 0xFF);
    T_REQUIRE_EQ_INT(mcp->regs8[UDB_MCP23017_REG_IODIR_A], 0xFF);
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_write(&board, 0, true), UDB_BOARD_ERR_STATE);
    mcp->nack_write = false;

    /* Successful config/write. */
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_config(&board, 0, UDB_DIR_OUT),
                     UDB_BOARD_OK);
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_write(&board, 0, true), UDB_BOARD_OK);
    T_REQUIRE_EQ_INT(board.ctrl_iodir, 0xFE);
    T_REQUIRE_EQ_INT(board.ctrl_olat, 0x01);

    /* Failed latch write: neither shadow nor hardware changes. */
    mcp->nack_write = true;
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_write(&board, 0, false),
                     UDB_BOARD_ERR_NACK);
    T_REQUIRE_EQ_INT(board.ctrl_olat, 0x01);
    T_REQUIRE_EQ_INT(mcp->regs8[UDB_MCP23017_REG_OLAT_A], 0x01);
    mcp->nack_write = false;

    /* Failed read: output value is untouched. */
    bool value = false;
    mcp->nack_read = true;
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_read(&board, 0, &value),
                     UDB_BOARD_ERR_NACK);
    T_REQUIRE_EQ_INT(value, false);
    mcp->nack_read = false;

    mcp->forced_error = UDB_I2C_ERR_TIMEOUT;
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_config(&board, 0, UDB_DIR_IN),
                     UDB_BOARD_ERR_I2C);
    T_REQUIRE_EQ_INT(board.ctrl_iodir, 0xFE); /* not committed */
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_read(&board, 0, &value),
                     UDB_BOARD_ERR_I2C);
    mcp->forced_error = UDB_I2C_ERR_BUS;
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_write(&board, 0, false),
                     UDB_BOARD_ERR_I2C);
    mcp->forced_error = 99;
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_read(&board, 0, &value),
                     UDB_BOARD_ERR_I2C);
    mcp->forced_error = 0;

    /* Recovery; direction change to input preserves latch 0x01. */
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_read(&board, 0, &value), UDB_BOARD_OK);
    T_REQUIRE_EQ_INT(value, true);
    T_REQUIRE_EQ_INT(udb_board_ctrl_gpio_config(&board, 0, UDB_DIR_IN),
                     UDB_BOARD_OK);
    T_REQUIRE_EQ_INT(board.ctrl_iodir, 0xFF);
    T_REQUIRE_EQ_INT(board.ctrl_olat, 0x01);
    T_REQUIRE_EQ_INT(mcp->regs8[UDB_MCP23017_REG_OLAT_A], 0x01);
    T_REQUIRE_EQ_INT(mcp->regs8[UDB_MCP23017_REG_IODIR_A], 0xFF);
}

/* -------------------------------------------------------------------------- */
/* Runner                                                                     */
/* -------------------------------------------------------------------------- */

typedef void (*test_fn_t)(void);

typedef struct {
    const char *name;
    test_fn_t fn;
} test_case_t;

static const test_case_t g_tests[] = {
    {"i2c_write_reg_pointer_and_data", test_i2c_write_reg_pointer_and_data},
    {"i2c_write_reg16_big_endian", test_i2c_write_reg16_big_endian},
    {"i2c_read_reg_pointer_then_read", test_i2c_read_reg_pointer_then_read},
    {"i2c_read_reg16_word_order", test_i2c_read_reg16_word_order},
    {"i2c_helper_arg_validation", test_i2c_helper_arg_validation},
    {"i2c_helper_nack_and_error_mapping", test_i2c_helper_nack_and_error_mapping},
    {"i2c_max_write_payload", test_i2c_max_write_payload},
    {"i2c_reg24_and_reg40_byte_order", test_i2c_reg24_and_reg40_byte_order},
    {"i2c_reg24_40_arg_validation", test_i2c_reg24_40_arg_validation},
    {"ina228_default_config", test_ina228_default_config},
    {"ina228_init_sequence_high_range_5a", test_ina228_init_sequence_high_range_5a},
    {"ina228_init_sequence_low_range_1ohm", test_ina228_init_sequence_low_range_1ohm},
    {"ina228_init_calibration_3a", test_ina228_init_calibration_3a},
    {"ina228_init_adcrange1_calibration", test_ina228_init_adcrange1_calibration},
    {"ina228_init_calibration_floor", test_ina228_init_calibration_floor},
    {"ina228_init_full_scale_boundary", test_ina228_init_full_scale_boundary},
    {"ina228_init_shunt_cal_limits", test_ina228_init_shunt_cal_limits},
    {"ina228_init_rejects_bad_args", test_ina228_init_rejects_bad_args},
    {"ina228_init_rejects_out_of_range_config", test_ina228_init_rejects_out_of_range_config},
    {"ina228_id_verification", test_ina228_id_verification},
    {"ina228_init_read_nack_paths", test_ina228_init_read_nack_paths},
    {"ina228_init_write_nack_paths", test_ina228_init_write_nack_paths},
    {"ina228_init_absent_and_forced_errors", test_ina228_init_absent_and_forced_errors},
    {"ina228_adc_config_encoding", test_ina228_adc_config_encoding},
    {"ina228_read_bus_voltage", test_ina228_read_bus_voltage},
    {"ina228_read_shunt_voltage_range0", test_ina228_read_shunt_voltage_range0},
    {"ina228_read_shunt_voltage_range1", test_ina228_read_shunt_voltage_range1},
    {"ina228_read_current_scaling", test_ina228_read_current_scaling},
    {"ina228_read_current_low_range", test_ina228_read_current_low_range},
    {"ina228_read_power_scaling", test_ina228_read_power_scaling},
    {"ina228_read_power_low_range", test_ina228_read_power_low_range},
    {"ina228_read_die_temperature", test_ina228_read_die_temperature},
    {"ina228_read_energy", test_ina228_read_energy},
    {"ina228_read_charge", test_ina228_read_charge},
    {"ina228_reserved_low_nibble_ignored", test_ina228_reserved_low_nibble_ignored},
    {"ina228_read_error_paths", test_ina228_read_error_paths},
    {"board_init_all_devices", test_board_init_all_devices},
    {"board_init_rejects_bad_config", test_board_init_rejects_bad_config},
    {"board_init_first_required_error_and_id", test_board_init_first_required_error_and_id},
    {"board_init_required_ctrl_failure_and_recovery",
     test_board_init_required_ctrl_failure_and_recovery},
    {"board_init_optional_ext_low", test_board_init_optional_ext_low},
    {"board_init_optional_ctrl", test_board_init_optional_ctrl},
    {"board_measure_target_and_pd", test_board_measure_target_and_pd},
    {"board_measure_ext_range_selection", test_board_measure_ext_range_selection},
    {"board_measure_ext_adcrange1", test_board_measure_ext_adcrange1},
    {"board_measure_negative_current", test_board_measure_negative_current},
    {"board_measure_current_out_of_range", test_board_measure_current_out_of_range},
    {"board_measure_read_errors_no_partial", test_board_measure_read_errors_no_partial},
    {"board_measure_invalid_args_and_state", test_board_measure_invalid_args_and_state},
    {"board_ctrl_gpio_defaults_and_arguments", test_board_ctrl_gpio_defaults_and_arguments},
    {"board_ctrl_gpio_outputs_and_latch_preservation",
     test_board_ctrl_gpio_outputs_and_latch_preservation},
    {"board_ctrl_gpio_port_b", test_board_ctrl_gpio_port_b},
    {"board_ctrl_gpio_error_propagation", test_board_ctrl_gpio_error_propagation},
    {"ina226_default_config", test_ina226_default_config},
    {"ina226_init_sequence_target_10mohm_3a", test_ina226_init_sequence_target_10mohm_3a},
    {"ina226_init_calibration_input_5a", test_ina226_init_calibration_input_5a},
    {"ina226_init_calibration_clamped", test_ina226_init_calibration_clamped},
    {"ina226_init_full_scale_boundary", test_ina226_init_full_scale_boundary},
    {"ina226_init_rejects_bad_args", test_ina226_init_rejects_bad_args},
    {"ina226_init_rejects_out_of_range_config", test_ina226_init_rejects_out_of_range_config},
    {"ina226_id_verification", test_ina226_id_verification},
    {"ina226_init_absent_and_forced_errors", test_ina226_init_absent_and_forced_errors},
    {"ina226_init_write_nack_paths", test_ina226_init_write_nack_paths},
    {"ina226_init_read_nack_paths", test_ina226_init_read_nack_paths},
    {"ina226_config_encoding", test_ina226_config_encoding},
    {"ina226_read_bus_voltage_rounding", test_ina226_read_bus_voltage_rounding},
    {"ina226_read_shunt_voltage_signed_rounding", test_ina226_read_shunt_voltage_signed_rounding},
    {"ina226_read_current_signed_rounding", test_ina226_read_current_signed_rounding},
    {"ina226_read_power_unsigned_scaling", test_ina226_read_power_unsigned_scaling},
    {"ina226_read_scaling_follows_calibration", test_ina226_read_scaling_follows_calibration},
    {"ina226_read_error_paths", test_ina226_read_error_paths},
    {"mcp23017_init_sequence", test_mcp23017_init_sequence},
    {"mcp23017_alt_address", test_mcp23017_alt_address},
    {"mcp23017_init_bad_args", test_mcp23017_init_bad_args},
    {"mcp23017_init_error_paths", test_mcp23017_init_error_paths},
    {"mcp23017_operations_before_init", test_mcp23017_operations_before_init},
    {"mcp23017_port_a_latch_preservation", test_mcp23017_port_a_latch_preservation},
    {"mcp23017_port_b_independence", test_mcp23017_port_b_independence},
    {"mcp23017_pullups_and_latch", test_mcp23017_pullups_and_latch},
    {"mcp23017_mixed_direction_gpio_read", test_mcp23017_mixed_direction_gpio_read},
    {"mcp23017_register_sequences", test_mcp23017_register_sequences},
    {"mcp23017_write_latch_while_input", test_mcp23017_write_latch_while_input},
    {"mcp23017_read_error_paths", test_mcp23017_read_error_paths},
};

#define TEST_COUNT (sizeof(g_tests) / sizeof(g_tests[0]))

static bool run_case(const test_case_t *test) {
    int before = g_failures;
    g_current = test->name;
    test->fn();
    return g_failures == before;
}

int main(int argc, char **argv) {
    if (argc == 2 && strcmp(argv[1], "--list") == 0) {
        for (size_t i = 0; i < TEST_COUNT; i++) {
            puts(g_tests[i].name);
        }
        return 0;
    }
    if (argc == 3 && strcmp(argv[1], "--run") == 0) {
        for (size_t i = 0; i < TEST_COUNT; i++) {
            if (strcmp(g_tests[i].name, argv[2]) == 0) {
                bool ok = run_case(&g_tests[i]);
                printf("%s - %s\n", ok ? "ok" : "not ok", g_tests[i].name);
                return ok ? 0 : 1;
            }
        }
        fprintf(stderr, "unknown driver test: %s\n", argv[2]);
        return 2;
    }
    if (argc != 1) {
        fprintf(stderr, "usage: %s [--list | --run <name>]\n", argv[0]);
        return 2;
    }

    printf("TAP version 13\n1..%zu\n", TEST_COUNT);
    size_t failed = 0;
    for (size_t i = 0; i < TEST_COUNT; i++) {
        bool ok = run_case(&g_tests[i]);
        printf("%s %zu - %s\n", ok ? "ok" : "not ok", i + 1, g_tests[i].name);
        if (!ok) {
            failed++;
        }
    }
    printf("# %zu driver tests, %zu failed\n", TEST_COUNT, failed);
    return failed == 0 ? 0 : 1;
}
