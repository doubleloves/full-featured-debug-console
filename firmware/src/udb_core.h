/*
 * udb_core.h - UDB-CTL JSONL protocol core (transport-independent).
 *
 * Feed one request line at a time to udb_core_handle_line(); call
 * udb_core_tick() regularly so telemetry and mechanical SOURCE changes are
 * serviced. All output is emitted as complete JSON objects (no trailing
 * newline) through the emit callback, in this order for a request:
 *
 *   1. the response object, then
 *   2. any events queued while handling the request
 *
 * Blocking commands (measure.read, power.*.cycle, reset.pulse) pump tick
 * internally, so asynchronous events may also be emitted before the response;
 * clients must match responses by id and tolerate events at any point.
 *
 * The core owns no dynamic memory and no hardware knowledge beyond udb_hal.h.
 */
#ifndef UDB_CORE_H
#define UDB_CORE_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "udb_hal.h"
#include "udb_json.h"

#define UDB_FW_VERSION "0.1.0"
#define UDB_PROTOCOL_VERSION "UDB-CTL/1"

/* Maximum request line length in bytes (excluding LF). Longer lines are
 * rejected with E_ARG and never parsed. */
#define UDB_LINE_MAX 1024

/* Response/result buffers. These are compile-time limits; requests stay far
 * below them in normal use. */
#define UDB_RESULT_MAX 896
#define UDB_RESPONSE_MAX 1024

/* Deferred event queue. Bursts beyond this are possible only with a very
 * slow consumer; the oldest event is dropped first. */
#define UDB_EVENT_QUEUE_MAX 8
#define UDB_EVENT_LINE_MAX 384

/* Defaults applied at init (hardware outputs themselves default OFF). */
#define UDB_DEFAULT_TARGET_MV 3300u
#define UDB_DEFAULT_TARGET_ILIM_MA 2000u
#define UDB_DEFAULT_MEASURE_INTERVAL_MS 100u
#define UDB_DEFAULT_CYCLE_OFF_MS 100u
#define UDB_DEFAULT_CYCLE_SETTLE_MS 0u

/* Target current limit range (v0.8/v0.9 baseline; eFuse at 3 A is the hard
 * backstop, 3 A is not a continuous rating). */
#define UDB_TARGET_ILIM_MIN_MA 500u
#define UDB_TARGET_ILIM_MAX_MA 3000u

/* External-supply auto-range hysteresis thresholds (v0.8 baseline). */
#define UDB_EXT_RANGE_LOW_BELOW_MA 20u  /* HIGH -> LOW when current < 20 mA */
#define UDB_EXT_RANGE_HIGH_ABOVE_MA 30u /* LOW -> HIGH when current > 30 mA */

/* Local buzzer beep range/default (v0.5 core command). */
#define UDB_BUZZER_MS_MAX 5000u
#define UDB_BUZZER_HZ_MIN 2000u
#define UDB_BUZZER_HZ_MAX 4000u
#define UDB_BUZZER_HZ_DEFAULT 2700u

/* Software overcurrent protection (partial substitute for the unplaced
 * eFuse/PTC): checked at this interval while an output is on. */
#define UDB_FAULT_CHECK_INTERVAL_MS 100u
#define UDB_EXT_CURRENT_MAX_MA 5000u

/* Reading the external supply has no meaningful semantics while OFF, so auto
 * range only adapts while the external output is ON; it starts on HIGH. */

typedef enum {
    UDB_CMD_OK = 0,
    UDB_CMD_ERROR
} udb_cmd_status_t;

/* Emit one complete JSON object (no newline). Must not free/retain pointers
 * past return unless copied. */
typedef void (*udb_emit_fn)(void *ctx, const char *line);

/* Local UI key actions, invoked by ui_app.c rather than the JSONL protocol.
 * PWR toggles the target output (same interlocks as power.target.on/off),
 * RESET emits a 20 ms shared nRESET pulse, AUTO toggles the external range
 * mode between auto and high, and BOOT toggles BOOT0. */
typedef enum {
    UDB_UI_ACTION_PWR_TOGGLE = 0,
    UDB_UI_ACTION_RESET_PULSE,
    UDB_UI_ACTION_AUTO_TOGGLE,
    UDB_UI_ACTION_BOOT_TOGGLE,
    UDB_UI_ACTION_COUNT
} udb_ui_action_t;

typedef struct {
    const udb_hal_t *hal;

    /* Last observed SOURCE position (authoritative read is hal->source). */
    udb_source_t source;

    /* Target supply configuration and logical switch state. */
    uint32_t target_mv;
    uint32_t target_ilim_ma;
    bool target_on;

    /* Last successfully applied target-control boot straps (BOOT0/BOOT1). */
    bool boot0;
    bool boot1;

    /* Local buzzer: non-blocking beep ends when the clock reaches
     * buzzer_off_ms (buzzer_ms is the requested duration). */
    bool buzzer_active;
    uint32_t buzzer_off_ms;
    uint32_t buzzer_hz;
    uint32_t buzzer_ms;

    /* External supply state. ext_range is the currently selected shunt. */
    bool ext_on;
    udb_range_mode_t range_mode;
    udb_range_t ext_range;

    /* Latched software overcurrent faults and next protection check time. */
    bool target_fault;
    bool ext_fault;
    uint32_t fault_next_ms;

    /* GPIO state: bit n of gpio_dir[port] is 1 when channel n is an output;
     * gpio_out[port] holds the last value written. */
    uint8_t gpio_dir[2];
    uint8_t gpio_out[2];

    /* Telemetry subscription. mask bit i corresponds to channel enum i. */
    bool telemetry_active;
    uint32_t telemetry_interval_ms;
    uint32_t telemetry_next_ms;
    uint8_t telemetry_mask;
    uint8_t telemetry_count;
    uint8_t telemetry_order[3];

    /* Deferred event ring (formatted JSON lines). */
    char events[UDB_EVENT_QUEUE_MAX][UDB_EVENT_LINE_MAX];
    uint8_t ev_head;
    uint8_t ev_count;

    /* Scratch storage, kept in the core so request handlers and event
     * formatting stay off the small RP2040 stack. */
    udb_json_doc_t doc;
    char result[UDB_RESULT_MAX];
    char response[UDB_RESPONSE_MAX];
    char scratch[UDB_EVENT_LINE_MAX]; /* event-building scratch, single-threaded */
} udb_core_t;

/* Reset state, read SOURCE, force both outputs OFF via the HAL, and drop
 * telemetry. The HAL must already be initialised with safe pin states. */
void udb_core_init(udb_core_t *core, const udb_hal_t *hal);

/*
 * Handle one JSONL request line. `line` need not be NUL-terminated and may
 * include a trailing CR/LF (stripped). Blank/whitespace-only lines are
 * ignored (no response). Emits the response and any events through `emit`.
 * Safe to call with malformed input; never crashes on bad JSON.
 */
void udb_core_handle_line(udb_core_t *core, const char *line, size_t len,
                          udb_emit_fn emit, void *ctx);

/*
 * Advance time-dependent behaviour:
 *   - detect mechanical SOURCE changes and enforce output interlocks
 *   - emit telemetry.sample when due
 *   - flush queued events
 * Call frequently from the main loop; blocking commands call it internally.
 */
void udb_core_tick(udb_core_t *core, udb_emit_fn emit, void *ctx);

/*
 * Perform a local UI key action. Returns true when the action succeeded and
 * emits any resulting power.state events through `emit` (when non-NULL).
 * PWR/AUTO use the same SOURCE/VTREF/fault interlocks as the protocol
 * commands; BOOT leaves core->boot0 unchanged on HAL failure. RESET blocks for
 * 20 ms and pumps events/tick while the shared nRESET gate is asserted.
 */
bool udb_core_ui_action(udb_core_t *core, udb_ui_action_t action,
                        udb_emit_fn emit, void *ctx);

/*
 * Same as udb_core_ui_action(), but when `error_code` is non-NULL it receives
 * NULL on success or a static error code string on failure (for example
 * "E_STATE", "E_SAFETY", "E_HW" or "E_ARG") so the local UI can show why a
 * key action was rejected. The string must not be freed by the caller.
 */
bool udb_core_ui_action_ex(udb_core_t *core, udb_ui_action_t action,
                           udb_emit_fn emit, void *ctx,
                           const char **error_code);

#endif /* UDB_CORE_H */
