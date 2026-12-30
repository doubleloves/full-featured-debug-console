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
