/*
 * udb_hal.h - hardware abstraction boundary for the UDB-CTL core.
 *
 * udb_core.c owns the protocol state machine and safety rules; everything that
 * touches pins, ADCs, I2C expanders or time goes through this vtable. The same
 * core is compiled twice:
 *   - firmware: linked with hal_pico.c (RP2040) in a Pico SDK build
 *   - host tests: linked with host/hal_mock.c (deterministic simulation)
 *
 * Contract for implementations:
 *   - All functions are non-blocking except delay_ms().
 *   - target_set()/target_on()/target_off()/ext_on()/ext_off()/
 *     ext_range_set()/gpio_*()/boot_set()/reset_*()/buzzer_*()/ui_inputs()
 *     return 0 on success, non-zero on hardware failure (surfaced as E_HW).
 *   - measure() returns 0 and fills *out on success, non-zero if the channel
 *     is unavailable (measure.read -> E_HW, telemetry -> null).
 *   - The implementation must power up with target and ext outputs OFF and
 *     every GPIO input/high-Z. udb_core_init() additionally calls
 *     target_off()/ext_off() as belt-and-braces.
 *   - source() is the authoritative mechanical SOURCE switch position; it is
 *     read-only for software. Unknown/contradictory pin states map to OFF.
 *   - target_on()/ext_on() only operate the power switch. The core enforces
 *     the SOURCE interlock and VTREF check before calling them.
 */
#ifndef UDB_HAL_H
#define UDB_HAL_H

#include <stdbool.h>
#include <stdint.h>

typedef enum {
    UDB_SOURCE_OFF = 0,
    UDB_SOURCE_INT = 1,
    UDB_SOURCE_EXT = 2
} udb_source_t;

typedef enum {
    UDB_CHANNEL_TARGET = 0,
    UDB_CHANNEL_EXT = 1,
    UDB_CHANNEL_PD = 2
} udb_channel_t;

typedef enum {
    UDB_RANGE_LOW = 0,  /* 1 ohm shunt, low current range */
    UDB_RANGE_HIGH = 1  /* 10 mohm shunt, high current range */
} udb_range_t;

typedef enum {
    UDB_RANGE_MODE_AUTO = 0, /* 30/20 mA hysteresis, starts on HIGH */
    UDB_RANGE_MODE_HIGH = 1  /* force HIGH range */
} udb_range_mode_t;

typedef enum {
    UDB_PORT_CTRL = 0, /* J12 GPIO0-3 via MCP23017 */
    UDB_PORT_EXP = 1   /* J14 GPIO0-3 via RP2040 */
} udb_port_t;

typedef enum {
    UDB_DIR_IN = 0,
    UDB_DIR_OUT = 1
} udb_dir_t;

typedef struct {
    uint32_t mv;
    uint32_t ma;
    uint32_t mw;
    udb_range_t range; /* valid for UDB_CHANNEL_EXT; ignored otherwise */
} udb_sample_t;

typedef struct udb_hal {
    void *ctx;

    /* Human-readable unit serial, e.g. "UDB1-MOCK" or "UDB1-0011223344556677". */
    const char *serial;

    /* Monotonic milliseconds since boot (wraps allowed; core uses 32-bit diffs). */
    uint32_t (*now_ms)(void *ctx);
    void (*delay_ms)(void *ctx, uint32_t ms);

    /* Mechanical SOURCE selector. Software can never change it. */
    udb_source_t (*source)(void *ctx);

    /* Target supply (UDB-1: 1.8/3.3/5 V, current limit 500..3000 mA). */
    int (*target_set)(void *ctx, uint32_t mv, uint32_t ilim_ma);
    int (*target_on)(void *ctx);
    int (*target_off)(void *ctx); /* off + discharge */
    bool (*vtref_present)(void *ctx); /* external VTREF detected (back-power guard) */

    /* External supply path (0-30 V / 5 A, high-side switch + dual shunt). */
    int (*ext_on)(void *ctx);
    int (*ext_off)(void *ctx);
    int (*ext_range_set)(void *ctx, udb_range_t range);

    /* INA-style measurement snapshot for one channel. */
    int (*measure)(void *ctx, udb_channel_t channel, udb_range_t range, udb_sample_t *out);

    /* Target control (TARGET_CTRL page): BOOT0/BOOT1 straps and the open-drain
     * nRESET gate. reset_assert() pulls target nRESET low; reset_release()
     * turns the gate off so the target-side pull-up releases nRESET. These are
     * safe when VTREF_CTRL is absent (power-off isolation), and are not gated
     * on a VTREF_CTRL sense because the current hardware has no such sense. */
    int (*boot_set)(void *ctx, bool boot0, bool boot1);
    int (*reset_assert)(void *ctx);
    int (*reset_release)(void *ctx);

    /* Local UI buzzer (UI page: GPIO16 BUZZER_CTRL -> Q21 low-side switch).
     * buzzer_start() emits a square wave at hz; buzzer_stop() silences it and
     * leaves the switch off. The core times the non-blocking beep. */
    int (*buzzer_start)(void *ctx, uint32_t hz);
    int (*buzzer_stop)(void *ctx);

    /* Local UI inputs from U57: keys_pressed bit0..4 = PWR/RST/MENU/BOOT/AUTO
     * (1 = pressed, active-low keys with pull-ups); in_c bit0..3 = IN_C1..4 raw
     * comparator levels. Used by selftest and the future local UI. */
    int (*ui_inputs)(void *ctx, uint8_t *keys_pressed, uint8_t *in_c);

    /* J12 "ctrl" (MCP23017) / J14 "exp" (RP2040) GPIO0-3. */
    int (*gpio_config)(void *ctx, udb_port_t port, uint8_t channel, udb_dir_t dir);
    int (*gpio_write)(void *ctx, udb_port_t port, uint8_t channel, bool value);
    int (*gpio_read)(void *ctx, udb_port_t port, uint8_t channel, bool *value);
} udb_hal_t;

#endif /* UDB_HAL_H */
