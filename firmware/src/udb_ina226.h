/*
 * udb_ina226.h - TI INA226 bus-voltage / shunt-voltage / current / power driver.
 *
 * Register-level driver over udb_i2c.h. It is fully parameterised (bus + 7-bit
 * address + shunt + expected maximum current); no board address or pin wiring
 * is assumed here.
 *
 * Register map (16-bit registers, big-endian on the wire):
 *   0x00 Configuration   0x01 Shunt Voltage (signed, 2.5 uV/LSB)
 *   0x02 Bus Voltage     0x03 Power (unsigned, 25 x Current_LSB)
 *   0x04 Current (signed) 0x05 Calibration
 *   0x06 Mask/Enable     0x07 Alert Limit
 *   0xFE Manufacturer ID (0x5449)   0xFF Die ID (0x2260 / 0x2261)
 *
 * Current register and shunt voltage are two's-complement signed; bus voltage
 * and power are unsigned, as specified by the INA226 datasheet. The Power
 * register is therefore reported as an unsigned magnitude, exactly as read.
 *
 * Calibration (datasheet equations 1 and 2, 0.00512 fixed scaling):
 *   Current_LSB = max(expected current / 2^15) ... rounded up to a whole uA
 *   CAL = round(0.00512 / (Current_LSB * R_shunt))
 * This driver picks the smallest whole-uA Current_LSB such that:
 *   - the expected maximum current fits the signed 15-bit current register
 *     (max / LSB <= 32767), and
 *   - CAL <= 65535 (otherwise a coarser LSB is chosen; low-current / very
 *     small-shunt combinations would overflow the calibration register).
 * Current_LSB is exposed as dev->current_lsb_ua, so:
 *   current_ma = signed_current_register * current_lsb_ua / 1000
 *   power_mw   = unsigned_power_register * 25 * current_lsb_ua / 1000
 * Returned current/shunt values are rounded to nearest (half away from zero);
 * bus voltage is rounded to nearest mV.
 *
 * Initialization validates the configuration, reads the manufacturer/die IDs
 * (die revision bits 3:0 are masked; 0x2260/0x2261 accepted), then writes the
 * Configuration and Calibration registers. It does NOT busy-wait for the first
 * conversion: callers must allow at least averaging x (bus + shunt conversion
 * time) before expecting valid data (e.g. the default 16 x 2.2 ms = 35.2 ms).
 *
 * No software reset is issued: init assumes the device is powered and in its
 * power-on state, then writes the requested configuration and calibration.
 */
#ifndef UDB_INA226_H
#define UDB_INA226_H

#include <stdbool.h>
#include <stdint.h>

#include "udb_i2c.h"

#define UDB_INA226_I2C_ADDR_MIN 0x40u
#define UDB_INA226_I2C_ADDR_MAX 0x4Fu

#define UDB_INA226_REG_CONFIG 0x00u
#define UDB_INA226_REG_SHUNT_VOLTAGE 0x01u
#define UDB_INA226_REG_BUS_VOLTAGE 0x02u
#define UDB_INA226_REG_POWER 0x03u
#define UDB_INA226_REG_CURRENT 0x04u
#define UDB_INA226_REG_CALIBRATION 0x05u
#define UDB_INA226_REG_MANUFACTURER_ID 0xFEu
#define UDB_INA226_REG_DEVICE_ID 0xFFu

#define UDB_INA226_MANUFACTURER_ID 0x5449u
#define UDB_INA226_DEVICE_ID 0x2260u
#define UDB_INA226_DEVICE_ID_MASK 0xFFF0u /* die revision is in bits 3:0 */

/* Shunt differential full scale is +/-81.92 mV. Units: mA * uOhm = nV. */
#define UDB_INA226_SHUNT_FULL_SCALE_NV 81920000u

/* Input-validation bounds (chosen to keep the integer calibration math sane;
 * they are not INA226 electrical limits beyond the full-scale check). */
#define UDB_INA226_SHUNT_UOHM_MAX 10000000u   /* 10 ohm */
#define UDB_INA226_MAX_CURRENT_MA_MAX 100000u /* 100 A */

typedef enum {
    UDB_INA226_OK = 0,
    UDB_INA226_ERR_ARG = -1,   /* NULL/bad argument, bad address, bad enum */
    UDB_INA226_ERR_NACK = -2,  /* device did not acknowledge */
    UDB_INA226_ERR_I2C = -3,   /* other I2C bus error (timeout/bus) */
    UDB_INA226_ERR_RANGE = -4, /* configuration or value out of range */
    UDB_INA226_ERR_ID = -5     /* unexpected manufacturer/device ID */
} udb_ina226_status_t;

/* AVG field [11:9]. */
typedef enum {
    UDB_INA226_AVG_1 = 0,
    UDB_INA226_AVG_4 = 1,
    UDB_INA226_AVG_16 = 2,
    UDB_INA226_AVG_64 = 3,
    UDB_INA226_AVG_128 = 4,
    UDB_INA226_AVG_256 = 5,
    UDB_INA226_AVG_512 = 6,
    UDB_INA226_AVG_1024 = 7
} udb_ina226_avg_t;

/* VBUSCT [8:6] / VSHCT [5:3] conversion times. */
typedef enum {
    UDB_INA226_CONV_140US = 0,
    UDB_INA226_CONV_204US = 1,
    UDB_INA226_CONV_332US = 2,
    UDB_INA226_CONV_588US = 3,
    UDB_INA226_CONV_1100US = 4,
    UDB_INA226_CONV_2116US = 5,
    UDB_INA226_CONV_4156US = 6,
    UDB_INA226_CONV_8244US = 7
} udb_ina226_conv_time_t;

/* MODE field [2:0]. Modes 0 and 4 are both power-down per the datasheet. */
typedef enum {
    UDB_INA226_MODE_POWER_DOWN = 0,
    UDB_INA226_MODE_SHUNT_TRIGGERED = 1,
    UDB_INA226_MODE_BUS_TRIGGERED = 2,
    UDB_INA226_MODE_SHUNT_BUS_TRIGGERED = 3,
    UDB_INA226_MODE_POWER_DOWN_ALT = 4,
    UDB_INA226_MODE_SHUNT_CONTINUOUS = 5,
    UDB_INA226_MODE_BUS_CONTINUOUS = 6,
    UDB_INA226_MODE_SHUNT_BUS_CONTINUOUS = 7
} udb_ina226_mode_t;

typedef struct {
    uint32_t shunt_uohm;       /* shunt resistance in micro-ohms (10 mOhm = 10000) */
    uint32_t max_current_ma;   /* largest expected current in mA */
    udb_ina226_avg_t averaging;
    udb_ina226_conv_time_t bus_conversion_time;
    udb_ina226_conv_time_t shunt_conversion_time;
    udb_ina226_mode_t mode;
} udb_ina226_config_t;

typedef struct {
    const udb_i2c_bus_t *bus;
    uint8_t addr7;
    bool initialized;
    uint16_t config;        /* Configuration register value written by init */
    uint16_t calibration;   /* Calibration register value written by init */
    uint32_t shunt_uohm;
    uint32_t max_current_ma;
    uint32_t current_lsb_ua; /* Current_LSB in micro-amps (power LSB = 25x this, in uW) */
} udb_ina226_t;

/*
 * Fill *config with the driver defaults: AVG_16, 1.1 ms bus/shunt conversion,
 * continuous shunt+bus mode (CONFIG = 0x4527), using the given shunt/current.
 * Returns UDB_INA226_ERR_ARG if config is NULL.
 */
udb_ina226_status_t udb_ina226_default_config(udb_ina226_config_t *config,
                                              uint32_t shunt_uohm,
                                              uint32_t max_current_ma);

/*
 * Validate configuration, verify IDs, write CONFIG and CALIBRATION.
 * Returns OK, ERR_ARG, ERR_RANGE, ERR_ID, ERR_NACK or ERR_I2C.
 * On failure *dev is left with initialized=false. Configuration errors are
 * detected before any bus transaction; ID errors are detected before any write.
 */
udb_ina226_status_t udb_ina226_init(udb_ina226_t *dev, const udb_i2c_bus_t *bus,
                                    uint8_t addr7, const udb_ina226_config_t *config);

/* Raw 16-bit ID registers (manufacturer 0x5449, die ID 0x2260/0x2261). */
udb_ina226_status_t udb_ina226_read_manufacturer_id(const udb_ina226_t *dev,
                                                   uint16_t *id);
udb_ina226_status_t udb_ina226_read_device_id(const udb_ina226_t *dev, uint16_t *id);

/* Bus voltage: 1.25 mV/LSB, rounded to nearest mV. */
udb_ina226_status_t udb_ina226_read_bus_voltage_mv(const udb_ina226_t *dev,
                                                   uint32_t *millivolts);

/* Shunt voltage: signed, 2.5 uV/LSB, rounded to nearest uV (half away from 0). */
udb_ina226_status_t udb_ina226_read_shunt_voltage_uv(const udb_ina226_t *dev,
                                                     int32_t *microvolts);

/* Current: signed 16-bit register x Current_LSB, rounded to nearest mA. */
udb_ina226_status_t udb_ina226_read_current_ma(const udb_ina226_t *dev,
                                               int32_t *milliamps);

/* Power: unsigned 16-bit register x 25 x Current_LSB, rounded to nearest mW. */
udb_ina226_status_t udb_ina226_read_power_mw(const udb_ina226_t *dev,
                                             uint32_t *milliwatts);

#endif /* UDB_INA226_H */
