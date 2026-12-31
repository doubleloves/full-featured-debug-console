/*
 * udb_core.c - UDB-CTL JSONL protocol core, state machine and safety rules.
 *
 * Protocol baseline: docs/report_v0.5.html section 6 (JSONL framing, command
 * set, events, error codes), with the v0.8/v0.9 power-limit extensions:
 *   - power.target.set ilim_ma 500..3000 mA (default 2000)
 *   - external supply 0..30 V / 5 A, auto range 30/20 mA hysteresis
 *
 * Implemented commands (first firmware milestone):
 *   info
 *   power.target.set / on / off / cycle
 *   power.ext.on / off / cycle, power.ext.range.set
 *   measure.read
 *   gpio.config / write / read
 *   telemetry.start / stop
 *
 * Safety/state rules enforced here (not in the HAL):
 *   - Outputs default OFF.
 *   - power.target.on and power.target.cycle require SOURCE=INT.
 *   - power.ext.on and power.ext.cycle require SOURCE=EXT.
 *   - SOURCE is read-only and mechanical; when it moves away from the selected
 *     position the corresponding output is switched off immediately.
 *   - power.target.set is refused while the target output is ON.
 *   - power.target.on/cycle are refused (E_SAFETY) when external VTREF is
 *     detected (back-power guard).
 *   - range modes: only "auto" and "high"; auto starts on HIGH, HIGH->LOW when
 *     current < 20 mA, LOW->HIGH when current > 30 mA (hysteresis), and only
 *     while the external output is ON.
 *   - GPIOs default to inputs; writes require an output configuration.
 *   - off commands are always accepted (turn-off is a safe operation) and are
 *     idempotent; on commands are idempotent while already on.
 *
 * Error-code mapping (documented in firmware/README.md):
 *   E_ARG    malformed JSON, bad id, missing/wrong-typed field, invalid enum
 *   E_RANGE  numeric value outside its permitted range/set
 *   E_STATE  command not permitted in current state/SOURCE
 *   E_SAFETY VTREF back-power interlock
 *   E_HW     HAL failure (or measurement failure)
 *   E_UNKNOWN unknown command
 */
#include "udb_core.h"

#include <inttypes.h>
#include <stdio.h>
#include <string.h>

#define UDB_SOURCE_STR_OFF "off"
#define UDB_SOURCE_STR_INT "int"
#define UDB_SOURCE_STR_EXT "ext"

typedef struct {
    const char *code;
    const char *message;
} udb_error_t;

static bool fail(udb_error_t *err, const char *code, const char *message) {
    err->code = code;
    err->message = message;
    return false;
}

/* -------------------------------------------------------------------------- */
/* Small formatting helpers                                                   */
/* -------------------------------------------------------------------------- */

static const char *json_bool(bool value) {
    return value ? "true" : "false";
}

static const char *source_name(udb_source_t source) {
    switch (source) {
        case UDB_SOURCE_INT:
            return UDB_SOURCE_STR_INT;
        case UDB_SOURCE_EXT:
            return UDB_SOURCE_STR_EXT;
        case UDB_SOURCE_OFF:
        default:
            return UDB_SOURCE_STR_OFF;
    }
}

static const char *range_name(udb_range_t range) {
    return (range == UDB_RANGE_LOW) ? "low" : "high";
}

static const char *range_mode_name(udb_range_mode_t mode) {
    return (mode == UDB_RANGE_MODE_AUTO) ? "auto" : "high";
}

static const char *channel_name(udb_channel_t channel) {
    switch (channel) {
        case UDB_CHANNEL_TARGET:
            return "target";
        case UDB_CHANNEL_EXT:
            return "ext";
        case UDB_CHANNEL_PD:
            return "pd";
        default:
            return "unknown";
    }
}

static bool parse_channel(const char *text, udb_channel_t *out) {
    if (strcmp(text, "target") == 0) {
        *out = UDB_CHANNEL_TARGET;
    } else if (strcmp(text, "ext") == 0) {
        *out = UDB_CHANNEL_EXT;
    } else if (strcmp(text, "pd") == 0) {
        *out = UDB_CHANNEL_PD;
    } else {
        return false;
    }
    return true;
}

static const char *port_name(udb_port_t port) {
    return (port == UDB_PORT_CTRL) ? "ctrl" : "exp";
}

static bool parse_port(const char *text, udb_port_t *out) {
    if (strcmp(text, "ctrl") == 0) {
        *out = UDB_PORT_CTRL;
    } else if (strcmp(text, "exp") == 0) {
        *out = UDB_PORT_EXP;
    } else {
        return false;
    }
    return true;
}

static const char *dir_name(udb_dir_t dir) {
    return (dir == UDB_DIR_OUT) ? "out" : "in";
}

static bool parse_dir(const char *text, udb_dir_t *out) {
    if (strcmp(text, "in") == 0) {
        *out = UDB_DIR_IN;
    } else if (strcmp(text, "out") == 0) {
        *out = UDB_DIR_OUT;
    } else {
        return false;
    }
    return true;
}

static uint32_t hal_now(const udb_core_t *core) {
    return core->hal->now_ms(core->hal->ctx);
}

/* -------------------------------------------------------------------------- */
/* Deferred event queue                                                       */
/* -------------------------------------------------------------------------- */

static void queue_event(udb_core_t *core, const char *line) {
    if (core->ev_count >= UDB_EVENT_QUEUE_MAX) {
        /* Drop the oldest event; the newest state is the useful one. */
        core->ev_head = (uint8_t)((core->ev_head + 1u) % UDB_EVENT_QUEUE_MAX);
        core->ev_count--;
    }
    uint8_t slot = (uint8_t)((core->ev_head + core->ev_count) % UDB_EVENT_QUEUE_MAX);
    (void)snprintf(core->events[slot], UDB_EVENT_LINE_MAX, "%s", line);
    core->ev_count++;
}

static void flush_events(udb_core_t *core, udb_emit_fn emit, void *ctx) {
    while (core->ev_count > 0) {
        emit(ctx, core->events[core->ev_head]);
        core->ev_head = (uint8_t)((core->ev_head + 1u) % UDB_EVENT_QUEUE_MAX);
        core->ev_count--;
    }
}

static void queue_power_state(udb_core_t *core) {
    char *line = core->scratch;
    (void)snprintf(
        line, UDB_EVENT_LINE_MAX,
        "{\"event\":\"power.state\",\"ts_ms\":%" PRIu32 ",\"data\":{"
        "\"source\":\"%s\",\"target_on\":%s,\"target_mv\":%" PRIu32
        ",\"target_ilim_ma\":%" PRIu32 ",\"ext_on\":%s,"
        "\"ext_range_mode\":\"%s\",\"ext_range\":\"%s\"}}",
        hal_now(core), source_name(core->source), json_bool(core->target_on), core->target_mv,
        core->target_ilim_ma, json_bool(core->ext_on), range_mode_name(core->range_mode),
        range_name(core->ext_range));
    queue_event(core, line);
}

/* -------------------------------------------------------------------------- */
/* SOURCE switch handling                                                     */
/* -------------------------------------------------------------------------- */

static udb_source_t read_source(const udb_core_t *core) {
    udb_source_t source = core->hal->source(core->hal->ctx);
    if (source != UDB_SOURCE_INT && source != UDB_SOURCE_EXT) {
        return UDB_SOURCE_OFF;
    }
    return source;
}

/*
 * The mechanical SOURCE switch wins. If it has moved away from the source that
 * feeds an active output, that output is switched off before anything else is
 * allowed to happen. A power.state event is queued on every SOURCE change.
 */
static void sync_source(udb_core_t *core) {
    udb_source_t source = read_source(core);
    if (source == core->source) {
        return;
    }
    core->source = source;
    if (core->target_on && source != UDB_SOURCE_INT) {
        (void)core->hal->target_off(core->hal->ctx);
        core->target_on = false;
    }
    if (core->ext_on && source != UDB_SOURCE_EXT) {
        (void)core->hal->ext_off(core->hal->ctx);
        core->ext_on = false;
    }
    queue_power_state(core);
}

/* -------------------------------------------------------------------------- */
/* Time / range / telemetry helpers                                           */
/* -------------------------------------------------------------------------- */

/* Wait in <=10 ms slices so telemetry and SOURCE changes stay responsive
 * during blocking commands. */
static void core_wait(udb_core_t *core, uint32_t ms, udb_emit_fn emit, void *ctx) {
    while (ms > 0) {
        uint32_t chunk = (ms > 10u) ? 10u : ms;
        core->hal->delay_ms(core->hal->ctx, chunk);
        ms -= chunk;
        udb_core_tick(core, emit, ctx);
    }
}

/* Stop the local buzzer and clear its non-blocking timer state. */
static void core_buzzer_stop(udb_core_t *core) {
    if (core->hal->buzzer_stop != NULL) {
        (void)core->hal->buzzer_stop(core->hal->ctx);
    }
    core->buzzer_active = false;
    core->buzzer_off_ms = 0;
    core->buzzer_hz = 0;
    core->buzzer_ms = 0;
}

static void core_buzzer_update(udb_core_t *core) {
    if (core->buzzer_active &&
        (int32_t)(hal_now(core) - core->buzzer_off_ms) >= 0) {
        core_buzzer_stop(core);
    }
}

static void queue_fault(udb_core_t *core, const char *channel) {
    char line[UDB_EVENT_LINE_MAX];
    (void)snprintf(line, sizeof(line),
                   "{\"event\":\"fault\",\"ts_ms\":%" PRIu32
                   ",\"data\":{\"code\":\"E_OVERCURRENT\",\"channel\":\"%s\","
                   "\"latched\":true}}",
                   hal_now(core), channel);
    queue_event(core, line);
}

static void trip_target_fault(udb_core_t *core) {
    if (core->target_fault) {
        return;
    }
    (void)core->hal->target_off(core->hal->ctx);
    core->target_on = false;
    core->target_fault = true;
    queue_fault(core, "target");
    queue_power_state(core);
}

static void trip_ext_fault(udb_core_t *core) {
    if (core->ext_fault) {
        return;
    }
    (void)core->hal->ext_off(core->hal->ctx);
    core->ext_on = false;
    core->ext_fault = true;
    queue_fault(core, "ext");
    queue_power_state(core);
}

/* Apply software overcurrent checks to a measured target/ext sample. The
 * target threshold is the configured ilim; ext trips at the 5 A full scale
 * (allowing the host mock's 5000 mA clamp to be treated as an overload). */
static void fault_check_sample(udb_core_t *core, udb_channel_t channel,
                               const udb_sample_t *sample) {
    if (channel == UDB_CHANNEL_TARGET && core->target_on &&
        sample->ma > core->target_ilim_ma) {
        trip_target_fault(core);
    } else if (channel == UDB_CHANNEL_EXT && core->ext_on &&
               sample->ma >= UDB_EXT_CURRENT_MAX_MA) {
        trip_ext_fault(core);
    }
}

/* Periodic protection sample. Always use the HIGH range for the external
 * channel so a low-range reading limit cannot hide a 5 A overload. */
static void fault_check_outputs(udb_core_t *core) {
    if (core->target_on) {
        udb_sample_t sample = {0};
        if (core->hal->measure(core->hal->ctx, UDB_CHANNEL_TARGET,
                               UDB_RANGE_HIGH, &sample) == 0) {
            fault_check_sample(core, UDB_CHANNEL_TARGET, &sample);
        }
    }
    if (core->ext_on) {
        udb_sample_t sample = {0};
        if (core->hal->measure(core->hal->ctx, UDB_CHANNEL_EXT,
                               UDB_RANGE_HIGH, &sample) == 0) {
            fault_check_sample(core, UDB_CHANNEL_EXT, &sample);
        }
    }
}

/*
 * Apply auto-range hysteresis to one external-channel sample. Returns 1 if
 * the range was changed, 0 if unchanged, -1 if the HAL rejected the switch.
 * Only adapts while ext is ON so an unpowered channel cannot drift to LOW.
 */
static int auto_range_step(udb_core_t *core, const udb_sample_t *sample) {
    if (core->range_mode != UDB_RANGE_MODE_AUTO || !core->ext_on) {
        return 0;
    }
    udb_range_t want = core->ext_range;
    if (core->ext_range == UDB_RANGE_HIGH && sample->ma < UDB_EXT_RANGE_LOW_BELOW_MA) {
        want = UDB_RANGE_LOW;
    } else if (core->ext_range == UDB_RANGE_LOW && sample->ma > UDB_EXT_RANGE_HIGH_ABOVE_MA) {
        want = UDB_RANGE_HIGH;
    }
    if (want == core->ext_range) {
        return 0;
    }
    if (core->hal->ext_range_set(core->hal->ctx, want) != 0) {
        return -1;
    }
    core->ext_range = want;
    queue_power_state(core);
    return 1;
}

/* Enable the external output, always starting on the HIGH range. */
static bool ext_enable(udb_core_t *core) {
    if (core->ext_range != UDB_RANGE_HIGH) {
        if (core->hal->ext_range_set(core->hal->ctx, UDB_RANGE_HIGH) != 0) {
            return false;
        }
        core->ext_range = UDB_RANGE_HIGH;
    }
    if (core->hal->ext_on(core->hal->ctx) != 0) {
        return false;
    }
    core->ext_on = true;
    return true;
}

static void emit_telemetry(udb_core_t *core) {
    static const udb_channel_t channels[3] = {UDB_CHANNEL_TARGET, UDB_CHANNEL_EXT,
                                              UDB_CHANNEL_PD};
    bool present[3] = {false, false, false};
    udb_sample_t samples[3];
    memset(samples, 0, sizeof(samples));

    for (int i = 0; i < 3; i++) {
        if ((core->telemetry_mask & (uint8_t)(1u << i)) == 0) {
            continue;
        }
        udb_range_t request = (channels[i] == UDB_CHANNEL_EXT) ? core->ext_range : UDB_RANGE_HIGH;
        if (core->hal->measure(core->hal->ctx, channels[i], request, &samples[i]) == 0) {
            present[i] = true;
        }
    }

    char target_frag[64];
    char ext_frag[112];
    char pd_frag[64];
    if (present[0]) {
        (void)snprintf(target_frag, sizeof(target_frag),
                       "{\"mv\":%" PRIu32 ",\"ma\":%" PRIu32 ",\"mw\":%" PRIu32 "}",
                       samples[0].mv, samples[0].ma, samples[0].mw);
    } else {
        (void)snprintf(target_frag, sizeof(target_frag), "null");
    }
    if (present[1]) {
        (void)snprintf(ext_frag, sizeof(ext_frag),
                       "{\"mv\":%" PRIu32 ",\"ma\":%" PRIu32 ",\"mw\":%" PRIu32
                       ",\"range\":\"%s\"}",
                       samples[1].mv, samples[1].ma, samples[1].mw, range_name(core->ext_range));
    } else {
        (void)snprintf(ext_frag, sizeof(ext_frag), "null");
    }
    if (present[2]) {
        (void)snprintf(pd_frag, sizeof(pd_frag),
                       "{\"mv\":%" PRIu32 ",\"ma\":%" PRIu32 ",\"mw\":%" PRIu32 "}",
                       samples[2].mv, samples[2].ma, samples[2].mw);
    } else {
        (void)snprintf(pd_frag, sizeof(pd_frag), "null");
    }

    /* The scratch buffer is safe here: emit_telemetry() finishes queueing the
     * sample before auto_range_step() may build a power.state event with it. */
    char *line = core->scratch;
    (void)snprintf(line, UDB_EVENT_LINE_MAX,
                   "{\"event\":\"telemetry.sample\",\"ts_ms\":%" PRIu32
                   ",\"data\":{\"target\":%s,\"ext\":%s,\"pd\":%s}}",
                   hal_now(core), target_frag, ext_frag, pd_frag);
    queue_event(core, line);

    /* Apply software overcurrent protection to the sampled outputs. This can
     * turn an output off and queue fault/power.state events. */
    if (present[0]) {
        fault_check_sample(core, UDB_CHANNEL_TARGET, &samples[0]);
    }
    if (present[1]) {
        fault_check_sample(core, UDB_CHANNEL_EXT, &samples[1]);
    }

    /* The sample above was taken on the old range; switching afterwards means
     * the next sample reflects the new shunt. */
    if (present[1]) {
        (void)auto_range_step(core, &samples[1]);
    }
}

void udb_core_tick(udb_core_t *core, udb_emit_fn emit, void *ctx) {
    if (core == NULL || core->hal == NULL || emit == NULL) {
        return;
    }
    sync_source(core);
    core_buzzer_update(core);
    if (core->target_on || core->ext_on) {
        uint32_t now = hal_now(core);
        if ((int32_t)(now - core->fault_next_ms) >= 0) {
            fault_check_outputs(core);
            core->fault_next_ms = hal_now(core) + UDB_FAULT_CHECK_INTERVAL_MS;
        }
    }
    if (core->telemetry_active) {
        uint32_t now = hal_now(core);
        if ((int32_t)(now - core->telemetry_next_ms) >= 0) {
            emit_telemetry(core);
            core->telemetry_next_ms = now + core->telemetry_interval_ms;
        }
    }
    flush_events(core, emit, ctx);
}

/* -------------------------------------------------------------------------- */
/* Command handlers                                                           */
/* -------------------------------------------------------------------------- */

static bool cmd_info(udb_core_t *core, int args, udb_error_t *err) {
    (void)args;
    (void)err;

    char channels[48];
    size_t used = 0;
    channels[0] = '\0';
    if (core->telemetry_active) {
        for (int i = 0; i < (int)core->telemetry_count; i++) {
            int n = snprintf(channels + used, sizeof(channels) - used, "%s\"%s\"",
                             (used > 0) ? "," : "",
                             channel_name((udb_channel_t)core->telemetry_order[i]));
            if (n < 0 || (size_t)n >= sizeof(channels) - used) {
                break;
            }
            used += (size_t)n;
        }
    }
    const char *serial = (core->hal->serial != NULL) ? core->hal->serial : "UDB1-0000";
    core_buzzer_update(core);
    uint32_t buzzer_remaining = 0;
    if (core->buzzer_active) {
        int32_t remaining = (int32_t)(core->buzzer_off_ms - hal_now(core));
        if (remaining > 0) {
            buzzer_remaining = (uint32_t)remaining;
        }
    }
    char target_json[96];
    char ext_json[112];
    if (core->target_fault) {
        (void)snprintf(target_json, sizeof(target_json),
                       "{\"mv\":%" PRIu32 ",\"ilim_ma\":%" PRIu32
                       ",\"on\":false,\"fault\":{\"code\":\"E_OVERCURRENT\",\"latched\":true}}",
                       core->target_mv, core->target_ilim_ma);
    } else {
        (void)snprintf(target_json, sizeof(target_json),
                       "{\"mv\":%" PRIu32 ",\"ilim_ma\":%" PRIu32 ",\"on\":%s}",
                       core->target_mv, core->target_ilim_ma, json_bool(core->target_on));
    }
    if (core->ext_fault) {
        (void)snprintf(ext_json, sizeof(ext_json),
                       "{\"on\":false,\"range_mode\":\"%s\",\"range\":\"%s\","
                       "\"fault\":{\"code\":\"E_OVERCURRENT\",\"latched\":true}}",
                       range_mode_name(core->range_mode), range_name(core->ext_range));
    } else {
        (void)snprintf(ext_json, sizeof(ext_json),
                       "{\"on\":%s,\"range_mode\":\"%s\",\"range\":\"%s\"}",
                       json_bool(core->ext_on), range_mode_name(core->range_mode),
                       range_name(core->ext_range));
    }

    (void)snprintf(
        core->result, sizeof(core->result),
        "{\"fw\":\"%s\",\"protocol\":\"%s\",\"hw\":\"UDB-1\",\"serial\":\"%s\","
        "\"source\":\"%s\",\"target\":%s,"
        "\"boot\":{\"boot0\":%s,\"boot1\":%s},"
        "\"buzzer\":{\"active\":%s,\"hz\":%" PRIu32 ",\"remaining_ms\":%" PRIu32 "},"
        "\"ext\":%s,"
        "\"telemetry\":{\"active\":%s,\"interval_ms\":%" PRIu32 ",\"channels\":[%s]},"
        "\"capabilities\":[\"info\",\"power.target.set\",\"power.target.on\","
        "\"power.target.off\",\"power.target.cycle\",\"power.ext.on\",\"power.ext.off\","
        "\"power.ext.cycle\",\"power.ext.range.set\",\"measure.read\",\"gpio.config\","
        "\"gpio.write\",\"gpio.read\",\"telemetry.start\",\"telemetry.stop\","
        "\"boot.set\",\"reset.pulse\",\"buzzer.beep\",\"selftest\",\"fault.clear\"]}",
        UDB_FW_VERSION, UDB_PROTOCOL_VERSION, serial, source_name(core->source), target_json,
        json_bool(core->boot0), json_bool(core->boot1), json_bool(core->buzzer_active),
        core->buzzer_hz, buzzer_remaining, ext_json, json_bool(core->telemetry_active),
        core->telemetry_interval_ms, channels);
    return true;
}

static void format_target_result(udb_core_t *core) {
    (void)snprintf(core->result, sizeof(core->result),
                   "{\"mv\":%" PRIu32 ",\"ilim_ma\":%" PRIu32 ",\"on\":%s}", core->target_mv,
                   core->target_ilim_ma, json_bool(core->target_on));
}

static bool cmd_power_target_set(udb_core_t *core, int args, udb_error_t *err) {
    int64_t mv = 0;
    int64_t ilim = UDB_DEFAULT_TARGET_ILIM_MA;

    if (udb_json_get_int(&core->doc, args, "mv", &mv) != UDB_JSON_FOUND) {
        return fail(err, "E_ARG", "mv must be an integer");
    }
    if (mv != 1800 && mv != 3300 && mv != 5000) {
        return fail(err, "E_RANGE", "mv must be 1800, 3300 or 5000");
    }
    udb_json_status_t ilim_status = udb_json_get_int(&core->doc, args, "ilim_ma", &ilim);
    if (ilim_status == UDB_JSON_MISSING) {
        ilim = UDB_DEFAULT_TARGET_ILIM_MA;
    } else if (ilim_status != UDB_JSON_FOUND) {
        return fail(err, "E_ARG", "ilim_ma must be an integer");
    }
    if (ilim < (int64_t)UDB_TARGET_ILIM_MIN_MA || ilim > (int64_t)UDB_TARGET_ILIM_MAX_MA) {
        return fail(err, "E_RANGE", "ilim_ma must be 500..3000");
    }
    if (core->target_on) {
        return fail(err, "E_STATE", "target output is ON; turn it off before changing settings");
    }
    if (core->hal->target_set(core->hal->ctx, (uint32_t)mv, (uint32_t)ilim) != 0) {
        return fail(err, "E_HW", "failed to configure target supply");
    }
    bool changed = (core->target_mv != (uint32_t)mv) ||
                   (core->target_ilim_ma != (uint32_t)ilim);
    core->target_mv = (uint32_t)mv;
    core->target_ilim_ma = (uint32_t)ilim;
    if (changed) {
        queue_power_state(core);
    }
    format_target_result(core);
    return true;
}

static bool cmd_power_target_on(udb_core_t *core, int args, udb_error_t *err) {
    (void)args;
    if (core->target_on) {
        format_target_result(core);
        return true;
    }
    if (core->source != UDB_SOURCE_INT) {
        return fail(err, "E_STATE", "power.target.on requires SOURCE=INT");
    }
    if (core->target_fault) {
        return fail(err, "E_STATE",
                    "target fault is latched; remove the overload and run fault.clear");
    }
    if (core->hal->vtref_present(core->hal->ctx)) {
        return fail(err, "E_SAFETY", "external VTREF present; refusing to drive target");
    }
    if (core->hal->target_on(core->hal->ctx) != 0) {
        return fail(err, "E_HW", "failed to enable target supply");
    }
    core->target_on = true;
    queue_power_state(core);
    format_target_result(core);
    return true;
}

static bool cmd_power_target_off(udb_core_t *core, int args, udb_error_t *err) {
    (void)args;
    if (core->hal->target_off(core->hal->ctx) != 0) {
        return fail(err, "E_HW", "failed to disable target supply");
    }
    bool was_on = core->target_on;
    core->target_on = false;
    if (was_on) {
        queue_power_state(core);
    }
    format_target_result(core);
    return true;
}

static bool cmd_power_target_cycle(udb_core_t *core, int args, udb_emit_fn emit, void *ctx,
                                   udb_error_t *err) {
    int64_t off_ms = UDB_DEFAULT_CYCLE_OFF_MS;
    int64_t settle_ms = UDB_DEFAULT_CYCLE_SETTLE_MS;

    udb_json_status_t st = udb_json_get_int(&core->doc, args, "off_ms", &off_ms);
    if (st == UDB_JSON_MISSING) {
        off_ms = UDB_DEFAULT_CYCLE_OFF_MS;
    } else if (st != UDB_JSON_FOUND) {
        return fail(err, "E_ARG", "off_ms must be an integer");
    }
    if (off_ms < 50 || off_ms > 5000) {
        return fail(err, "E_RANGE", "off_ms must be 50..5000");
    }
    st = udb_json_get_int(&core->doc, args, "settle_ms", &settle_ms);
    if (st == UDB_JSON_MISSING) {
        settle_ms = UDB_DEFAULT_CYCLE_SETTLE_MS;
    } else if (st != UDB_JSON_FOUND) {
        return fail(err, "E_ARG", "settle_ms must be an integer");
    }
    if (settle_ms < 0 || settle_ms > 2000) {
        return fail(err, "E_RANGE", "settle_ms must be 0..2000");
    }
    if (core->source != UDB_SOURCE_INT) {
        return fail(err, "E_STATE", "power.target.cycle requires SOURCE=INT");
    }
    if (core->target_fault) {
        return fail(err, "E_STATE",
                    "target fault is latched; remove the overload and run fault.clear");
    }
    if (core->hal->vtref_present(core->hal->ctx)) {
        return fail(err, "E_SAFETY", "external VTREF present; refusing to drive target");
    }
    if (core->hal->target_off(core->hal->ctx) != 0) {
        return fail(err, "E_HW", "failed to disable target supply");
    }
    bool was_on = core->target_on;
    core->target_on = false;
    if (was_on) {
        queue_power_state(core);
    }
    uint32_t off_started = hal_now(core);
    core_wait(core, (uint32_t)off_ms, emit, ctx);
    uint32_t off_finished = hal_now(core);
    if (core->hal->vtref_present(core->hal->ctx)) {
        return fail(err, "E_SAFETY", "external VTREF present; refusing to drive target");
    }
    if (core->hal->target_on(core->hal->ctx) != 0) {
        return fail(err, "E_HW", "failed to enable target supply");
    }
    core->target_on = true;
    queue_power_state(core);
    uint32_t on_started = hal_now(core);
    core_wait(core, (uint32_t)settle_ms, emit, ctx);
    uint32_t finished = hal_now(core);

    (void)snprintf(core->result, sizeof(core->result),
                   "{\"mv\":%" PRIu32 ",\"ilim_ma\":%" PRIu32
                   ",\"on\":true,\"off_ms\":%" PRIu32 ",\"settle_ms\":%" PRIu32 "}",
                   core->target_mv, core->target_ilim_ma, off_finished - off_started,
                   finished - on_started);
    return true;
}

static void format_ext_result(udb_core_t *core) {
    (void)snprintf(core->result, sizeof(core->result),
                   "{\"on\":%s,\"range\":\"%s\",\"range_mode\":\"%s\"}",
                   json_bool(core->ext_on), range_name(core->ext_range),
                   range_mode_name(core->range_mode));
}

static bool cmd_power_ext_on(udb_core_t *core, int args, udb_error_t *err) {
    (void)args;
    if (core->ext_on) {
        format_ext_result(core);
        return true;
    }
    if (core->source != UDB_SOURCE_EXT) {
        return fail(err, "E_STATE", "power.ext.on requires SOURCE=EXT");
    }
    if (core->ext_fault) {
        return fail(err, "E_STATE",
                    "external supply fault is latched; remove the overload and run fault.clear");
    }
    if (!ext_enable(core)) {
        return fail(err, "E_HW", "failed to enable external supply");
    }
    queue_power_state(core);
    format_ext_result(core);
    return true;
}

static bool cmd_power_ext_off(udb_core_t *core, int args, udb_error_t *err) {
    (void)args;
    if (core->hal->ext_off(core->hal->ctx) != 0) {
        return fail(err, "E_HW", "failed to disable external supply");
    }
    bool was_on = core->ext_on;
    core->ext_on = false;
    if (was_on) {
        queue_power_state(core);
    }
    format_ext_result(core);
    return true;
}

static bool cmd_power_ext_cycle(udb_core_t *core, int args, udb_emit_fn emit, void *ctx,
                                udb_error_t *err) {
    int64_t off_ms = UDB_DEFAULT_CYCLE_OFF_MS;
    udb_json_status_t st = udb_json_get_int(&core->doc, args, "off_ms", &off_ms);
    if (st == UDB_JSON_MISSING) {
        off_ms = UDB_DEFAULT_CYCLE_OFF_MS;
    } else if (st != UDB_JSON_FOUND) {
        return fail(err, "E_ARG", "off_ms must be an integer");
    }
    if (off_ms < 50 || off_ms > 5000) {
        return fail(err, "E_RANGE", "off_ms must be 50..5000");
    }
    if (core->source != UDB_SOURCE_EXT) {
        return fail(err, "E_STATE", "power.ext.cycle requires SOURCE=EXT");
    }
    if (core->ext_fault) {
        return fail(err, "E_STATE",
                    "external supply fault is latched; remove the overload and run fault.clear");
    }
    if (core->hal->ext_off(core->hal->ctx) != 0) {
        return fail(err, "E_HW", "failed to disable external supply");
    }
    bool was_on = core->ext_on;
    core->ext_on = false;
    if (was_on) {
        queue_power_state(core);
    }
    uint32_t off_started = hal_now(core);
    core_wait(core, (uint32_t)off_ms, emit, ctx);
    uint32_t off_finished = hal_now(core);
    if (!ext_enable(core)) {
        return fail(err, "E_HW", "failed to enable external supply");
    }
    queue_power_state(core);

    (void)snprintf(core->result, sizeof(core->result),
                   "{\"on\":true,\"range\":\"%s\",\"range_mode\":\"%s\",\"off_ms\":%" PRIu32 "}",
                   range_name(core->ext_range), range_mode_name(core->range_mode),
                   off_finished - off_started);
    return true;
}

static bool cmd_power_ext_range_set(udb_core_t *core, int args, udb_error_t *err) {
    const char *mode_text = NULL;
    if (udb_json_get_string(&core->doc, args, "mode", &mode_text) != UDB_JSON_FOUND) {
        return fail(err, "E_ARG", "mode must be \"auto\" or \"high\"");
    }
    udb_range_mode_t mode;
    if (strcmp(mode_text, "auto") == 0) {
        mode = UDB_RANGE_MODE_AUTO;
    } else if (strcmp(mode_text, "high") == 0) {
        mode = UDB_RANGE_MODE_HIGH;
    } else {
        return fail(err, "E_ARG", "mode must be \"auto\" or \"high\"");
    }
    /* Both modes start/remain on HIGH. LOW can never be forced by the host. */
    if (core->hal->ext_range_set(core->hal->ctx, UDB_RANGE_HIGH) != 0) {
        return fail(err, "E_HW", "failed to set external range");
    }
    bool changed = (core->range_mode != mode) || (core->ext_range != UDB_RANGE_HIGH);
    core->range_mode = mode;
    core->ext_range = UDB_RANGE_HIGH;
    if (changed) {
        queue_power_state(core);
    }
    (void)snprintf(core->result, sizeof(core->result), "{\"mode\":\"%s\",\"range\":\"high\"}",
                   range_mode_name(core->range_mode));
    return true;
}

static bool cmd_boot_set(udb_core_t *core, int args, udb_error_t *err) {
    int64_t boot0 = 0;
    int64_t boot1 = 0;
    if (udb_json_get_int(&core->doc, args, "boot0", &boot0) != UDB_JSON_FOUND) {
        return fail(err, "E_ARG", "boot0 must be 0 or 1");
    }
    if (boot0 != 0 && boot0 != 1) {
        return fail(err, "E_RANGE", "boot0 must be 0 or 1");
    }
    if (udb_json_get_int(&core->doc, args, "boot1", &boot1) != UDB_JSON_FOUND) {
        return fail(err, "E_ARG", "boot1 must be 0 or 1");
    }
    if (boot1 != 0 && boot1 != 1) {
        return fail(err, "E_RANGE", "boot1 must be 0 or 1");
    }
    if (core->hal->boot_set == NULL ||
        core->hal->boot_set(core->hal->ctx, boot0 != 0, boot1 != 0) != 0) {
        return fail(err, "E_HW", "failed to drive BOOT0/BOOT1");
    }
    core->boot0 = boot0 != 0;
    core->boot1 = boot1 != 0;
    (void)snprintf(core->result, sizeof(core->result),
                   "{\"boot0\":%d,\"boot1\":%d}", (int)boot0, (int)boot1);
    return true;
}

static bool cmd_reset_pulse(udb_core_t *core, int args, udb_emit_fn emit, void *ctx,
                            udb_error_t *err) {
    int64_t ms = 0;
    if (udb_json_get_int(&core->doc, args, "ms", &ms) != UDB_JSON_FOUND) {
        return fail(err, "E_ARG", "ms must be an integer 1..5000");
    }
    if (ms < 1 || ms > 5000) {
        return fail(err, "E_RANGE", "ms must be 1..5000");
    }
    if (core->hal->reset_assert == NULL || core->hal->reset_release == NULL) {
        return fail(err, "E_HW", "target reset is not available");
    }
    if (core->hal->reset_assert(core->hal->ctx) != 0) {
        return fail(err, "E_HW", "failed to assert target reset");
    }
    /* Blocking pulse, like the other timed commands: telemetry keeps being
     * serviced while nRESET is held low. */
    core_wait(core, (uint32_t)ms, emit, ctx);
    if (core->hal->reset_release(core->hal->ctx) != 0) {
        return fail(err, "E_HW", "failed to release target reset");
    }
    (void)snprintf(core->result, sizeof(core->result), "{\"ms\":%" PRId64 "}", ms);
    return true;
}

static bool cmd_buzzer_beep(udb_core_t *core, int args, udb_error_t *err) {
    int64_t ms = 0;
    int64_t hz = UDB_BUZZER_HZ_DEFAULT;
    if (udb_json_get_int(&core->doc, args, "ms", &ms) != UDB_JSON_FOUND) {
        return fail(err, "E_ARG", "ms must be an integer 1..5000");
    }
    if (ms < 1 || ms > (int64_t)UDB_BUZZER_MS_MAX) {
        return fail(err, "E_RANGE", "ms must be 1..5000");
    }
    udb_json_status_t hz_status = udb_json_get_int(&core->doc, args, "hz", &hz);
    if (hz_status == UDB_JSON_WRONG_TYPE) {
        return fail(err, "E_ARG", "hz must be an integer 2000..4000");
    }
    if (hz_status == UDB_JSON_MISSING) {
        hz = UDB_BUZZER_HZ_DEFAULT;
    }
    if (hz < (int64_t)UDB_BUZZER_HZ_MIN || hz > (int64_t)UDB_BUZZER_HZ_MAX) {
        return fail(err, "E_RANGE", "hz must be 2000..4000");
    }
    core_buzzer_update(core);
    if (core->hal->buzzer_start == NULL || core->hal->buzzer_stop == NULL) {
        return fail(err, "E_HW", "local buzzer is not available");
    }
    if (core->hal->buzzer_start(core->hal->ctx, (uint32_t)hz) != 0) {
        return fail(err, "E_HW", "failed to start local buzzer");
    }
    core->buzzer_active = true;
    core->buzzer_hz = (uint32_t)hz;
    core->buzzer_ms = (uint32_t)ms;
    core->buzzer_off_ms = hal_now(core) + (uint32_t)ms;
    (void)snprintf(core->result, sizeof(core->result),
                   "{\"ms\":%" PRId64 ",\"hz\":%" PRId64 "}", ms, hz);
    return true;
}

static bool cmd_fault_clear(udb_core_t *core, int args, udb_error_t *err) {
    (void)args;
    if ((core->target_fault && core->target_on) ||
        (core->ext_fault && core->ext_on)) {
        return fail(err, "E_STATE", "faulted output is still on; turn it off first");
    }
    bool cleared = core->target_fault || core->ext_fault;
    core_buzzer_stop(core);
    core->target_fault = false;
    core->ext_fault = false;
    core->fault_next_ms = hal_now(core);
    (void)snprintf(core->result, sizeof(core->result),
                   "{\"cleared\":%s,\"faults\":[]}", json_bool(cleared));
    return true;
}

static bool selftest_append_item(char *items, size_t cap, size_t *used,
                                 const char *item) {
    int n = snprintf(items + *used, cap - *used, "%s%s",
                     (*used > 0) ? "," : "", item);
    if (n < 0 || (size_t)n >= cap - *used) {
        return false;
    }
    *used += (size_t)n;
    return true;
}

static bool selftest_append_simple(char *items, size_t cap, size_t *used,
                                   const char *name, bool ok) {
    char item[96];
    int n = snprintf(item, sizeof(item), "{\"name\":\"%s\",\"ok\":%s}",
                     name, json_bool(ok));
    if (n < 0 || (size_t)n >= sizeof(item)) {
        return false;
    }
    return selftest_append_item(items, cap, used, item);
}

static bool selftest_append_measure(char *items, size_t cap, size_t *used,
                                    const char *name, bool ok,
                                    const udb_sample_t *sample) {
    char item[128];
    int n;
    if (ok) {
        n = snprintf(item, sizeof(item),
                     "{\"name\":\"%s\",\"ok\":true,\"mv\":%" PRIu32
                     ",\"ma\":%" PRIu32 ",\"mw\":%" PRIu32 "}",
                     name, sample->mv, sample->ma, sample->mw);
    } else {
        n = snprintf(item, sizeof(item), "{\"name\":\"%s\",\"ok\":false}", name);
    }
    if (n < 0 || (size_t)n >= sizeof(item)) {
        return false;
    }
    return selftest_append_item(items, cap, used, item);
}

static bool selftest_append_keys(char *items, size_t cap, size_t *used, bool ok,
                                 uint8_t keys_pressed, uint8_t in_c) {
    char item[128];
    int n;
    if (ok) {
        n = snprintf(item, sizeof(item),
                     "{\"name\":\"keys\",\"ok\":true,\"pressed_mask\":%u,"
                     "\"in_c_mask\":%u}",
                     (unsigned)keys_pressed, (unsigned)in_c);
    } else {
        n = snprintf(item, sizeof(item), "{\"name\":\"keys\",\"ok\":false}");
    }
    if (n < 0 || (size_t)n >= sizeof(item)) {
        return false;
    }
    return selftest_append_item(items, cap, used, item);
}

/*
 * Partial self-test covering the paths that are wired in this milestone.
 * Quick: expander/GPIO readback plus keys/IN_C inputs. Full additionally
 * samples all INA channels and briefly chirps the buzzer. SPI/I2C loopback,
 * eFuse/voltage-select and SWO loopback tests from v0.5 are not implemented.
 */
static bool cmd_selftest(udb_core_t *core, int args, udb_emit_fn emit, void *ctx,
                         udb_error_t *err) {
    const char *scope_text = "quick";
    bool full = false;
    udb_json_status_t scope_status =
        udb_json_get_string(&core->doc, args, "scope", &scope_text);
    if (scope_status == UDB_JSON_WRONG_TYPE) {
        return fail(err, "E_ARG", "scope must be \"quick\" or \"full\"");
    }
    if (scope_status == UDB_JSON_FOUND) {
        if (strcmp(scope_text, "quick") == 0) {
            full = false;
        } else if (strcmp(scope_text, "full") == 0) {
            full = true;
        } else {
            return fail(err, "E_ARG", "scope must be \"quick\" or \"full\"");
        }
    }

    char items[512];
    size_t used = 0;
    bool all_ok = true;

    /* Expander path (port ctrl) and direct RP2040 GPIO path (port exp). */
    for (int port_index = 0; port_index < 2; port_index++) {
        udb_port_t port = (port_index == 0) ? UDB_PORT_CTRL : UDB_PORT_EXP;
        bool port_ok = true;
        for (uint8_t channel = 0; channel < 4; channel++) {
            bool value = false;
            if (core->hal->gpio_read(core->hal->ctx, port, channel, &value) != 0) {
                port_ok = false;
            }
        }
        if (!selftest_append_simple(items, sizeof(items), &used,
                                    (port == UDB_PORT_CTRL) ? "mcp23017" : "gpio_exp",
                                    port_ok)) {
            return fail(err, "E_HW", "selftest result too large");
        }
        all_ok = all_ok && port_ok;
    }

    uint8_t keys_pressed = 0u;
    uint8_t in_c = 0u;
    bool keys_ok = core->hal->ui_inputs != NULL &&
                   core->hal->ui_inputs(core->hal->ctx, &keys_pressed, &in_c) == 0;
    if (!selftest_append_keys(items, sizeof(items), &used, keys_ok, keys_pressed,
                              in_c)) {
        return fail(err, "E_HW", "selftest result too large");
    }
    all_ok = all_ok && keys_ok;

    if (full) {
        static const struct {
            const char *name;
            udb_channel_t channel;
            udb_range_t range;
        } checks[] = {
            {"ina_pd", UDB_CHANNEL_PD, UDB_RANGE_HIGH},
            {"ina_target", UDB_CHANNEL_TARGET, UDB_RANGE_HIGH},
            {"ina_ext_high", UDB_CHANNEL_EXT, UDB_RANGE_HIGH},
            {"ina_ext_low", UDB_CHANNEL_EXT, UDB_RANGE_LOW},
        };
        for (size_t i = 0; i < sizeof(checks) / sizeof(checks[0]); i++) {
            udb_sample_t sample = {0};
            bool ok = core->hal->measure(core->hal->ctx, checks[i].channel,
                                         checks[i].range, &sample) == 0;
            if (!selftest_append_measure(items, sizeof(items), &used,
                                         checks[i].name, ok, &sample)) {
                return fail(err, "E_HW", "selftest result too large");
            }
            all_ok = all_ok && ok;
        }

        /* Short diagnostic chirp; stop any prior beep first so the selftest
         * leaves the buzzer in a known off state. */
        core_buzzer_stop(core);
        bool buzzer_ok = false;
        if (core->hal->buzzer_start != NULL && core->hal->buzzer_stop != NULL &&
            core->hal->buzzer_start(core->hal->ctx, UDB_BUZZER_HZ_DEFAULT) == 0) {
            core_wait(core, 20, emit, ctx);
            buzzer_ok = core->hal->buzzer_stop(core->hal->ctx) == 0;
        }
        if (!selftest_append_simple(items, sizeof(items), &used, "buzzer",
                                    buzzer_ok)) {
            return fail(err, "E_HW", "selftest result too large");
        }
        all_ok = all_ok && buzzer_ok;
    }

    int written = snprintf(core->result, sizeof(core->result),
                           "{\"scope\":\"%s\",\"ok\":%s,\"source\":\"%s\","
                           "\"vtref\":%s,\"items\":[%s]}",
                           full ? "full" : "quick", json_bool(all_ok),
                           source_name(core->source),
                           json_bool(core->hal->vtref_present(core->hal->ctx)),
                           items);
    if (written < 0 || (size_t)written >= sizeof(core->result)) {
        return fail(err, "E_HW", "selftest result too large");
    }
    return true;
}

static bool cmd_measure_read(udb_core_t *core, int args, udb_emit_fn emit, void *ctx,
                             udb_error_t *err) {
    const char *channel_text = NULL;
    if (udb_json_get_string(&core->doc, args, "channel", &channel_text) != UDB_JSON_FOUND) {
        return fail(err, "E_ARG", "channel must be target, ext or pd");
    }
    udb_channel_t channel;
    if (!parse_channel(channel_text, &channel)) {
        return fail(err, "E_ARG", "channel must be target, ext or pd");
    }
    int64_t duration = 0;
    int64_t interval = UDB_DEFAULT_MEASURE_INTERVAL_MS;
    if (udb_json_get_int(&core->doc, args, "duration_ms", &duration) != UDB_JSON_FOUND) {
        return fail(err, "E_ARG", "duration_ms must be an integer");
    }
    if (duration < 10 || duration > 60000) {
        return fail(err, "E_RANGE", "duration_ms must be 10..60000");
    }
    udb_json_status_t st = udb_json_get_int(&core->doc, args, "interval_ms", &interval);
    if (st == UDB_JSON_MISSING) {
        interval = UDB_DEFAULT_MEASURE_INTERVAL_MS;
    } else if (st != UDB_JSON_FOUND) {
        return fail(err, "E_ARG", "interval_ms must be an integer");
    }
    if (interval < 10 || interval > 1000) {
        return fail(err, "E_RANGE", "interval_ms must be 10..1000");
    }

    uint32_t start = hal_now(core);
    uint32_t samples = 0;
    uint32_t range_switches = 0;
    uint64_t sum_mv = 0, sum_ma = 0, sum_mw = 0;
    uint32_t min_mv = UINT32_MAX, min_ma = UINT32_MAX, min_mw = UINT32_MAX;
    uint32_t max_mv = 0, max_ma = 0, max_mw = 0;
    uint32_t last_mv = 0, last_ma = 0, last_mw = 0;

    for (;;) {
        udb_sample_t sample;
        memset(&sample, 0, sizeof(sample));
        udb_range_t request = (channel == UDB_CHANNEL_EXT) ? core->ext_range : UDB_RANGE_HIGH;
        if (core->hal->measure(core->hal->ctx, channel, request, &sample) != 0) {
            return fail(err, "E_HW", "measurement failed");
        }
        samples++;
        sum_mv += sample.mv;
        sum_ma += sample.ma;
        sum_mw += sample.mw;
        if (sample.mv < min_mv) min_mv = sample.mv;
        if (sample.ma < min_ma) min_ma = sample.ma;
        if (sample.mw < min_mw) min_mw = sample.mw;
        if (sample.mv > max_mv) max_mv = sample.mv;
        if (sample.ma > max_ma) max_ma = sample.ma;
        if (sample.mw > max_mw) max_mw = sample.mw;
        last_mv = sample.mv;
        last_ma = sample.ma;
        last_mw = sample.mw;

        fault_check_sample(core, channel, &sample);

        if (channel == UDB_CHANNEL_EXT) {
            int switched = auto_range_step(core, &sample);
            if (switched < 0) {
                return fail(err, "E_HW", "failed to switch external range");
            }
            if (switched > 0) {
                range_switches++;
            }
        }

        uint32_t elapsed = hal_now(core) - start;
        if (elapsed >= (uint32_t)duration) {
            break;
        }
        uint32_t remaining = (uint32_t)duration - elapsed;
        uint32_t wait = ((uint32_t)interval < remaining) ? (uint32_t)interval : remaining;
        core_wait(core, wait, emit, ctx);
        /* Do not take a sample at start + duration: a read of duration_ms
         * yields ceil(duration_ms / interval_ms) samples and ends exactly at
         * start_ms + duration_ms. */
        if (hal_now(core) - start >= (uint32_t)duration) {
            break;
        }
    }
    uint32_t end = hal_now(core);

    uint32_t avg_mv = (uint32_t)((sum_mv + samples / 2u) / samples);
    uint32_t avg_ma = (uint32_t)((sum_ma + samples / 2u) / samples);
    uint32_t avg_mw = (uint32_t)((sum_mw + samples / 2u) / samples);

    char extra[96];
    extra[0] = '\0';
    if (channel == UDB_CHANNEL_EXT) {
        (void)snprintf(extra, sizeof(extra),
                       ",\"range\":\"%s\",\"range_mode\":\"%s\",\"range_switches\":%" PRIu32,
                       range_name(core->ext_range), range_mode_name(core->range_mode),
                       range_switches);
    }
    (void)snprintf(
        core->result, sizeof(core->result),
        "{\"channel\":\"%s\",\"samples\":%" PRIu32 ",\"start_ms\":%" PRIu32
        ",\"end_ms\":%" PRIu32 ",\"duration_ms\":%" PRIu32 ",\"interval_ms\":%" PRIu32
        ",\"avg\":{\"mv\":%" PRIu32 ",\"ma\":%" PRIu32 ",\"mw\":%" PRIu32
        "},\"min\":{\"mv\":%" PRIu32 ",\"ma\":%" PRIu32 ",\"mw\":%" PRIu32
        "},\"max\":{\"mv\":%" PRIu32 ",\"ma\":%" PRIu32 ",\"mw\":%" PRIu32
        "},\"last\":{\"mv\":%" PRIu32 ",\"ma\":%" PRIu32 ",\"mw\":%" PRIu32 "}%s}",
        channel_name(channel), samples, start, end, (uint32_t)duration, (uint32_t)interval, avg_mv,
        avg_ma, avg_mw, min_mv, min_ma, min_mw, max_mv, max_ma, max_mw, last_mv, last_ma, last_mw,
        extra);
    return true;
}

static bool read_gpio_port(udb_core_t *core, udb_port_t port, char *out, size_t cap,
                           udb_error_t *err) {
    int values[4];
    for (uint8_t channel = 0; channel < 4; channel++) {
        bool value = false;
        if (core->hal->gpio_read(core->hal->ctx, port, channel, &value) != 0) {
            return fail(err, "E_HW", "gpio read failed");
        }
        values[channel] = value ? 1 : 0;
    }
    (void)snprintf(out, cap, "[%d,%d,%d,%d]", values[0], values[1], values[2], values[3]);
    return true;
}

static bool cmd_gpio_config(udb_core_t *core, int args, udb_error_t *err) {
    const char *port_text = NULL;
    const char *dir_text = NULL;
    int64_t channel = 0;
    if (udb_json_get_string(&core->doc, args, "port", &port_text) != UDB_JSON_FOUND) {
        return fail(err, "E_ARG", "port must be \"ctrl\" or \"exp\"");
    }
    udb_port_t port;
    if (!parse_port(port_text, &port)) {
        return fail(err, "E_ARG", "port must be \"ctrl\" or \"exp\"");
    }
    if (udb_json_get_int(&core->doc, args, "channel", &channel) != UDB_JSON_FOUND) {
        return fail(err, "E_ARG", "channel must be an integer 0..3");
    }
    if (channel < 0 || channel > 3) {
        return fail(err, "E_RANGE", "channel must be 0..3");
    }
    if (udb_json_get_string(&core->doc, args, "dir", &dir_text) != UDB_JSON_FOUND) {
        return fail(err, "E_ARG", "dir must be \"in\" or \"out\"");
    }
    udb_dir_t dir;
    if (!parse_dir(dir_text, &dir)) {
        return fail(err, "E_ARG", "dir must be \"in\" or \"out\"");
    }

    uint8_t channel_u = (uint8_t)channel;
    uint8_t bit = (uint8_t)(1u << channel_u);
    bool is_output = (core->gpio_dir[port] & bit) != 0;
    if (dir == UDB_DIR_OUT) {
        if (!is_output) {
            /* Drive the latch low before enabling the output driver. */
            if (core->hal->gpio_write(core->hal->ctx, port, channel_u, false) != 0) {
                return fail(err, "E_HW", "gpio write failed");
            }
            if (core->hal->gpio_config(core->hal->ctx, port, channel_u, UDB_DIR_OUT) != 0) {
                return fail(err, "E_HW", "gpio config failed");
            }
            core->gpio_dir[port] |= bit;
            core->gpio_out[port] &= (uint8_t)~bit;
        } else if (core->hal->gpio_config(core->hal->ctx, port, channel_u, UDB_DIR_OUT) != 0) {
            return fail(err, "E_HW", "gpio config failed");
        }
    } else {
        if (core->hal->gpio_config(core->hal->ctx, port, channel_u, UDB_DIR_IN) != 0) {
            return fail(err, "E_HW", "gpio config failed");
        }
        core->gpio_dir[port] &= (uint8_t)~bit;
        core->gpio_out[port] &= (uint8_t)~bit;
    }
    (void)snprintf(core->result, sizeof(core->result),
                   "{\"port\":\"%s\",\"channel\":%d,\"dir\":\"%s\"}", port_name(port),
                   (int)channel_u, dir_name(dir));
    return true;
}

static bool cmd_gpio_write(udb_core_t *core, int args, udb_error_t *err) {
    const char *port_text = NULL;
    int64_t channel = 0;
    int64_t value = 0;
    if (udb_json_get_string(&core->doc, args, "port", &port_text) != UDB_JSON_FOUND) {
        return fail(err, "E_ARG", "port must be \"ctrl\" or \"exp\"");
    }
    udb_port_t port;
    if (!parse_port(port_text, &port)) {
        return fail(err, "E_ARG", "port must be \"ctrl\" or \"exp\"");
    }
    if (udb_json_get_int(&core->doc, args, "channel", &channel) != UDB_JSON_FOUND) {
        return fail(err, "E_ARG", "channel must be an integer 0..3");
    }
    if (channel < 0 || channel > 3) {
        return fail(err, "E_RANGE", "channel must be 0..3");
    }
    if (udb_json_get_int(&core->doc, args, "value", &value) != UDB_JSON_FOUND) {
        return fail(err, "E_ARG", "value must be 0 or 1");
    }
    if (value != 0 && value != 1) {
        return fail(err, "E_RANGE", "value must be 0 or 1");
    }
    uint8_t channel_u = (uint8_t)channel;
    uint8_t bit = (uint8_t)(1u << channel_u);
    if ((core->gpio_dir[port] & bit) == 0) {
        return fail(err, "E_STATE", "gpio is not configured as output");
    }
    if (core->hal->gpio_write(core->hal->ctx, port, channel_u, value != 0) != 0) {
        return fail(err, "E_HW", "gpio write failed");
    }
    if (value != 0) {
        core->gpio_out[port] |= bit;
    } else {
        core->gpio_out[port] &= (uint8_t)~bit;
    }
    (void)snprintf(core->result, sizeof(core->result),
                   "{\"port\":\"%s\",\"channel\":%d,\"value\":%d}", port_name(port),
                   (int)channel_u, (int)value);
    return true;
}

static bool cmd_gpio_read(udb_core_t *core, int args, udb_error_t *err) {
    const char *port_text = NULL;
    udb_json_status_t st = udb_json_get_string(&core->doc, args, "port", &port_text);
    if (st == UDB_JSON_WRONG_TYPE) {
        return fail(err, "E_ARG", "port must be \"ctrl\" or \"exp\"");
    }
    if (st == UDB_JSON_FOUND) {
        udb_port_t port;
        if (!parse_port(port_text, &port)) {
            return fail(err, "E_ARG", "port must be \"ctrl\" or \"exp\"");
        }
        char values[32];
        if (!read_gpio_port(core, port, values, sizeof(values), err)) {
            return false;
        }
        (void)snprintf(core->result, sizeof(core->result),
                       "{\"port\":\"%s\",\"values\":%s}", port_name(port), values);
        return true;
    }
    char ctrl_values[32];
    char exp_values[32];
    if (!read_gpio_port(core, UDB_PORT_CTRL, ctrl_values, sizeof(ctrl_values), err)) {
        return false;
    }
    if (!read_gpio_port(core, UDB_PORT_EXP, exp_values, sizeof(exp_values), err)) {
        return false;
    }
    (void)snprintf(core->result, sizeof(core->result),
                   "{\"ports\":{\"ctrl\":%s,\"exp\":%s}}", ctrl_values, exp_values);
    return true;
}

static bool cmd_telemetry_start(udb_core_t *core, int args, udb_error_t *err) {
    int channels_node = udb_json_get_node(&core->doc, args, "channels");
    if (channels_node < 0 ||
        udb_json_node_type(&core->doc, channels_node) != UDB_JSON_ARRAY) {
        return fail(err, "E_ARG", "channels must be an array of channel names");
    }
    int count = udb_json_array_len(&core->doc, channels_node);
    if (count <= 0) {
        return fail(err, "E_ARG", "channels must not be empty");
    }
    if (count > 3) {
        return fail(err, "E_ARG", "channels must contain at most 3 entries");
    }
    uint8_t mask = 0;
    uint8_t order[3];
    for (int i = 0; i < count; i++) {
        const char *name = udb_json_node_string(&core->doc,
                                                udb_json_array_get(&core->doc, channels_node, i));
        udb_channel_t channel;
        if (name == NULL) {
            return fail(err, "E_ARG", "channels must be strings");
        }
        if (!parse_channel(name, &channel)) {
            return fail(err, "E_ARG", "channels must be target, ext or pd");
        }
        uint8_t bit = (uint8_t)(1u << (unsigned)channel);
        if ((mask & bit) != 0) {
            return fail(err, "E_ARG", "duplicate channel");
        }
        mask |= bit;
        order[i] = (uint8_t)channel;
    }
    int64_t interval = 0;
    if (udb_json_get_int(&core->doc, args, "interval_ms", &interval) != UDB_JSON_FOUND) {
        return fail(err, "E_ARG", "interval_ms must be an integer");
    }
    if (interval < 50 || interval > 1000) {
        return fail(err, "E_RANGE", "interval_ms must be 50..1000");
    }

    core->telemetry_active = true;
    core->telemetry_mask = mask;
    core->telemetry_count = (uint8_t)count;
    for (int i = 0; i < count; i++) {
        core->telemetry_order[i] = order[i];
    }
    core->telemetry_interval_ms = (uint32_t)interval;
    core->telemetry_next_ms = hal_now(core) + (uint32_t)interval;

    char list[48];
    size_t used = 0;
    list[0] = '\0';
    for (int i = 0; i < count; i++) {
        int n = snprintf(list + used, sizeof(list) - used, "%s\"%s\"", (used > 0) ? "," : "",
                         channel_name((udb_channel_t)order[i]));
        if (n < 0 || (size_t)n >= sizeof(list) - used) {
            break;
        }
        used += (size_t)n;
    }
    (void)snprintf(core->result, sizeof(core->result),
                   "{\"active\":true,\"channels\":[%s],\"interval_ms\":%" PRIu32 "}", list,
                   (uint32_t)interval);
    return true;
}

static bool cmd_telemetry_stop(udb_core_t *core, int args, udb_error_t *err) {
    (void)args;
    (void)err;
    core->telemetry_active = false;
    core->telemetry_mask = 0;
    core->telemetry_count = 0;
    core->telemetry_interval_ms = 0;
    core->telemetry_next_ms = 0;
    (void)snprintf(core->result, sizeof(core->result), "{\"active\":false}");
    return true;
}

/* -------------------------------------------------------------------------- */
/* Request dispatch and framing                                               */
/* -------------------------------------------------------------------------- */

static bool dispatch(udb_core_t *core, const char *cmd, int args, udb_emit_fn emit, void *ctx,
                     udb_error_t *err) {
    if (strcmp(cmd, "info") == 0) {
        return cmd_info(core, args, err);
    }
    if (strcmp(cmd, "power.target.set") == 0) {
        return cmd_power_target_set(core, args, err);
    }
    if (strcmp(cmd, "power.target.on") == 0) {
        return cmd_power_target_on(core, args, err);
    }
    if (strcmp(cmd, "power.target.off") == 0) {
        return cmd_power_target_off(core, args, err);
    }
    if (strcmp(cmd, "power.target.cycle") == 0) {
        return cmd_power_target_cycle(core, args, emit, ctx, err);
    }
    if (strcmp(cmd, "power.ext.on") == 0) {
        return cmd_power_ext_on(core, args, err);
    }
    if (strcmp(cmd, "power.ext.off") == 0) {
        return cmd_power_ext_off(core, args, err);
    }
    if (strcmp(cmd, "power.ext.cycle") == 0) {
        return cmd_power_ext_cycle(core, args, emit, ctx, err);
    }
    if (strcmp(cmd, "power.ext.range.set") == 0) {
        return cmd_power_ext_range_set(core, args, err);
    }
    if (strcmp(cmd, "boot.set") == 0) {
        return cmd_boot_set(core, args, err);
    }
    if (strcmp(cmd, "reset.pulse") == 0) {
        return cmd_reset_pulse(core, args, emit, ctx, err);
    }
    if (strcmp(cmd, "buzzer.beep") == 0) {
        return cmd_buzzer_beep(core, args, err);
    }
    if (strcmp(cmd, "selftest") == 0) {
        return cmd_selftest(core, args, emit, ctx, err);
    }
    if (strcmp(cmd, "fault.clear") == 0) {
        return cmd_fault_clear(core, args, err);
    }
    if (strcmp(cmd, "measure.read") == 0) {
        return cmd_measure_read(core, args, emit, ctx, err);
    }
    if (strcmp(cmd, "gpio.config") == 0) {
        return cmd_gpio_config(core, args, err);
    }
    if (strcmp(cmd, "gpio.write") == 0) {
        return cmd_gpio_write(core, args, err);
    }
    if (strcmp(cmd, "gpio.read") == 0) {
        return cmd_gpio_read(core, args, err);
    }
    if (strcmp(cmd, "telemetry.start") == 0) {
        return cmd_telemetry_start(core, args, err);
    }
    if (strcmp(cmd, "telemetry.stop") == 0) {
        return cmd_telemetry_stop(core, args, err);
    }
    return fail(err, "E_UNKNOWN", "unknown command");
}

/* Escape a string for embedding in a JSON string literal. Error messages are
 * static today, but escaping here keeps that invariant from becoming a trap. */
static void json_escape(char *dst, size_t cap, const char *src) {
    size_t used = 0;
    if (cap == 0) {
        return;
    }
    while (*src != '\0') {
        unsigned char c = (unsigned char)*src++;
        char tmp[8];
        const char *piece;
        if (c == '"') {
            piece = "\\\"";
        } else if (c == '\\') {
            piece = "\\\\";
        } else if (c == '\b') {
            piece = "\\b";
        } else if (c == '\f') {
            piece = "\\f";
        } else if (c == '\n') {
            piece = "\\n";
        } else if (c == '\r') {
            piece = "\\r";
        } else if (c == '\t') {
            piece = "\\t";
        } else if (c < 0x20u) {
            (void)snprintf(tmp, sizeof(tmp), "\\u%04x", (unsigned)c);
            piece = tmp;
        } else {
            if (used + 1 >= cap) {
                break;
            }
            dst[used++] = (char)c;
            continue;
        }
        size_t len = strlen(piece);
        if (used + len >= cap) {
            break;
        }
        memcpy(dst + used, piece, len);
        used += len;
    }
    dst[used] = '\0';
}

static void respond_error(udb_core_t *core, uint32_t id, const char *code, const char *message,
                          udb_emit_fn emit, void *ctx) {
    char escaped[192];
    json_escape(escaped, sizeof(escaped), message);
    (void)snprintf(core->response, sizeof(core->response),
                   "{\"id\":%" PRIu32 ",\"ok\":false,\"error\":{\"code\":\"%s\",\"message\":\"%s\"}}",
                   id, code, escaped);
    emit(ctx, core->response);
    flush_events(core, emit, ctx);
}

static bool is_json_ws(char c) {
    return c == ' ' || c == '\t' || c == '\r' || c == '\n';
}

void udb_core_handle_line(udb_core_t *core, const char *line, size_t len, udb_emit_fn emit,
                          void *ctx) {
    if (core == NULL || core->hal == NULL || line == NULL || emit == NULL) {
        return;
    }
    /* Tolerate CRLF transports. */
    while (len > 0 && (line[len - 1] == '\n' || line[len - 1] == '\r')) {
        len--;
    }
    /* Blank lines are ignored (JSONL streams sometimes carry keep-alives). */
    size_t first_non_ws = 0;
    while (first_non_ws < len && is_json_ws(line[first_non_ws])) {
        first_non_ws++;
    }
    if (first_non_ws == len) {
        return;
    }
    if (len > UDB_LINE_MAX) {
        respond_error(core, 0, "E_ARG", "line too long", emit, ctx);
        return;
    }
    if (!udb_json_parse(&core->doc, line, len)) {
        respond_error(core, 0, "E_ARG", "invalid JSON", emit, ctx);
        return;
    }
    int root = udb_json_root(&core->doc);
    if (udb_json_node_type(&core->doc, root) != UDB_JSON_OBJECT) {
        respond_error(core, 0, "E_ARG", "request must be a JSON object", emit, ctx);
        return;
    }

    int64_t id_value = 0;
    udb_json_status_t st = udb_json_get_int(&core->doc, root, "id", &id_value);
    if (st != UDB_JSON_FOUND || id_value < 1 || id_value > 4294967295LL) {
        respond_error(core, 0, "E_ARG", "id must be an integer in 1..4294967295", emit, ctx);
        return;
    }
    uint32_t id = (uint32_t)id_value;

    const char *cmd = NULL;
    if (udb_json_get_string(&core->doc, root, "cmd", &cmd) != UDB_JSON_FOUND || cmd[0] == '\0') {
        respond_error(core, id, "E_ARG", "cmd must be a non-empty string", emit, ctx);
        return;
    }
    int args = udb_json_get_node(&core->doc, root, "args");
    if (args >= 0 && udb_json_node_type(&core->doc, args) != UDB_JSON_OBJECT) {
        respond_error(core, id, "E_ARG", "args must be an object", emit, ctx);
        return;
    }

    /* The mechanical switch is authoritative: enforce interlocks before the
     * command sees the state. */
    sync_source(core);

    udb_error_t err;
    err.code = "E_HW";
    err.message = "unknown failure";
    if (!dispatch(core, cmd, args, emit, ctx, &err)) {
        respond_error(core, id, err.code, err.message, emit, ctx);
        return;
    }

    if (strlen(core->result) >= sizeof(core->result) - 1) {
        respond_error(core, id, "E_HW", "response too large", emit, ctx);
        return;
    }
    int written = snprintf(core->response, sizeof(core->response),
                           "{\"id\":%" PRIu32 ",\"ok\":true,\"result\":%s}", id, core->result);
    if (written < 0 || (size_t)written >= sizeof(core->response)) {
        respond_error(core, id, "E_HW", "response too large", emit, ctx);
        return;
    }
    emit(ctx, core->response);
    flush_events(core, emit, ctx);
}

bool udb_core_ui_action_ex(udb_core_t *core, udb_ui_action_t action,
                           udb_emit_fn emit, void *ctx,
                           const char **error_code) {
    if (error_code != NULL) {
        *error_code = NULL;
    }
    if (core == NULL || core->hal == NULL) {
        if (error_code != NULL) {
            *error_code = "E_HW";
        }
        return false;
    }
    sync_source(core);
    bool ok = false;
    udb_error_t err;
    err.code = "E_HW";
    err.message = "UI action failed";

    switch (action) {
        case UDB_UI_ACTION_PWR_TOGGLE:
            /* Reuse the protocol handlers so SOURCE/VTREF/fault interlocks,
             * event ordering and state updates stay identical. */
            ok = core->target_on ? cmd_power_target_off(core, 0, &err)
                                 : cmd_power_target_on(core, 0, &err);
            break;
        case UDB_UI_ACTION_RESET_PULSE:
            if (core->hal->reset_assert != NULL &&
                core->hal->reset_release != NULL &&
                core->hal->reset_assert(core->hal->ctx) == 0) {
                if (emit != NULL) {
                    core_wait(core, 20u, emit, ctx);
                } else if (core->hal->delay_ms != NULL) {
                    core->hal->delay_ms(core->hal->ctx, 20u);
                }
                ok = core->hal->reset_release(core->hal->ctx) == 0;
            }
            break;
        case UDB_UI_ACTION_AUTO_TOGGLE: {
            udb_range_mode_t mode =
                (core->range_mode == UDB_RANGE_MODE_AUTO) ? UDB_RANGE_MODE_HIGH
                                                          : UDB_RANGE_MODE_AUTO;
            if (core->hal->ext_range_set(core->hal->ctx, UDB_RANGE_HIGH) == 0) {
                bool changed = (core->range_mode != mode) ||
                               (core->ext_range != UDB_RANGE_HIGH);
                core->range_mode = mode;
                core->ext_range = UDB_RANGE_HIGH;
                if (changed) {
                    queue_power_state(core);
                }
                ok = true;
            }
            break;
        }
        case UDB_UI_ACTION_BOOT_TOGGLE: {
            bool new_boot0 = !core->boot0;
            if (core->hal->boot_set != NULL &&
                core->hal->boot_set(core->hal->ctx, new_boot0, core->boot1) == 0) {
                core->boot0 = new_boot0;
                ok = true;
            }
            break;
        }
        default:
            err.code = "E_ARG";
            err.message = "invalid UI action";
            break;
    }
    if (emit != NULL) {
        flush_events(core, emit, ctx);
    }
    if (!ok && error_code != NULL) {
        *error_code = err.code;
    }
    return ok;
}

bool udb_core_ui_action(udb_core_t *core, udb_ui_action_t action,
                        udb_emit_fn emit, void *ctx) {
    return udb_core_ui_action_ex(core, action, emit, ctx, NULL);
}

void udb_core_init(udb_core_t *core, const udb_hal_t *hal) {
    if (core == NULL || hal == NULL) {
        return;
    }
    memset(core, 0, sizeof(*core));
    core->hal = hal;
    core->target_mv = UDB_DEFAULT_TARGET_MV;
    core->target_ilim_ma = UDB_DEFAULT_TARGET_ILIM_MA;
    core->range_mode = UDB_RANGE_MODE_AUTO;
    core->ext_range = UDB_RANGE_HIGH;
    core->source = read_source(core);
    core->ev_head = 0;
    core->ev_count = 0;

    /* Belt-and-braces: the HAL must already boot safe, but never leave an
     * output or a low-range shunt selected on entry. */
    (void)hal->target_off(hal->ctx);
    (void)hal->ext_off(hal->ctx);
    (void)hal->ext_range_set(hal->ctx, UDB_RANGE_HIGH);
    core_buzzer_stop(core); /* safe-off the local UI buzzer as well */
    core->target_on = false;
    core->ext_on = false;
}
