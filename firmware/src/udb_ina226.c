/*
 * udb_ina226.c - TI INA226 driver over udb_i2c.h. See udb_ina226.h.
 */
#include "udb_ina226.h"

#include <limits.h>
#include <string.h>

/* 0.00512 scaling from datasheet equation 1, expressed in uA * uOhm:
 * CAL = 0.00512 / (Current_LSB[A] * R[ohm])
 *     = 5,120,000,000 / (Current_LSB[uA] * R[uOhm]). */
#define INA226_CAL_NUMERATOR 5120000000ull

/* Rounding threshold used to guarantee CAL <= 65535:
 * round(N / D) <= 65535  <=>  N < 65535.5 * D  <=>  2N < 131071 * D.
 * The smallest integer LSB satisfying that uses D = LSB * R > 2N / 131071. */
#define INA226_CAL_LIMIT_DENOM 131071ull

/* Configuration register: bits 15:12 reset/reserved (POR pattern 0100). */
#define INA226_CONFIG_RESERVED_BITS 0x4000u

static udb_ina226_status_t map_bus_status(int status) {
    if (status == UDB_I2C_OK) {
        return UDB_INA226_OK;
    }
    if (status == UDB_I2C_ERR_NACK) {
        return UDB_INA226_ERR_NACK;
    }
    if (status == UDB_I2C_ERR_ARG) {
        return UDB_INA226_ERR_ARG;
    }
    return UDB_INA226_ERR_I2C;
}

static bool device_ready(const udb_ina226_t *dev) {
    return dev != NULL && dev->initialized && dev->bus != NULL &&
           dev->bus->write != NULL && dev->bus->read != NULL &&
           dev->current_lsb_ua > 0;
}

/* Internal 16-bit register access used by init before the device is ready. */
static udb_ina226_status_t ina_read_raw(const udb_ina226_t *dev, uint8_t reg,
                                        uint16_t *value) {
    uint8_t data[2];
    int status = udb_i2c_read_reg(dev->bus, dev->addr7, reg, data, sizeof(data));
    if (status != UDB_I2C_OK) {
        return map_bus_status(status);
    }
    *value = (uint16_t)(((uint16_t)data[0] << 8) | (uint16_t)data[1]);
    return UDB_INA226_OK;
}

static udb_ina226_status_t ina_write_raw(udb_ina226_t *dev, uint8_t reg,
                                         uint16_t value) {
    int status = udb_i2c_write_reg16(dev->bus, dev->addr7, reg, value);
    return map_bus_status(status);
}

udb_ina226_status_t udb_ina226_default_config(udb_ina226_config_t *config,
                                              uint32_t shunt_uohm,
                                              uint32_t max_current_ma) {
    if (config == NULL) {
        return UDB_INA226_ERR_ARG;
    }
    config->shunt_uohm = shunt_uohm;
    config->max_current_ma = max_current_ma;
    config->averaging = UDB_INA226_AVG_16;
    config->bus_conversion_time = UDB_INA226_CONV_1100US;
    config->shunt_conversion_time = UDB_INA226_CONV_1100US;
    config->mode = UDB_INA226_MODE_SHUNT_BUS_CONTINUOUS;
    return UDB_INA226_OK;
}

udb_ina226_status_t udb_ina226_init(udb_ina226_t *dev, const udb_i2c_bus_t *bus,
                                    uint8_t addr7, const udb_ina226_config_t *config) {
    if (dev == NULL) {
        return UDB_INA226_ERR_ARG;
    }
    memset(dev, 0, sizeof(*dev));

    if (bus == NULL || bus->write == NULL || bus->read == NULL || config == NULL) {
        return UDB_INA226_ERR_ARG;
    }
    if (addr7 < UDB_INA226_I2C_ADDR_MIN || addr7 > UDB_INA226_I2C_ADDR_MAX) {
        return UDB_INA226_ERR_ARG;
    }
    if ((unsigned)config->averaging > 7u ||
        (unsigned)config->bus_conversion_time > 7u ||
        (unsigned)config->shunt_conversion_time > 7u || (unsigned)config->mode > 7u) {
        return UDB_INA226_ERR_ARG;
    }
    if (config->shunt_uohm == 0 || config->shunt_uohm > UDB_INA226_SHUNT_UOHM_MAX ||
        config->max_current_ma == 0 ||
        config->max_current_ma > UDB_INA226_MAX_CURRENT_MA_MAX) {
        return UDB_INA226_ERR_RANGE;
    }

    /* INA226 shunt full scale is +/-81.92 mV. mA * uOhm = nV. */
    uint64_t full_scale_nv = (uint64_t)config->max_current_ma * (uint64_t)config->shunt_uohm;
    if (full_scale_nv > UDB_INA226_SHUNT_FULL_SCALE_NV) {
        return UDB_INA226_ERR_RANGE;
    }

    /* Smallest whole-uA LSB so the maximum expected current fits the signed
     * 15-bit current register (32767, not 32768). */
    uint64_t full_scale_ua = (uint64_t)config->max_current_ma * 1000u;
    uint64_t lsb_for_current = (full_scale_ua + 32766u) / 32767u;

    /* Coarsest LSB needed to keep the calibration register <= 65535. */
    uint64_t lsb_for_cal =
        ((uint64_t)2u * INA226_CAL_NUMERATOR) /
            (INA226_CAL_LIMIT_DENOM * (uint64_t)config->shunt_uohm) +
        1u;

    uint64_t lsb_ua = lsb_for_current;
    if (lsb_for_cal > lsb_ua) {
        lsb_ua = lsb_for_cal;
    }
    if (lsb_ua == 0) {
        lsb_ua = 1;
    }
    if (lsb_ua > UINT32_MAX) {
        return UDB_INA226_ERR_RANGE;
    }

    uint64_t denominator = lsb_ua * (uint64_t)config->shunt_uohm;
    if (denominator == 0) {
        return UDB_INA226_ERR_RANGE;
    }
    uint64_t calibration = (INA226_CAL_NUMERATOR + denominator / 2u) / denominator;
    if (calibration == 0 || calibration > 0xFFFFu) {
        return UDB_INA226_ERR_RANGE;
    }

    uint16_t config_word = (uint16_t)(
        INA226_CONFIG_RESERVED_BITS | ((unsigned)config->averaging << 9) |
        ((unsigned)config->bus_conversion_time << 6) |
        ((unsigned)config->shunt_conversion_time << 3) | (unsigned)config->mode);

    dev->bus = bus;
    dev->addr7 = addr7;

    /* Identify the part before writing anything, so a wrong address cannot
     * reconfigure an unrelated device on the bus. */
    uint16_t id = 0;
    udb_ina226_status_t status = ina_read_raw(dev, UDB_INA226_REG_MANUFACTURER_ID, &id);
    if (status != UDB_INA226_OK) {
        return status;
    }
    if (id != UDB_INA226_MANUFACTURER_ID) {
        return UDB_INA226_ERR_ID;
    }
    status = ina_read_raw(dev, UDB_INA226_REG_DEVICE_ID, &id);
    if (status != UDB_INA226_OK) {
        return status;
    }
    if ((id & UDB_INA226_DEVICE_ID_MASK) != UDB_INA226_DEVICE_ID) {
        return UDB_INA226_ERR_ID;
    }

    status = ina_write_raw(dev, UDB_INA226_REG_CONFIG, config_word);
    if (status != UDB_INA226_OK) {
        return status;
    }
    status = ina_write_raw(dev, UDB_INA226_REG_CALIBRATION, (uint16_t)calibration);
    if (status != UDB_INA226_OK) {
        return status;
    }

    dev->shunt_uohm = config->shunt_uohm;
    dev->max_current_ma = config->max_current_ma;
    dev->current_lsb_ua = (uint32_t)lsb_ua;
    dev->config = config_word;
    dev->calibration = (uint16_t)calibration;
    dev->initialized = true;
    return UDB_INA226_OK;
}

udb_ina226_status_t udb_ina226_read_manufacturer_id(const udb_ina226_t *dev,
                                                   uint16_t *id) {
    if (!device_ready(dev) || id == NULL) {
        return UDB_INA226_ERR_ARG;
    }
    return ina_read_raw(dev, UDB_INA226_REG_MANUFACTURER_ID, id);
}

udb_ina226_status_t udb_ina226_read_device_id(const udb_ina226_t *dev, uint16_t *id) {
    if (!device_ready(dev) || id == NULL) {
        return UDB_INA226_ERR_ARG;
    }
    return ina_read_raw(dev, UDB_INA226_REG_DEVICE_ID, id);
}

udb_ina226_status_t udb_ina226_read_bus_voltage_mv(const udb_ina226_t *dev,
                                                   uint32_t *millivolts) {
    if (!device_ready(dev) || millivolts == NULL) {
        return UDB_INA226_ERR_ARG;
    }
    uint16_t raw = 0;
    udb_ina226_status_t status = ina_read_raw(dev, UDB_INA226_REG_BUS_VOLTAGE, &raw);
    if (status != UDB_INA226_OK) {
        return status;
    }
    /* 1.25 mV/LSB, rounded to nearest mV. */
    *millivolts = (uint32_t)(((uint64_t)raw * 5u + 2u) / 4u);
    return UDB_INA226_OK;
}

udb_ina226_status_t udb_ina226_read_shunt_voltage_uv(const udb_ina226_t *dev,
                                                     int32_t *microvolts) {
    if (!device_ready(dev) || microvolts == NULL) {
        return UDB_INA226_ERR_ARG;
    }
    uint16_t raw = 0;
    udb_ina226_status_t status = ina_read_raw(dev, UDB_INA226_REG_SHUNT_VOLTAGE, &raw);
    if (status != UDB_INA226_OK) {
        return status;
    }
    int32_t signed_raw = (int32_t)(int16_t)raw;
    uint64_t magnitude = (signed_raw < 0) ? (uint64_t)(-(int64_t)signed_raw)
                                          : (uint64_t)signed_raw;
    /* 2.5 uV/LSB, rounded half away from zero. */
    uint64_t uv = (magnitude * 5u + 1u) / 2u;
    if (uv > (uint64_t)INT32_MAX) {
        return UDB_INA226_ERR_RANGE;
    }
    *microvolts = (signed_raw < 0) ? -(int32_t)uv : (int32_t)uv;
    return UDB_INA226_OK;
}

udb_ina226_status_t udb_ina226_read_current_ma(const udb_ina226_t *dev,
                                               int32_t *milliamps) {
    if (!device_ready(dev) || milliamps == NULL) {
        return UDB_INA226_ERR_ARG;
    }
    uint16_t raw = 0;
    udb_ina226_status_t status = ina_read_raw(dev, UDB_INA226_REG_CURRENT, &raw);
    if (status != UDB_INA226_OK) {
        return status;
    }
    int32_t signed_raw = (int32_t)(int16_t)raw;
    uint64_t magnitude = (signed_raw < 0) ? (uint64_t)(-(int64_t)signed_raw)
                                          : (uint64_t)signed_raw;
    uint64_t ua = magnitude * (uint64_t)dev->current_lsb_ua;
    /* Rounded half away from zero; micro-amps -> milli-amps. */
    uint64_t ma = (ua + 500u) / 1000u;
    if (ma > (uint64_t)INT32_MAX) {
        return UDB_INA226_ERR_RANGE;
    }
    *milliamps = (signed_raw < 0) ? -(int32_t)ma : (int32_t)ma;
    return UDB_INA226_OK;
}

udb_ina226_status_t udb_ina226_read_power_mw(const udb_ina226_t *dev,
                                             uint32_t *milliwatts) {
    if (!device_ready(dev) || milliwatts == NULL) {
        return UDB_INA226_ERR_ARG;
    }
    uint16_t raw = 0;
    udb_ina226_status_t status = ina_read_raw(dev, UDB_INA226_REG_POWER, &raw);
    if (status != UDB_INA226_OK) {
        return status;
    }
    /* Power register is unsigned; power LSB = 25 x Current_LSB (in uW). */
    uint64_t uw = (uint64_t)raw * 25u * (uint64_t)dev->current_lsb_ua;
    uint64_t mw = (uw + 500u) / 1000u;
    if (mw > UINT32_MAX) {
        return UDB_INA226_ERR_RANGE;
    }
    *milliwatts = (uint32_t)mw;
    return UDB_INA226_OK;
}
