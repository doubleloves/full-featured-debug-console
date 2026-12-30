/*
 * udb_ina228.h - TI INA228 85 V, 20-bit power/energy/charge monitor driver.
 *
 * Register-level driver over udb_i2c.h. Parameterised (bus, 7-bit address,
 * shunt, expected maximum current, ADC range); no board address or pin wiring
 * is assumed. Intended for the UDB-1 external-supply monitors (10 mOhm high
 * range and 1 Ohm low range); it is NOT wired into hal_pico.c in this
 * milestone.
 *
 * Datasheet: TI INA228, SLYS021A (revised May 2022). All equations below are
 * from that document (sections 7.6.1 and 8.1.2).
 *
 * Register map (all registers big-endian on the wire):
 *   0x00 CONFIG       16-bit   RST(15) RSTACC(14) CONVDLY(13:6) TEMPCOMP(5) ADCRANGE(4)
 *   0x01 ADC_CONFIG   16-bit   MODE(15:12) VBUSCT(11:9) VSHCT(8:6) VTCT(5:3) AVG(2:0)
 *   0x02 SHUNT_CAL    16-bit   bit15 reserved, bits14:0 SHUNT_CAL
 *   0x03 SHUNT_TEMPCO 16-bit   (not written by this driver)
 *   0x04 VSHUNT       24-bit   bits23:4 = signed 20-bit; 312.5 nV/LSB (ADCRANGE=0)
 *                                                        or 78.125 nV/LSB (ADCRANGE=1)
 *   0x05 VBUS         24-bit   bits23:4 = 20-bit; 195.3125 uV/LSB
 *   0x06 DIETEMP      16-bit   signed; 7.8125 m degC/LSB
 *   0x07 CURRENT      24-bit   bits23:4 = signed 20-bit; x CURRENT_LSB
 *   0x08 POWER        24-bit   unsigned; 3.2 x CURRENT_LSB  (Equation 5)
 *   0x09 ENERGY       40-bit   unsigned; 16 x 3.2 x CURRENT_LSB (Equation 6)
 *   0x0A CHARGE       40-bit   signed; CURRENT_LSB (Equation 7)
 *   0x0B DIAG_ALRT    16-bit   (not used)
 *   0x3E MANUFACTURER_ID = 0x5449
 *   0x3F DEVICE_ID       DIEID(15:4) = 0x228, REV_ID(3:0); reset 0x2281
 *
 * 20-bit alignment: VSHUNT, VBUS and CURRENT store the 20-bit converter result
 * in bits 23:4 of a 24-bit register; bits 3:0 are reserved/zero. The driver
 * reads 3 bytes, right-shifts by 4 and sign-extends the 20-bit signed fields
 * (VSHUNT, CURRENT). POWER is a full 24-bit unsigned result, not left-justified.
 *
 * Calibration (datasheet Equations 2 and 3):
 *   CURRENT_LSB[A] = Maximum Expected Current / 2^19
 *   SHUNT_CAL = 13107.2e6 x CURRENT_LSB[A] x R_SHUNT[ohm]
 *             = 131072 x CURRENT_LSB[uA] x R_SHUNT[uOhm] / 10^7
 *   SHUNT_CAL must be multiplied by 4 when ADCRANGE = 1 (+/-40.96 mV).
 *   CURRENT_LSB [A] = CURRENT_LSB x CURRENT        (Equation 4)
 *   Power [W]       = 3.2 x CURRENT_LSB x POWER    (Equation 5)
 *   Energy [J]      = 16 x 3.2 x CURRENT_LSB x ENERGY (Equation 6)
 *   Charge [C]      = CURRENT_LSB x CHARGE         (Equation 7)
 *
 * To keep the integer arithmetic simple and deterministic, this driver uses a
 * whole-uA CURRENT_LSB: the smallest integer uA value such that the expected
 * maximum current fits the signed 20-bit CURRENT register (<= 524287) and the
 * base SHUNT_CAL is at least 1. The register field is only 15 bits wide
 * (max 32767), so if the resulting base value (x4 for ADCRANGE=1) exceeds
 * 32767 the configuration is rejected with UDB_INA228_ERR_RANGE; the driver
 * does not use sub-uA LSBs. Examples (verified in the C tests):
 *   10 mOhm / 5 A, range 0: 10 uA, SHUNT_CAL 1311 (0x051F)
 *   10 mOhm / 3 A, range 0:  6 uA, SHUNT_CAL  786 (0x0312)
 *    1 Ohm  / 50 mA, range 0: 1 uA, SHUNT_CAL 13107 (0x3333)
 *   10 mOhm / 4 A, range 1:  8 uA, SHUNT_CAL 4196 (0x1064, base 1049 x 4)
 *    1 uOhm / 1 A, range 0: 39 uA, SHUNT_CAL    1 (0x0001; CAL floor)
 * A 1 Ohm shunt with ADCRANGE=1 would need base 13107 x 4 = 52428 > 32767 and
 * is rejected (use ADCRANGE=0 for the low-range 1 Ohm monitor).
 *
 * CONFIG: this driver writes ADCRANGE and leaves RST, RSTACC, CONVDLY and
 * TEMPCOMP at 0. TEMPCOMP/SHUNT_TEMPCO temperature compensation, soft reset and
 * accumulator reset are not implemented. There is no alert/threshold handling.
 *
 * ADC_CONFIG: MODE, VBUSCT, VSHCT, VTCT and AVG are configurable. The defaults
 * from udb_ina228_default_config() are AVG_16, 1052 us bus/shunt/temp
 * conversion and continuous shunt+bus mode: ADC_CONFIG = 0xBB6A. (Power-on
 * reset is 0xFB68: continuous all, 1052 us, AVG_1.) Init does not wait for the
 * first conversion: callers must allow averaging x sum of active conversion
 * times (default 16 x 2 x 1.052 ms = 33.664 ms for continuous shunt+bus).
 *
 * Init sequence: validate configuration (before any bus traffic), read and
 * verify manufacturer/device IDs (before any write), then write CONFIG,
 * ADC_CONFIG and SHUNT_CAL in that order. A wrong ID is never written to.
 *
 * Energy/charge notes: ENERGY and CHARGE accumulate only in continuous mode
 * and roll over on overflow; they can be cleared with CONFIG.RSTACC (not done
 * here). The driver reads the raw 40-bit registers; ENERGY is unsigned and
 * CHARGE is signed two's complement. Reading them does not clear them.
 */
#ifndef UDB_INA228_H
#define UDB_INA228_H

#include <stdbool.h>
#include <stdint.h>

#include "udb_i2c.h"

#define UDB_INA228_I2C_ADDR_MIN 0x40u
#define UDB_INA228_I2C_ADDR_MAX 0x4Fu

#define UDB_INA228_REG_CONFIG 0x00u
#define UDB_INA228_REG_ADC_CONFIG 0x01u
#define UDB_INA228_REG_SHUNT_CAL 0x02u
#define UDB_INA228_REG_SHUNT_TEMPCO 0x03u
#define UDB_INA228_REG_VSHUNT 0x04u
#define UDB_INA228_REG_VBUS 0x05u
#define UDB_INA228_REG_DIETEMP 0x06u
#define UDB_INA228_REG_CURRENT 0x07u
#define UDB_INA228_REG_POWER 0x08u
#define UDB_INA228_REG_ENERGY 0x09u
#define UDB_INA228_REG_CHARGE 0x0Au
#define UDB_INA228_REG_DIAG_ALRT 0x0Bu
#define UDB_INA228_REG_MANUFACTURER_ID 0x3Eu
#define UDB_INA228_REG_DEVICE_ID 0x3Fu

#define UDB_INA228_MANUFACTURER_ID 0x5449u
/* DIEID = 0x228, REV_ID in bits 3:0; datasheet reset value is 0x2281. */
#define UDB_INA228_DEVICE_ID 0x2280u
#define UDB_INA228_DEVICE_ID_MASK 0xFFF0u

/* Shunt differential full scale. Units: mA * uOhm = nV. */
#define UDB_INA228_FULL_SCALE_NV_RANGE0 163840000u /* +/-163.84 mV */
#define UDB_INA228_FULL_SCALE_NV_RANGE1 40960000u  /* +/-40.96 mV */

/* SHUNT_CAL is a 15-bit field; bit 15 is reserved. */
#define UDB_INA228_SHUNT_CAL_MAX 0x7FFFu

/* Input-validation bounds chosen to keep the integer calibration math sane;
 * they are not INA228 electrical limits beyond the full-scale check. */
#define UDB_INA228_SHUNT_UOHM_MAX 10000000u   /* 10 ohm */
#define UDB_INA228_MAX_CURRENT_MA_MAX 100000u /* 100 A */

typedef enum {
    UDB_INA228_OK = 0,
    UDB_INA228_ERR_ARG = -1,   /* NULL/bad argument, bad address, bad enum */
    UDB_INA228_ERR_NACK = -2,  /* device did not acknowledge */
    UDB_INA228_ERR_I2C = -3,   /* other I2C bus error (timeout/bus) */
    UDB_INA228_ERR_RANGE = -4, /* configuration or value out of range */
    UDB_INA228_ERR_ID = -5     /* unexpected manufacturer/device ID */
} udb_ina228_status_t;

/* CONFIG.ADCRANGE: shunt full-scale range and shunt-voltage LSB. */
typedef enum {
    UDB_INA228_ADC_RANGE_163_84MV = 0, /* ADCRANGE=0, 312.5 nV/LSB, SHUNT_CAL x1 */
    UDB_INA228_ADC_RANGE_40_96MV = 1   /* ADCRANGE=1, 78.125 nV/LSB, SHUNT_CAL x4 */
} udb_ina228_adc_range_t;

/* ADC_CONFIG.AVG [2:0]. */
typedef enum {
    UDB_INA228_AVG_1 = 0,
    UDB_INA228_AVG_4 = 1,
    UDB_INA228_AVG_16 = 2,
    UDB_INA228_AVG_64 = 3,
    UDB_INA228_AVG_128 = 4,
    UDB_INA228_AVG_256 = 5,
    UDB_INA228_AVG_512 = 6,
    UDB_INA228_AVG_1024 = 7
} udb_ina228_avg_t;

/* ADC_CONFIG.VBUSCT [11:9] / VSHCT [8:6] / VTCT [5:3]. */
typedef enum {
    UDB_INA228_CONV_50US = 0,
    UDB_INA228_CONV_84US = 1,
    UDB_INA228_CONV_150US = 2,
    UDB_INA228_CONV_280US = 3,
    UDB_INA228_CONV_540US = 4,
    UDB_INA228_CONV_1052US = 5,
    UDB_INA228_CONV_2074US = 6,
    UDB_INA228_CONV_4120US = 7
} udb_ina228_conv_time_t;

/* ADC_CONFIG.MODE [15:12] (datasheet Table 7-6). */
typedef enum {
    UDB_INA228_MODE_SHUTDOWN = 0x0,
    UDB_INA228_MODE_TRIGGERED_BUS = 0x1,
    UDB_INA228_MODE_TRIGGERED_SHUNT = 0x2,
    UDB_INA228_MODE_TRIGGERED_SHUNT_BUS = 0x3,
    UDB_INA228_MODE_TRIGGERED_TEMP = 0x4,
    UDB_INA228_MODE_TRIGGERED_TEMP_BUS = 0x5,
    UDB_INA228_MODE_TRIGGERED_TEMP_SHUNT = 0x6,
    UDB_INA228_MODE_TRIGGERED_ALL = 0x7,
    UDB_INA228_MODE_SHUTDOWN_ALT = 0x8,
    UDB_INA228_MODE_CONTINUOUS_BUS = 0x9,
    UDB_INA228_MODE_CONTINUOUS_SHUNT = 0xA,
    UDB_INA228_MODE_CONTINUOUS_SHUNT_BUS = 0xB,
    UDB_INA228_MODE_CONTINUOUS_TEMP = 0xC,
    UDB_INA228_MODE_CONTINUOUS_TEMP_BUS = 0xD,
    UDB_INA228_MODE_CONTINUOUS_TEMP_SHUNT = 0xE,
    UDB_INA228_MODE_CONTINUOUS_ALL = 0xF
} udb_ina228_mode_t;

typedef struct {
    uint32_t shunt_uohm;                        /* shunt resistance in uOhm */
    uint32_t max_current_ma;                    /* largest expected current in mA */
    udb_ina228_adc_range_t adc_range;           /* CONFIG.ADCRANGE */
    udb_ina228_avg_t averaging;                 /* ADC_CONFIG.AVG */
    udb_ina228_conv_time_t bus_conversion_time; /* ADC_CONFIG.VBUSCT */
    udb_ina228_conv_time_t shunt_conversion_time; /* ADC_CONFIG.VSHCT */
    udb_ina228_conv_time_t temp_conversion_time;  /* ADC_CONFIG.VTCT */
    udb_ina228_mode_t mode;                     /* ADC_CONFIG.MODE */
} udb_ina228_config_t;

typedef struct {
    const udb_i2c_bus_t *bus;
    uint8_t addr7;
    bool initialized;
    uint16_t config;       /* CONFIG register value written by init */
    uint16_t adc_config;   /* ADC_CONFIG register value written by init */
    uint16_t shunt_cal;    /* SHUNT_CAL register value written by init */
    uint32_t shunt_uohm;
    uint32_t max_current_ma;
    uint32_t current_lsb_ua; /* CURRENT_LSB in uA; CURRENT register LSB */
    udb_ina228_adc_range_t adc_range;
} udb_ina228_t;

/*
 * Defaults: ADCRANGE=0 (+/-163.84 mV), AVG_16, 1052 us bus/shunt/temp
 * conversion, continuous shunt+bus mode -> ADC_CONFIG = 0xBB6A, CONFIG = 0.
 * Returns UDB_INA228_ERR_ARG if config is NULL.
 */
udb_ina228_status_t udb_ina228_default_config(udb_ina228_config_t *config,
                                              uint32_t shunt_uohm,
                                              uint32_t max_current_ma);

/*
 * Validate configuration, verify IDs, write CONFIG, ADC_CONFIG and SHUNT_CAL.
 * Returns OK, ERR_ARG, ERR_RANGE, ERR_ID, ERR_NACK or ERR_I2C.
 * On failure *dev is left with initialized=false. Configuration errors are
 * detected before any bus transaction; ID errors before any write.
 */
udb_ina228_status_t udb_ina228_init(udb_ina228_t *dev, const udb_i2c_bus_t *bus,
                                    uint8_t addr7, const udb_ina228_config_t *config);

/* Raw 16-bit ID registers (manufacturer 0x5449; die ID 0x2280/0x2281). */
udb_ina228_status_t udb_ina228_read_manufacturer_id(const udb_ina228_t *dev,
                                                    uint16_t *id);
udb_ina228_status_t udb_ina228_read_device_id(const udb_ina228_t *dev, uint16_t *id);

/* Shunt voltage: signed 20-bit, 312.5 nV/LSB (range 0) or 78.125 nV/LSB
 * (range 1); returned in uV rounded to nearest (half away from zero). */
udb_ina228_status_t udb_ina228_read_shunt_voltage_uv(const udb_ina228_t *dev,
                                                     int32_t *microvolts);

/* Bus voltage: 20-bit, 195.3125 uV/LSB; returned in mV rounded to nearest. */
udb_ina228_status_t udb_ina228_read_bus_voltage_mv(const udb_ina228_t *dev,
                                                   uint32_t *millivolts);

/* Current: signed 20-bit result x CURRENT_LSB; returned in mA rounded to
 * nearest (half away from zero). */
udb_ina228_status_t udb_ina228_read_current_ma(const udb_ina228_t *dev,
                                               int32_t *milliamps);

/* Power: unsigned 24-bit result x 3.2 x CURRENT_LSB; returned in mW rounded
 * to nearest. */
udb_ina228_status_t udb_ina228_read_power_mw(const udb_ina228_t *dev,
                                             uint32_t *milliwatts);

/* Die temperature: signed 16-bit, 7.8125 m degC/LSB; returned in m degC
 * rounded to nearest (half away from zero). */
udb_ina228_status_t udb_ina228_read_die_temperature_mc(const udb_ina228_t *dev,
                                                       int32_t *millidegrees_c);

/* Energy: unsigned 40-bit accumulator x 16 x 3.2 x CURRENT_LSB; returned in
 * uJ rounded to nearest. Accumulates only in continuous mode. */
udb_ina228_status_t udb_ina228_read_energy_uj(const udb_ina228_t *dev,
                                              uint64_t *microjoules);

/* Charge: signed 40-bit accumulator x CURRENT_LSB; returned in uC exactly.
 * Accumulates only in continuous mode; two's complement. */
udb_ina228_status_t udb_ina228_read_charge_uc(const udb_ina228_t *dev,
                                              int64_t *microcoulombs);

#endif /* UDB_INA228_H */
