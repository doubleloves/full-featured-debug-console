/*
 * hal_mock.h - deterministic in-memory HAL + controls for host tests.
 *
 * The mock is deliberately simple and fully deterministic: it has a virtual
 * millisecond clock that only moves when delay_ms() is called or the harness
 * "advances" time. Measurements are derived from a few simulated loads:
 *
 *   target: mv = target_on ? target_mv : 0,  ma = target_on ? target_load_ma : 0
 *   ext:    mv = ext_on ? ext_mv : 0,        ma = ext_on ? min(ext_load_ma, range_limit) : 0
 *   pd:     mv = pd_mv,                      ma = min(pd_load_ma, 5000)
 *   mw = mv * ma / 1000 (integer)
 *
 * external range limits: LOW = 50 mA, HIGH = 5000 mA. Reading an overloaded
 * low range clamps, exactly like a real shunt/amplifier would, which lets the
 * tests exercise the automatic range hysteresis.
 *
 * Only the host harness (host/main.c) uses the controls; the protocol core
 * never sees them.
 */
#ifndef UDB_HAL_MOCK_H
#define UDB_HAL_MOCK_H

#include <stdbool.h>
#include <stdint.h>

#include "udb_hal.h"

#define UDB_MOCK_SERIAL "UDB1-MOCK"
#define UDB_MOCK_EXT_LOW_RANGE_LIMIT_MA 50u
#define UDB_MOCK_EXT_HIGH_RANGE_LIMIT_MA 5000u
#define UDB_MOCK_PD_LIMIT_MA 5000u

typedef enum {
    UDB_MOCK_FAIL_TARGET_SET = 0,
    UDB_MOCK_FAIL_TARGET_ON,
    UDB_MOCK_FAIL_TARGET_OFF,
    UDB_MOCK_FAIL_EXT_ON,
    UDB_MOCK_FAIL_EXT_OFF,
    UDB_MOCK_FAIL_EXT_RANGE_SET,
    UDB_MOCK_FAIL_MEASURE,
    UDB_MOCK_FAIL_GPIO,
    UDB_MOCK_FAIL_BOOT,
    UDB_MOCK_FAIL_RESET,
    UDB_MOCK_FAIL_BUZZER,
    UDB_MOCK_FAIL_UI,
    UDB_MOCK_FAIL_COUNT
} udb_mock_fail_t;

typedef struct {
    uint32_t now_ms;
    udb_source_t source;
    bool vtref;

    bool target_on;
    uint32_t target_mv;
    uint32_t target_ilim_ma;
    uint32_t target_load_ma;

    bool ext_on;
    udb_range_t ext_range;
    uint32_t ext_mv;
    uint32_t ext_load_ma;

    uint32_t pd_mv;
    uint32_t pd_load_ma;

    /* Target-control straps and open-drain nRESET gate state. */
    bool boot0;
    bool boot1;
    bool reset_asserted;
    bool buzzer_on;
    uint32_t buzzer_hz;
    uint8_t keys_pressed; /* bit0..4 = PWR/RST/MENU/BOOT/AUTO, 1 = pressed */
    uint8_t in_c;         /* bit0..3 = IN_C1..4 raw levels */

    /* [port][channel]; true dir means output. */
    bool gpio_dir[2][4];
    bool gpio_out[2][4];
    bool gpio_in[2][4];

    uint32_t fail_mask;
} udb_mock_t;

/* Reset all mock state to safe defaults (outputs off, SOURCE off). */
void udb_mock_init(udb_mock_t *mock);

/* Fill an udb_hal_t vtable that points at `mock`. */
void udb_mock_hal_init(udb_mock_t *mock, udb_hal_t *hal);

/* Enable/disable a failure injection by name; returns false for unknown. */
bool udb_mock_set_fail(udb_mock_t *mock, const char *name, bool enabled);

#endif /* UDB_HAL_MOCK_H */
