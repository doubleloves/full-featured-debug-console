/*
 * udb_ina228.c - TI INA228 driver over udb_i2c.h. See udb_ina228.h.
 *
 * Datasheet: TI INA228, SLYS021A (revised May 2022), sections 7.6.1 and 8.1.2.
 */
#include "udb_ina228.h"

#include <limits.h>
#include <string.h>

/* SHUNT_CAL = 13107.2e6 * CURRENT_LSB[A] * R[ohm]
 *           = 131072 * CURRENT_LSB[uA] * R[uOhm] / 10^7. */
#define INA228_CAL_NUMERATOR 131072ull
#define INA228_CAL_DENOMINATOR 10000000ull
#define INA228_CAL_ROUND_HALF (INA228_CAL_DENOMINATOR / 2ull)

/* Signed 20-bit CURRENT register full-scale magnitude (2^19 - 1). */
#define INA228_CURRENT_MAX_CODE 524287ull

/* Round(131072 * LSB * R / 10^7) >= 1  <=>  131072 * LSB * R >= 5,000,000. */
#define INA228_CAL_MIN_NUMERATOR 5000000ull

/* CONFIG bits written by this driver (RST/RSTACC/CONVDLY/TEMPCOMP stay 0). */
#define INA228_CONFIG_ADCRANGE_BIT 0x0010u

static udb_ina228_status_t map_bus_status(int status) {
    if (status == UDB_I2C_OK) {
        return UDB_INA228_OK;
    }
    if (status == UDB_I2C_ERR_NACK) {
        return UDB_INA228_ERR_NACK;
    }
    if (status == UDB_I2C_ERR_ARG) {
        return UDB_INA228_ERR_ARG;
    }
    return UDB_INA228_ERR_I2C;
}

static bool device_ready(const udb_ina228_t *dev) {
    return dev != NULL && dev->initialized && dev->bus != NULL &&
           dev->bus->write != NULL && dev->bus->read != NULL &&
           dev->current_lsb_ua > 0;
}

static udb_ina228_status_t ina228_read_raw16(const udb_ina228_t *dev, uint8_t reg,
                                             uint16_t *value) {
    int status = udb_i2c_read_reg16(dev->bus, dev->addr7, reg, value);
    return map_bus_status(status);
}

static udb_ina228_status_t ina228_read_raw24(const udb_ina228_t *dev, uint8_t reg,
                                             uint32_t *value) {
    int status = udb_i2c_read_reg24(dev->bus, dev->addr7, reg, value);
    return map_bus_status(status);
}

static udb_ina228_status_t ina228_read_raw40(const udb_ina228_t *dev, uint8_t reg,
                                             uint64_t *value) {
    int status = udb_i2c_read_reg40(dev->bus, dev->addr7, reg, value);
    return map_bus_status(status);
}

static udb_ina228_status_t ina228_write_raw16(udb_ina228_t *dev, uint8_t reg,
                                              uint16_t value) {
    int status = udb_i2c_write_reg16(dev->bus, dev->addr7, reg, value);
    return map_bus_status(status);
}

/* Sign-extend the 20-bit result stored in bits 23:4 of a 24-bit register. */
static int32_t sign_extend20(uint32_t raw24) {
    uint32_t value = raw24 >> 4;
    if ((value & 0x80000u) != 0u) {
        value |= 0xFFF00000u;
    }
    return (int32_t)value;
}

/* Sign-extend a 40-bit two's-complement register (CHARGE). */
static int64_t sign_extend40(uint64_t raw) {
    if ((raw & 0x8000000000ull) != 0ull) {
        raw |= 0xFFFFFF0000000000ull;
    }
    return (int64_t)raw;
}

static uint64_t magnitude_i64(int64_t value) {
    return (value < 0) ? (uint64_t)(-value) : (uint64_t)value;
}

udb_ina228_status_t udb_ina228_default_config(udb_ina228_config_t *config,
                                              uint32_t shunt_uohm,
                                              uint32_t max_current_ma) {
    if (config == NULL) {
        return UDB_INA228_ERR_ARG;
    }
    config->shunt_uohm = shunt_uohm;
    config->max_current_ma = max_current_ma;
    config->adc_range = UDB_INA228_ADC_RANGE_163_84MV;
    config->averaging = UDB_INA228_AVG_16;
    config->bus_conversion_time = UDB_INA228_CONV_1052US;
    config->shunt_conversion_time = UDB_INA228_CONV_1052US;
    config->temp_conversion_time = UDB_INA228_CONV_1052US;
    config->mode = UDB_INA228_MODE_CONTINUOUS_SHUNT_BUS;
    return UDB_INA228_OK;
}

udb_ina228_status_t udb_ina228_init(udb_ina228_t *dev, const udb_i2c_bus_t *bus,
                                    uint8_t addr7, const udb_ina228_config_t *config) {
    if (dev == NULL) {
        return UDB_INA228_ERR_ARG;
    }
    memset(dev, 0, sizeof(*dev));

    if (bus == NULL || bus->write == NULL || bus->read == NULL || config == NULL) {
        return UDB_INA228_ERR_ARG;
    }
    if (addr7 < UDB_INA228_I2C_ADDR_MIN || addr7 > UDB_INA228_I2C_ADDR_MAX) {
        return UDB_INA228_ERR_ARG;
    }
    if ((unsigned)config->adc_range > 1u || (unsigned)config->averaging > 7u ||
        (unsigned)config->bus_conversion_time > 7u ||
        (unsigned)config->shunt_conversion_time > 7u ||
        (unsigned)config->temp_conversion_time > 7u || (unsigned)config->mode > 0xFu) {
        return UDB_INA228_ERR_ARG;
    }
    if (config->shunt_uohm == 0 || config->shunt_uohm > UDB_INA228_SHUNT_UOHM_MAX ||
        config->max_current_ma == 0 ||
        config->max_current_ma > UDB_INA228_MAX_CURRENT_MA_MAX) {
        return UDB_INA228_ERR_RANGE;
    }

    uint64_t full_scale_nv = (uint64_t)config->max_current_ma * (uint64_t)config->shunt_uohm;
    uint64_t range_full_scale_nv =
        (config->adc_range == UDB_INA228_ADC_RANGE_40_96MV)
            ? (uint64_t)UDB_INA228_FULL_SCALE_NV_RANGE1
            : (uint64_t)UDB_INA228_FULL_SCALE_NV_RANGE0;
    if (full_scale_nv > range_full_scale_nv) {
        return UDB_INA228_ERR_RANGE;
    }

    /* Smallest whole-uA CURRENT_LSB so the expected maximum current fits the
     * signed 20-bit CURRENT register (2^19 - 1). */
    uint64_t max_ua = (uint64_t)config->max_current_ma * 1000u;
    uint64_t lsb_for_current = (max_ua + INA228_CURRENT_MAX_CODE - 1u) /
                               INA228_CURRENT_MAX_CODE;

    /* A whole-uA LSB can make SHUNT_CAL round to zero for very small shunts;
     * raise the LSB until the rounded base calibration is at least 1. */
    uint64_t cal_denominator = INA228_CAL_NUMERATOR * (uint64_t)config->shunt_uohm;
    uint64_t lsb_for_cal =
        (INA228_CAL_MIN_NUMERATOR + cal_denominator - 1u) / cal_denominator;
    if (lsb_for_cal < 1u) {
        lsb_for_cal = 1u;
    }
    uint64_t lsb_ua = (lsb_for_current > lsb_for_cal) ? lsb_for_current : lsb_for_cal;
    if (lsb_ua > UINT32_MAX) {
        return UDB_INA228_ERR_RANGE;
    }

    uint64_t cal_numerator = INA228_CAL_NUMERATOR * lsb_ua * (uint64_t)config->shunt_uohm;
    uint64_t base_cal =
        (cal_numerator + INA228_CAL_ROUND_HALF) / INA228_CAL_DENOMINATOR;
    /* Datasheet equation 2 note: SHUNT_CAL is multiplied by 4 for ADCRANGE=1. */
    uint64_t cal = (config->adc_range == UDB_INA228_ADC_RANGE_40_96MV)
                       ? base_cal * 4u
                       : base_cal;
    if (cal == 0 || cal > (uint64_t)UDB_INA228_SHUNT_CAL_MAX) {
        return UDB_INA228_ERR_RANGE;
    }

    uint16_t config_word = 0;
    if (config->adc_range == UDB_INA228_ADC_RANGE_40_96MV) {
        config_word |= INA228_CONFIG_ADCRANGE_BIT;
    }
    uint16_t adc_config_word = (uint16_t)(
        ((unsigned)config->mode << 12) | ((unsigned)config->bus_conversion_time << 9) |
        ((unsigned)config->shunt_conversion_time << 6) |
        ((unsigned)config->temp_conversion_time << 3) | (unsigned)config->averaging);

    dev->bus = bus;
    dev->addr7 = addr7;

    /* Identify the part before writing anything. Manufacturer ID is 0x5449;
     * DIEID is 0x228 with the revision in bits 3:0 (0x2280/0x2281). */
    uint16_t id = 0;
    udb_ina228_status_t status =
        ina228_read_raw16(dev, UDB_INA228_REG_MANUFACTURER_ID, &id);
    if (status != UDB_INA228_OK) {
        return status;
    }
    if (id != UDB_INA228_MANUFACTURER_ID) {
        return UDB_INA228_ERR_ID;
    }
    status = ina228_read_raw16(dev, UDB_INA228_REG_DEVICE_ID, &id);
    if (status != UDB_INA228_OK) {
        return status;
    }
    if ((id & UDB_INA228_DEVICE_ID_MASK) != UDB_INA228_DEVICE_ID) {
        return UDB_INA228_ERR_ID;
    }

    /* Program CONFIG/ADC_CONFIG, then SHUNT_CAL (datasheet section 8.2.2). */
    status = ina228_write_raw16(dev, UDB_INA228_REG_CONFIG, config_word);
    if (status != UDB_INA228_OK) {
        return status;
    }
    status = ina228_write_raw16(dev, UDB_INA228_REG_ADC_CONFIG, adc_config_word);
    if (status != UDB_INA228_OK) {
        return status;
    }
    status = ina228_write_raw16(dev, UDB_INA228_REG_SHUNT_CAL, (uint16_t)cal);
    if (status != UDB_INA228_OK) {
        return status;
    }

    dev->config = config_word;
    dev->adc_config = adc_config_word;
    dev->shunt_cal = (uint16_t)cal;
    dev->shunt_uohm = config->shunt_uohm;
    dev->max_current_ma = config->max_current_ma;
    dev->current_lsb_ua = (uint32_t)lsb_ua;
    dev->adc_range = config->adc_range;
    dev->initialized = true;
    return UDB_INA228_OK;
}

udb_ina228_status_t udb_ina228_read_manufacturer_id(const udb_ina228_t *dev,
                                                    uint16_t *id) {
    if (!device_ready(dev) || id == NULL) {
        return UDB_INA228_ERR_ARG;
    }
    return ina228_read_raw16(dev, UDB_INA228_REG_MANUFACTURER_ID, id);
}

udb_ina228_status_t udb_ina228_read_device_id(const udb_ina228_t *dev, uint16_t *id) {
    if (!device_ready(dev) || id == NULL) {
        return UDB_INA228_ERR_ARG;
    }
    return ina228_read_raw16(dev, UDB_INA228_REG_DEVICE_ID, id);
}

udb_ina228_status_t udb_ina228_read_shunt_voltage_uv(const udb_ina228_t *dev,
                                                     int32_t *microvolts) {
    if (!device_ready(dev) || microvolts == NULL) {
        return UDB_INA228_ERR_ARG;
    }
    uint32_t raw24 = 0;
    udb_ina228_status_t status = ina228_read_raw24(dev, UDB_INA228_REG_VSHUNT, &raw24);
    if (status != UDB_INA228_OK) {
        return status;
    }
    int32_t raw = sign_extend20(raw24);
    uint64_t magnitude = magnitude_i64((int64_t)raw);
    uint64_t uv;
    if (dev->adc_range == UDB_INA228_ADC_RANGE_40_96MV) {
        /* 78.125 nV/LSB = 5/64 uV/LSB, rounded half away from zero. */
        uv = (magnitude * 5u + 32u) / 64u;
    } else {
        /* 312.5 nV/LSB = 5/16 uV/LSB, rounded half away from zero. */
        uv = (magnitude * 5u + 8u) / 16u;
    }
    if (uv > (uint64_t)INT32_MAX) {
        return UDB_INA228_ERR_RANGE;
    }
    *microvolts = (raw < 0) ? -(int32_t)uv : (int32_t)uv;
    return UDB_INA228_OK;
}

udb_ina228_status_t udb_ina228_read_bus_voltage_mv(const udb_ina228_t *dev,
                                                   uint32_t *millivolts) {
    if (!device_ready(dev) || millivolts == NULL) {
        return UDB_INA228_ERR_ARG;
    }
    uint32_t raw24 = 0;
    udb_ina228_status_t status = ina228_read_raw24(dev, UDB_INA228_REG_VBUS, &raw24);
    if (status != UDB_INA228_OK) {
        return status;
    }
    /* 20-bit value in bits 23:4; 195.3125 uV/LSB = 25/128 mV/LSB. */
    uint32_t raw20 = raw24 >> 4;
    uint64_t mv = ((uint64_t)raw20 * 25u + 64u) / 128u;
    if (mv > UINT32_MAX) {
        return UDB_INA228_ERR_RANGE;
    }
    *millivolts = (uint32_t)mv;
    return UDB_INA228_OK;
}

udb_ina228_status_t udb_ina228_read_current_ma(const udb_ina228_t *dev,
                                               int32_t *milliamps) {
    if (!device_ready(dev) || milliamps == NULL) {
        return UDB_INA228_ERR_ARG;
    }
    uint32_t raw24 = 0;
    udb_ina228_status_t status = ina228_read_raw24(dev, UDB_INA228_REG_CURRENT, &raw24);
    if (status != UDB_INA228_OK) {
        return status;
    }
    int32_t raw = sign_extend20(raw24);
    uint64_t ua = magnitude_i64((int64_t)raw) * (uint64_t)dev->current_lsb_ua;
    uint64_t ma = (ua + 500u) / 1000u;
    if (ma > (uint64_t)INT32_MAX) {
        return UDB_INA228_ERR_RANGE;
    }
    *milliamps = (raw < 0) ? -(int32_t)ma : (int32_t)ma;
    return UDB_INA228_OK;
}

udb_ina228_status_t udb_ina228_read_power_mw(const udb_ina228_t *dev,
                                             uint32_t *milliwatts) {
    if (!device_ready(dev) || milliwatts == NULL) {
        return UDB_INA228_ERR_ARG;
    }
    uint32_t raw24 = 0;
    udb_ina228_status_t status = ina228_read_raw24(dev, UDB_INA228_REG_POWER, &raw24);
    if (status != UDB_INA228_OK) {
        return status;
    }
    /* Power [W] = 3.2 x CURRENT_LSB[A] x POWER (Equation 5).
     * mW = raw * 16 * CURRENT_LSB[uA] / 5000, rounded to nearest. */
    uint64_t mw =
        ((uint64_t)raw24 * 16u * (uint64_t)dev->current_lsb_ua + 2500u) / 5000u;
    if (mw > UINT32_MAX) {
        return UDB_INA228_ERR_RANGE;
    }
    *milliwatts = (uint32_t)mw;
    return UDB_INA228_OK;
}

udb_ina228_status_t udb_ina228_read_die_temperature_mc(const udb_ina228_t *dev,
                                                       int32_t *millidegrees_c) {
    if (!device_ready(dev) || millidegrees_c == NULL) {
        return UDB_INA228_ERR_ARG;
    }
    uint16_t raw16 = 0;
    udb_ina228_status_t status = ina228_read_raw16(dev, UDB_INA228_REG_DIETEMP, &raw16);
    if (status != UDB_INA228_OK) {
        return status;
    }
    int32_t raw = (int32_t)(int16_t)raw16;
    /* 7.8125 m degC/LSB = 125/16 m degC/LSB, rounded half away from zero. */
    uint64_t magnitude = magnitude_i64((int64_t)raw);
    uint64_t mc = (magnitude * 125u + 8u) / 16u;
    if (mc > (uint64_t)INT32_MAX) {
        return UDB_INA228_ERR_RANGE;
    }
    *millidegrees_c = (raw < 0) ? -(int32_t)mc : (int32_t)mc;
    return UDB_INA228_OK;
}

udb_ina228_status_t udb_ina228_read_energy_uj(const udb_ina228_t *dev,
                                              uint64_t *microjoules) {
    if (!device_ready(dev) || microjoules == NULL) {
        return UDB_INA228_ERR_ARG;
    }
    uint64_t raw = 0;
    udb_ina228_status_t status = ina228_read_raw40(dev, UDB_INA228_REG_ENERGY, &raw);
    if (status != UDB_INA228_OK) {
        return status;
    }
    /* Energy [J] = 16 x 3.2 x CURRENT_LSB[A] x ENERGY (Equation 6).
     * uJ = raw * 51.2 * CURRENT_LSB[uA] = raw * 256 * CURRENT_LSB[uA] / 5. */
    uint64_t uj = (raw * 256u * (uint64_t)dev->current_lsb_ua + 2u) / 5u;
    *microjoules = uj;
    return UDB_INA228_OK;
}

udb_ina228_status_t udb_ina228_read_charge_uc(const udb_ina228_t *dev,
                                              int64_t *microcoulombs) {
    if (!device_ready(dev) || microcoulombs == NULL) {
        return UDB_INA228_ERR_ARG;
    }
    uint64_t raw = 0;
    udb_ina228_status_t status = ina228_read_raw40(dev, UDB_INA228_REG_CHARGE, &raw);
    if (status != UDB_INA228_OK) {
        return status;
    }
    int64_t signed_raw = sign_extend40(raw);
    /* Charge [C] = CURRENT_LSB[A] x CHARGE (Equation 7); uC = uA x raw. */
    uint64_t magnitude = magnitude_i64(signed_raw);
    if (magnitude > (uint64_t)INT64_MAX / (uint64_t)dev->current_lsb_ua) {
        return UDB_INA228_ERR_RANGE;
    }
    uint64_t uc = magnitude * (uint64_t)dev->current_lsb_ua;
    if (uc > (uint64_t)INT64_MAX) {
        return UDB_INA228_ERR_RANGE;
    }
    *microcoulombs = (signed_raw < 0) ? -(int64_t)uc : (int64_t)uc;
    return UDB_INA228_OK;
}
