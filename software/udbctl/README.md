# udbctl — UDB-CTL host CLI, simulator, and YAML recipes

First host-software milestone for the **Full-Featured Debug Console (UDB-1)**. It
implements the documented UDB-CTL JSONL core protocol, a deterministic device
simulator, a host CLI/library that speaks real JSONL over stdin/stdout (or a
serial CDC port), CSV capture, and a host-side YAML recipe runner.

> Status: host software / simulation only. It has **not** been validated against
> UDB-1 hardware or firmware (neither exists yet as a working device). See
> [Simulated vs real](#simulated-vs-real) and [Known limits](#known-limits-and-not-implemented).

Protocol sources: [report_v0.5.html](../../docs/report_v0.5.html) §6.2–6.6
(frames, core commands, events, CLI, YAML) plus the later decisions in
[report_v0.6.html](../../docs/report_v0.6.html) (`input` channel / `pd` alias),
[report_v0.7.html](../../docs/report_v0.7.html) (isolated input telemetry,
auto-range start-high), [report_v0.8.html](../../docs/report_v0.8.html)
(external supply 0–30 V / 5 A, target 2 A continuous / 3 A limit) and
[report_v0.9.html](../../docs/report_v0.9.html) §6.1 (`ilim_ma` 500–3000 mA,
high range 0–5 A). No files outside `software/` are modified by this milestone.

## Contents

```text
software/udbctl/
├── README.md                  this file
├── pyproject.toml             packaging + `udbctl` console script + package data
├── udbctl/
│   ├── protocol.py            JSONL envelopes, request validation, limits helpers
│   ├── simulator.py           UDB-CTL core simulator (state, ranges, faults, events)
│   ├── server.py              JSONL stdin/stdout server loop (telemetry while idle)
│   ├── transport.py           subprocess-pipe and serial transports
│   ├── client.py              UdbClient: requests, event buffering, error mapping
│   ├── operations.py          measure / telemetry high-level operations
│   ├── reporting.py           duration/channel parsing, CSV writers
│   ├── render.py              human-readable renderers
│   ├── macro.py               YAML recipe loading/validation/execution
│   ├── cli.py                 argparse CLI (the `udbctl` command)
│   ├── recipes/demo.yaml      built-in simulator demo recipe
│   └── __main__.py            `python -m udbctl`
├── examples/
│   ├── boot_current.yaml      real-device-compatible 3.3 V recipe
│   └── ext_auto_range.yaml    external-supply auto-range recipe (SOURCE=EXT)
└── tests/                     unittest suite (protocol, simulator, server, client,
                               macro, CLI, reporting) — no pytest required
```

## Requirements and running

- Python **3.9+** (developed/tested on Python 3.13, macOS).
- **PyYAML** for YAML recipes (installed in the current environment).
- **pyserial** only for `--device serial` (optional; installed here).
- Everything else is the Python standard library. Tests use `unittest`.

Run from this directory without installing:

```bash
cd software/udbctl
python3 -m udbctl --help
python3 -m udbctl demo
```

Optional editable install (provides the `udbctl` console script and includes
the demo recipe):

```bash
python3 -m pip install -e .
udbctl --version
```

## Quick start (built-in simulator)

The simulator is the default backend (`--device sim`). Every CLI invocation
speaks real UDB-CTL JSONL to a child `python -m udbctl serve` process over
pipes, so the protocol path is exercised even without hardware.

```bash
cd software/udbctl

# Scripted tour of target, GPIO, measurement, telemetry and ext auto-range.
# Uses a fresh private simulator; does not read or write your saved sim state.
python3 -m udbctl demo

# SOURCE is a mechanical switch and defaults to OFF (per v0.5), so select INT
# before enabling the target. SOURCE and all other sim state are saved between
# CLI invocations by default.
python3 -m udbctl sim set --source int
python3 -m udbctl target set --mv 3300 --ilim-ma 2000
python3 -m udbctl target on
python3 -m udbctl measure --channel target --duration 2s --interval-ms 50 --csv boot_current.csv
python3 -m udbctl telemetry --channels target,ext,input --interval-ms 100 --duration 10s --csv telemetry.csv
python3 -m udbctl target off

# Back to the documented factory defaults (SOURCE=OFF, target 3300 mV/2000 mA,
# loads 120/85 mA, ...).
python3 -m udbctl sim reset
```

`--sim-source {off,int,ext}` applies the simulated mechanical switch before a
single command (and persists it): e.g. `python3 -m udbctl --sim-source int
target on`. `--sim-fresh` ignores previously saved simulator state for that
invocation. A completely ephemeral run is possible with
`UDBCTL_SIM_STATE= python3 -m udbctl ...` (empty value).

> `demo` always uses a private temporary simulator state, so it never disturbs
> the saved state used by other commands.

## Simulated vs real

**What is real host software**

- JSONL framing/validation, request/response correlation, event buffering,
  sequential-request client, error-envelope mapping.
- The CLI, CSV writers and YAML recipe loader/runner.
- The simulator's protocol/state machine: SOURCE gating, setpoint limits,
  range mode/hysteresis, telemetry scheduling, GPIO direction/readback, fault
  latches, VTREF interlock, and state persistence.
- A serial transport using pyserial (JSONL over a USB CDC port) — implemented
  but **not tested against hardware**.

**What the simulator fakes**

- All voltages/currents/power are computed from constant, configurable
  "simulated load" numbers plus the selected output state. There is no analog
  model, noise, inrush, thermal behavior, or time-varying load. Reads are exact.
- Target load defaults to 120 mA; external load defaults to 85 mA with a
  12 000 mV supply. Input defaults to `data_hv`, 15 000 mV, 600 mA.
- External VTREF, input source validity and GPIO external input levels are
  simple configuration values (changed through the simulator-only `sim.set`
  command or `udbctl sim set`).
- The simulator's SOURCE switch is software-controlled (`--sim-source`,
  `sim set --source ...`, `sim_set` recipe step). Real firmware cannot change
  the mechanical switch; it only reads it.
- Timing uses real sleeps for the CLI/server. Unit tests inject a fake clock.
  Auto-range delay and rates are simulated, not measured. Telemetry is
  best-effort; samples are generated at the interval from a monotonic clock.
- `sim.set` and the `simulated: true` info flag do not exist on real firmware;
  `sim.set` there will return `E_UNKNOWN`.

**Not yet verified**

- No real device/firmware exists in this milestone; serial framing against real
  CDC behavior (DTR, enumeration, timeouts) is unverified.
- Exact result schemas for commands whose shapes were not fully specified in the
  docs are our choices (see [Interoperability notes](#interoperability-notes));
  firmware and host should be aligned before hardware bring-up.

## JSONL protocol implemented

One UTF-8 JSON object per line, LF terminated. Requests/responses are matched by
`id` (integer `1..4294967295`); events are asynchronous and have no `id`.
At most one request is outstanding and commands execute in order.

```text
→ {"id":1,"cmd":"info"}
← {"id":1,"ok":true,"result":{...}}
→ {"id":2,"cmd":"power.target.set","args":{"mv":3300,"ilim_ma":2000}}
← {"id":2,"ok":true,"result":{"mv":3300,"ilim_ma":2000,"on":false}}
← {"event":"power.state","ts_ms":123456,"data":{"source":"int","target_on":false,...}}
← {"event":"telemetry.sample","ts_ms":123506,"data":{"target":{...},"ext":null,...}}
→ {"id":3,"cmd":"power.target.on"}
← {"id":3,"ok":false,"error":{"code":"E_STATE","message":"..."}}
```

- Success responses contain `result` and no `error`; failures contain
  `error: {code,message}` and no `result`.
- Error codes: `E_ARG`, `E_RANGE`, `E_STATE`, `E_BUSY`, `E_HW`, `E_TIMEOUT`,
  `E_SAFETY`, `E_UNKNOWN` (plus host-side `E_IO`/`E_HOST` used by the CLI).
- Unknown request-envelope fields and unknown response/event fields are ignored
  for forward compatibility. Unknown **argument** keys are rejected with `E_ARG`
  by this simulator (strict, to catch typos).
- Malformed requests: invalid JSON, non-object JSON, or missing/invalid `id`
  produce `{"id":null,"ok":false,"error":{"code":"E_ARG",...}}`; the server keeps
  running. A valid `id` with a bad `cmd`/`args` is echoed.
- Unknown commands return `E_UNKNOWN` with the request id.
- Events and responses may arrive in bursts (e.g. telemetry queued while a long
  measure was running). Hosts must tolerate missing/extra samples and ignore
  unknown events/fields. `UdbClient` buffers events while requests are in flight.

### Core commands

Limits follow v0.9: target `ilim_ma` **500–3000 mA**; external supply range
**0–30 V / 5 A**. Units: mV, mA, mW, ms, Hz. Integers only.

| Command | Args | Behaviour / result |
|---|---|---|
| `info` | — | `fw`, `hw`, `serial`, `protocol`, `simulated`, `source`, `target{mv,ilim_ma,on,fault}`, `ext{on,range,range_mode,fault}`, `input{active,mv,ma,mw,valid}`, `vtref_mv`, `telemetry{active,channels,interval_ms}`, `capabilities[]`. |
| `power.target.set` | `{mv:1800|3300|5000, ilim_ma?:500..3000}` | Only while target output is **OFF**, else `E_STATE`. `ilim_ma` defaults to **2000** when omitted. Returns `{mv,ilim_ma,on:false}`. |
| `power.target.on` | — | Requires `SOURCE=INT`, no latched target fault, no external VTREF, and simulated load ≤ `ilim_ma`; else `E_STATE`/`E_SAFETY`. Idempotent if already on. Returns `{mv,ilim_ma,on:true}`. |
| `power.target.off` | — | Always allowed; immediate off; idempotent. Returns `{mv,ilim_ma,on:false}`. |
| `power.target.cycle` | `{off_ms?:50..5000, settle_ms?:0..2000}` | Requires `SOURCE=INT` and passes the same preconditions as `on`. Turns off (if on), waits `off_ms` (default **200**), turns on, waits `settle_ms` (default **0**). Allowed when already off (off is a no-op, then wait+on). Returns `{mv,ilim_ma,on:true,off_ms,settle_ms}`. |
| `power.ext.on` | — | Requires `SOURCE=EXT`, no latched ext fault, and simulated ext load ≤ 5000 mA; else `E_STATE`/`E_SAFETY`. Idempotent. In auto mode always starts in **high** range. Returns `{on:true,range,range_mode}`. |
| `power.ext.off` | — | Always allowed; idempotent. Returns `{on:false,range,range_mode}`. |
| `power.ext.cycle` | `{off_ms?:50..5000}` | Requires `SOURCE=EXT` and the same preconditions as `on`. Off, wait `off_ms` (default **200**), on. Allowed when already off. Returns `{on:true,range,range_mode,off_ms}`. |
| `power.ext.range.set` | `{mode:"auto"|"high"}` | `high` forces the 0–5 A range. `auto` enables 30/20 mA hysteresis and **restarts in high** (also when already in auto/low). Returns `{mode,range}`. |
| `measure.read` | `{channel:"target"|"ext"|"input"|"pd", duration_ms:10..60000, interval_ms?:10..1000}` | Blocking sampling; default interval **100 ms**. Samples at `t=0, interval, 2*interval, ... ≤ duration`, then waits the remainder. Returns aggregate statistics (below). |
| `gpio.config` | `{port:"ctrl"|"exp", channel:0..3, dir:"in"|"out"}` | Default all inputs. Returns the same fields. |
| `gpio.write` | `{port, channel:0..3, value:0|1}` | Only when the pin is `out`, else `E_STATE`. Returns `{port,channel,value}`. |
| `gpio.read` | `{port?:"ctrl"|"exp"}` | With `port`: `{port,values:[0..3]}`; without: `{ctrl:[...],exp:[...]}`. `out` pins read their latch; `in` pins read simulated external levels. |
| `telemetry.start` | `{channels:["target"|"ext"|"input"|"pd"], interval_ms:50..1000}` | Required non-empty channel list and interval. `pd` is normalized to `input`; duplicates are removed. Starting while active **replaces** the running session. Returns `{active:true,channels,interval_ms}`. |
| `telemetry.stop` | — | Stops and clears the session; idempotent. Returns `{active:false,channels:[],interval_ms:null}`. |
| `fault.clear` | — | Clears latched faults only if the fault condition is gone; otherwise `E_STATE`. Returns `{cleared:bool,faults:[]}` (`cleared:false` when nothing was latched). |
| `sim.set` | see below | **Simulator-only extension**, not part of UDB-CTL. Real firmware should return `E_UNKNOWN`. |

Additional simulator-only commands are not exposed: `selftest`, `boot.set`,
`reset.pulse`, `spi.xfer`, `i2c.*`, `trigger.*`, `buzzer.beep`, `macro.*`.

### SOURCE, VTREF, and faults

SOURCE models the v0.5 mechanical interlock (OFF / INT / EXT), default **OFF**:

- `source=off`: target and ext outputs are forced off; `power.target.on/cycle`
  and `power.ext.on/cycle` fail `E_STATE`.
- `source=int`: only target on/cycle allowed; J13 path.
- `source=ext`: only ext on/cycle allowed.
- `power.*.off` is always accepted. Switching source via `sim.set` forces any
  no-longer-selected output off and emits `power.state`.

External VTREF: `sim.set {"external_vtref_mv": 1..5500}` models a target that is
already powered externally. `power.target.on`/`cycle` then fail `E_SAFETY`
until VTREF is removed; `info.vtref_mv` reports it. Applying a nonzero external
VTREF while the target is on is rejected with `E_STATE`. `info.vtref_mv` equals
the target setpoint while the target is on.

Faults (simulated): if target load > `ilim_ma` when enabling target, or ext load
> 5000 mA when enabling ext, the command fails `E_SAFETY`, the output stays off,
and a latched `E_OVERCURRENT` fault is recorded. Raising a load above the limit
while an output is on trips it immediately (output off, `fault` + `power.state`
events). `fault.clear` is refused while the corresponding load is still over
the limit. `sim.set {"target_load_ma": ...}` accepts 0–5000 mA; ext load
0–8000 mA (above 5000 deliberately allows fault injection).

### Auto-range model

- `high` mode: forced high (0–5 A), never descends.
- `auto` mode: starts **high** when ext turns on, after `power.ext.cycle`, or
  after `power.ext.range.set auto`; low → high immediately above **30 mA**;
  high → low after the current stays below **20 mA** for **100 ms**; 20–30 mA
  is the hysteresis band (stays in the current range).
- If the load drops below 20 mA while already on/high, the 100 ms dwell starts
  at the `sim.set`; the switch happens on the next sample/tick at or after the
  dwell. Range switches emit `power.state` and are reflected in subsequent
  samples and `measure.read` (`range`, `range_switched`).
- `measure.read` on `ext` returns final `range`, `range_mode`,
  `range_switched`; telemetry `ext` objects include `range`.

### `measure.read` result shape

Flat fields (all integer; averages rounded half up):

```
channel, samples, start_ts_ms, end_ts_ms, duration_ms, interval_ms,
avg_mv, min_mv, max_mv, last_mv,
avg_ma, min_ma, max_ma, last_ma,
avg_mw, min_mw, max_mw, last_mw,
range, range_mode, range_switched        # ext only
active, active_changed                   # input only
```

`samples = duration_ms // interval_ms + 1`; `start_ts_ms`/`end_ts_ms` are
monotonic milliseconds from the device clock; `end_ts_ms - start_ts_ms =
duration_ms`. Target readings are 0 when off; ext readings are 0 when the ext
path is off (including when SOURCE is not EXT); input always reports the
configured input state. `measure.read` does not retain raw samples — use
telemetry when you need a time series.

### Telemetry

`telemetry.start` makes the device emit `telemetry.sample` events at the
interval (first sample one interval later) until `telemetry.stop`. Data keys are
always `target`, `ext`, `input`, `pd`; channels that were not requested are
`null`. When `input` is requested, both `input` and the v0.5 legacy `pd` key
carry the same object. Examples:

```json
{"event":"telemetry.sample","ts_ms":123506,"data":{
  "target":{"mv":3300,"ma":120,"mw":396},
  "ext":{"mv":0,"ma":0,"mw":0,"range":"high"},
  "input":{"mv":15000,"ma":600,"mw":9000,"active":"data_hv"},
  "pd":{"mv":15000,"ma":600,"mw":9000,"active":"data_hv"}}}
```

When `ext` is not requested it is `null`. Input objects include `active`;
ext objects include `range`. (`valid` is only in `info`, not in samples.)
Telemetry is not persisted in the simulator state file and does not survive a
`serve` restart.

### Simulator-only `sim.set`

Configures the simulated environment; not part of UDB-CTL. Allowed args (all
optional; unknown keys rejected; validation is atomic):

| Arg | Range / values | Effect |
|---|---|---|
| `source` | `off|int|ext` | Change SOURCE; forces unselected outputs off. |
| `target_load_ma` | 0–5000 | Simulated target load. > `ilim_ma` while target on trips it. |
| `ext_load_ma` | 0–8000 | Simulated ext load. > 5000 mA while ext on trips it. |
| `ext_supply_mv` | 0–30000 | Simulated external supply voltage. |
| `external_vtref_mv` | 0–5500 | Simulated external VTREF. |
| `input` | `{active?: data_hv|pd_power|data_5v|none, mv?:0..30000, ma?:0..5000}` | Simulated input source/levels. Changing `active` loads defaults: data_hv 15000/600, pd_power 15000/500, data_5v 5000/900, none 0/0. `none` forces 0/0. |
| `gpio_input` | `{ctrl?: [0|1 x4], exp?: [0|1 x4]}` | External levels seen when a pin is an input. |

Result: `{source, target_load_ma, ext_load_ma, ext_supply_mv, external_vtref_mv,
input:{active,mv,ma}, faults:{target,ext}, gpio_input:{ctrl,exp}}`. `sim.set {}
returns the current configuration.

### Asynchronous events

| Event | When | Data |
|---|---|---|
| `telemetry.sample` | Every telemetry interval while active | `{target,ext,input,pd}` as above. |
| `power.state` | Target/ext switch, SOURCE, target voltage/limit, ext range mode/range changes (including range hysteresis and `sim.set` source forcing) | `{source,target_on,target_mv,target_ilim_ma,ext_on,ext_range,ext_range_mode}` |
| `input.state` | `sim.set` changes the active input source | `{active,valid,ts_ms}` |
| `fault` | Simulated overcurrent trip (latched) | `{code:"E_OVERCURRENT",channel:"target"|"ext",latched:true}` |

Not implemented: `macro.state`, `trigger.captured` (no on-device macros/trigger
commands in this milestone).

## Simulator state persistence

To make separate CLI invocations behave like one device, the built-in simulator
persists state in a JSON file and passes `--state-file` to its child server:

- Resolution order: `--sim-state PATH` → `$UDBCTL_SIM_STATE` (empty string means
  ephemeral) → default `$TMPDIR/udbctl-sim-<uid>.json`.
- Persisted: serial, SOURCE, target setpoint/on/fault, ext on/range/range_mode/
  fault, GPIO directions/output latches/input levels, simulated loads, input
  state, external VTREF.
- Not persisted: telemetry session, queued events, clock.
- The file is saved after every handled request. Outputs inconsistent with
  SOURCE (e.g. target on while SOURCE=EXT) are forced off on load.
- `--sim-fresh` ignores an existing state file for that invocation and writes a
  fresh state after the first request. `sim reset` deletes the saved state and
  starts fresh. A corrupt/unsupported state file is a hard error (exit 2);
  `--sim-fresh` or `sim reset` recovers it.
- The state file is not locked: do not run concurrent mutating CLI commands
  against the same simulator state; it is a single-user development aid.
- For a long-running JSONL simulator, `serve --state-file PATH [--fresh]` offers
  the same persistence. When the file already exists, its saved fields win;
  serve seed flags only initialize a new state. The CLI's `--sim-source` is
  applied as a `sim.set` after connect, so it always overrides saved state.

## CLI reference

Run `udbctl --help` or `udbctl <command> --help` for argparse help. Common
options can be placed before the command (`udbctl --json info`) or after the
leaf command (`udbctl info --json`).

| Option | Meaning |
|---|---|
| `--device {sim,serial}` | Backend; default `sim`. |
| `--serial-port PORT` | Serial port for `--device serial` (e.g. `/dev/cu.usbmodemXXXX`). |
| `--baud N` | Serial baudrate (default 115200); USB CDC ignores line coding mostly. |
| `--json` | Emit protocol JSONL frames on stdout instead of human text. |
| `--timeout SEC` | Override per-request timeout (defaults are command-aware: measure duration + 10 s, cycle timings + 10 s, else 10 s). |
| `--sim-source {off,int,ext}` | Simulator only: apply SOURCE before the command (persisted). |
| `--sim-state PATH` | Simulator state file (`""` = ephemeral). |
| `--sim-fresh` | Simulator only: ignore existing saved state for this invocation. |

Exit codes: `0` success; `1` device error / recipe step failure / raw request
returned an error; `2` CLI usage, recipe validation, or host transport error;
`130` interrupted.

### Command → protocol mapping

| CLI | Protocol / behaviour |
|---|---|
| `info` | `info` |
| `target set --mv {1800,3300,5000} [--ilim-ma N]` | `power.target.set` (`ilim_ma` omitted → device default 2000) |
| `target on` / `target off` | `power.target.on` / `power.target.off` |
| `target cycle [--off-ms N] [--settle-ms N]` | `power.target.cycle` |
| `ext on` / `ext off` | `power.ext.on` / `power.ext.off` |
| `ext cycle [--off-ms N]` | `power.ext.cycle` |
| `ext range {auto,high}` | `power.ext.range.set` |
| `measure --channel {target,ext,input,pd} [--duration 2s] [--interval-ms 50] [--range auto|high] [--csv FILE]` | Optional `power.ext.range.set` (only for ext) then `measure.read`. Maintained docs' `--range` convenience. |
| `telemetry [--channels target,ext,input] [--interval-ms 100] [--duration 10s] [--csv FILE]` | `telemetry.start`, collect events host-side, `telemetry.stop` |
| `gpio config --port {ctrl,exp} --channel N --dir {in,out}` | `gpio.config` |
| `gpio write --port {ctrl,exp} --channel N --value {0,1}` | `gpio.write` |
| `gpio read [--port {ctrl,exp}]` | `gpio.read` |
| `fault clear` | `fault.clear` |
| `sim set [--source ...] [--target-load-ma ...] ...`, `sim show`, `sim reset` | `sim.set` / delete saved state + fresh sim (simulator only) |
| `sequence validate RECIPE.yaml` | Parse/validate only; no device connection. |
| `sequence run RECIPE.yaml [--keep-power-on-error]` | Host YAML recipe (see below). |
| `raw [JSON ...]` | Raw JSONL requests; prints every received frame. |
| `demo` | Run built-in demo recipe on a fresh private simulator. |
| `serve` | Run the built-in simulator as a JSONL device on stdin/stdout. |

Durations accept `ms`/`s` suffixes (`2s`, `250ms`, `1.5s`) or a bare number of
milliseconds. `--channel pd` and channel name `pd` are aliases of `input`.

**`--json` mode.** Each response/event is printed as one compact JSON object,
exactly as received from the device. Composite commands can print multiple
frames: `measure --channel ext --range auto` prints the `power.ext.range.set`
response followed by the `measure.read` response; `telemetry` prints the
`telemetry.start` response, every event in arrival order, then the
`telemetry.stop` response. On a device error the error envelope is printed and
the exit code is 1. Host-side usage errors go to stderr and produce no stdout
frames. `raw` always emits JSONL regardless of `--json`.

**`measure --csv`.** The protocol's `measure.read` returns aggregate statistics
only and does not retain raw samples, so this CSV has a **single data row** with
the averages/min/max/last, sample count, timing and ext/input metadata. For a
time series use `telemetry --csv`. CSV paths are relative to the current working
directory.

**`telemetry`.** `--duration` is a host-side collection window (default 1 s,
maximum 1 h; not a protocol field). A small grace period (≤ half an interval,
capped at 50 ms) is added so the last due sample is not lost; the sample count
can therefore differ by about one from `duration/interval` and sampling is
best-effort. With `--csv`, rows are written after stopping and human mode prints
only a summary plus non-sample events; without `--csv`, human mode prints each
sample live. In `--json` mode all frames are printed, including events that race
with the stop response (those are printed after the stop response).

**`raw`.** Inputs are JSON objects with `cmd`, optional `args` and optional
`id`; other envelope fields are ignored (the host rebuilds the request). If
`id` is omitted the host auto-assigns one; explicit ids are sent as given and
advance the auto-id counter. Device errors are printed and the next request
continues (exit 1 at the end). Host/transport errors abort (exit 2). Requests
come from positional arguments (each may contain newlines) or stdin. After all
requests, `--follow-ms N` keeps printing events for N ms — useful with
`telemetry.start` without a stop. Example:

```bash
printf '%s\n' \
  '{"cmd":"info"}' \
  '{"cmd":"power.target.set","args":{"mv":5000,"ilim_ma":2500}}' \
  '{"cmd":"power.target.on"}' \
  '{"cmd":"measure.read","args":{"channel":"target","duration_ms":100,"interval_ms":20}}' \
  '{"cmd":"power.target.off"}' |
  python3 -m udbctl --sim-source int raw
```

**`serve`.** Device-side JSONL endpoint for the simulator:

```bash
printf '%s\n' \
  '{"id":1,"cmd":"info"}' \
  '{"id":2,"cmd":"power.target.on"}' |
  python3 -m udbctl serve --source int --state-file /tmp/udbctl-sim.json
```

`serve` prints only JSONL to stdout; startup/state errors go to stderr with exit
code 2. It keeps running until stdin reaches EOF, emitting due telemetry events
while waiting for the next request. On EOF it flushes remaining queued events and
exits 0. Options: `--source` (default `off`), `--serial` (default
`UDB1-SIM-0001`), `--target-load-ma` (120), `--ext-load-ma` (85),
`--ext-supply-mv` (12000), `--input-active` (data_hv), `--input-mv`,
`--input-ma`, `--external-vtref-mv` (0), `--state-file PATH`, `--fresh`. Seed
flags only apply when the state file does not exist or `--fresh` is given.

**Serial backend.** `udbctl --device serial --serial-port /dev/cu.usbmodemXXXX
info` speaks the same JSONL protocol over pyserial (no flow control, 115200
default). pyserial is optional and only imported for `--device serial`. This
path is implemented but untested on hardware; use the same commands and
`--json`/`--timeout` options. `--sim-*` options are rejected for serial.
`sim ...` commands and `demo` require the simulator.

**`demo`.** Runs `udbctl/recipes/demo.yaml` (15 steps) on a fresh private
simulator: sim config, target 3.3 V on, GPIO config/write/read, target measure,
telemetry capture, safe target off, SOURCE→EXT with 15 mA load, auto-range
measure (high→low), state assertions, outputs off. It ignores saved simulator
state and `--sim-state`/`--sim-fresh`, and rejects `--device serial`.
`--json` emits step records + a final summary.

## YAML recipes (host sequences)

Recipes follow the v0.5 format: top-level `name`, optional `description`,
`steps:`, plus optional `on_error`. Each step is a single-key mapping. Recipes
are **host** sequences; on-device Flash macros (`macro.*`) are not implemented.

```yaml
name: boot_current
description: Power a 3.3 V target, capture current/telemetry and drive one GPIO
on_error: safe_off
steps:
  - power_target: {state: off}                 # YAML 1.1 off/on booleans are accepted
  - power_target: {state: on, mv: 3300, ilim_ma: 2000}
  - wait: {ms: 100}
  - measure: {channel: target, duration_ms: 600, interval_ms: 50, file: boot_current.csv}
  - telemetry: {channels: [target, input], interval_ms: 100, duration_ms: 500, file: telemetry.csv}
  - gpio: {op: config, port: exp, channel: 0, dir: out}
  - gpio: {op: write, port: exp, channel: 0, value: 1}
  - gpio: {op: read, port: exp}
  - assert: {source: int, target_on: true, target_mv: 3300, current_between_ma: [1, 500]}
  - power_target: {state: off}
```

Run the shipped examples:

```bash
# Real-device-compatible recipe; on the simulator, select SOURCE=INT.
python3 -m udbctl --sim-fresh --sim-source int sequence run examples/boot_current.yaml
# External-supply auto-range recipe; requires SOURCE=EXT.
python3 -m udbctl --sim-fresh --sim-source ext sequence run examples/ext_auto_range.yaml

python3 -m udbctl sequence validate examples/boot_current.yaml
python3 -m udbctl sequence validate examples/ext_auto_range.yaml --json
```

Output files named in `file:` fields are written relative to the current working
directory. Recipes from untrusted sources should be reviewed: they can drive
outputs and write files (there is no arbitrary shell `run` step, see below).

### Supported steps

| Step | Fields | Execution / protocol |
|---|---|---|
| `power_target` | `{state: on|off|cycle, mv?:1800|3300|5000, ilim_ma?:500..3000, off_ms?:50..5000, settle_ms?:0..2000}` | If `mv`/`ilim_ma` are present, first sends `power.target.set` (output must already be OFF; if only `ilim_ma` is given, current `info.target.mv` is used). Then `power.target.on/off/cycle`. `off_ms`/`settle_ms` only with `cycle`. `mv`/`ilim_ma` are not valid with `off`. |
| `power_ext` | `{state: on|off|cycle, range?:auto|high, off_ms?:50..5000}` | If `range` is present, first sends `power.ext.range.set`. Then `power.ext.on/off/cycle`. `off_ms` only with `cycle`. |
| `wait` | `{ms:0..600000}` | Host sleep (does not send a protocol command). |
| `measure` | `{channel, duration_ms:10..60000, interval_ms?:10..1000, range?:auto|high, file?:path}` | `measure.read` (ext `range` sends `power.ext.range.set` first). With `file`, writes the aggregate CSV. Step result is the measure result. |
| `telemetry` | `{channels:[...], interval_ms:50..1000, duration_ms:10..3600000, file?:path}` | Host-side telemetry capture (`telemetry.start` … events … `telemetry.stop`). With `file`: writes telemetry CSV; step result is `{count}`. Without `file`: step result is `{count, samples:[telemetry event envelopes]}`. |
| `gpio` | `{op: config|write|read, port, channel?, dir?, value?}` | Maps to `gpio.config` / `gpio.write` / `gpio.read`. For `read`, `port` is optional. |
| `assert` | `{source?, target_on?, target_mv?, target_ilim_ma?, ext_on?, ext_range?, ext_range_mode?, input_active?, telemetry_active?, channel?, current_between_ma?: [min,max]}` | Host-side check. State fields are checked against `info`; `current_between_ma` runs a 10 ms `measure.read` on `channel` (default `target`) and checks `avg_ma`. One or more conditions required. Failure raises `E_ASSERT` with expected/observed. |
| `sim_set` | same args as protocol `sim.set` | **Simulator-only** extension; real firmware returns `E_UNKNOWN` (step fails). |

Validation happens for the entire recipe **before any command is sent**.
`sequence validate` performs this schema validation only; state-dependent
failures (e.g. setpoint change while output is on) are only detectable at run
time.

Unsupported/documented steps: `boot`, `reset`, `uart`, `swo`, `spi`, `i2c`,
`trigger_out`, `trigger_wait`, `run`, `buzzer`. They are rejected with a clear
error at validation time. In particular **`run` (host shell command) is
intentionally not implemented** in this milestone; `uart`/`swo` need data
channels that are out of scope here. Unsupported `assert` fields
(`uart_contains`, `pwr_good`, `trigger`) are also rejected.

YAML 1.1 note: PyYAML turns unquoted `on`/`off`/`yes`/`no` into booleans. The
loader maps booleans back to `"on"`/`"off"` for `state` and `source` fields, so
the natural unquoted syntax shown in the docs works. Quoting (`state: "off"`)
also works. Boolean assert fields (`target_on`, `ext_on`, `telemetry_active`)
require real booleans (`true`/`false`).

### Failure policy

Default `on_error: safe_off`: when a step fails at runtime (device error,
assertion, CSV write error, etc.), the runner stops at that step and attempts
`power.target.off` then `power.ext.off` as a best-effort safe state. The failed
step is reported, plus whether safe-off succeeded. Set `on_error: keep` in the
recipe or pass `--keep-power-on-error` to leave outputs as they are. Pre-run
validation errors abort before anything is powered.

`sequence run --json` prints one JSON object per completed/failed step
(`step, action, args, ok, result|error, file?`) and a final
`{sequence, ok, steps, completed, ...}` summary (failure summaries include
`failed_step`, `failed_action`, `error`, `safe_off_attempted`,
`safe_off_errors`). Human mode prints a header and indented result per step.
Exit code 1 on any step failure.

## CSV formats

`measure --csv` and the YAML `measure` `file:` write one header + one aggregate
row. Columns:

```text
channel,samples,start_ts_ms,end_ts_ms,duration_ms,interval_ms,
avg_mv,min_mv,max_mv,last_mv,avg_ma,min_ma,max_ma,last_ma,
avg_mw,min_mw,max_mw,last_mw,range,range_mode,range_switched,
active,active_changed
```

`telemetry --csv` and YAML `telemetry` `file:` write one row per
`telemetry.sample`:

```text
ts_ms,target_mv,target_ma,target_mw,ext_mv,ext_ma,ext_mw,ext_range,
input_mv,input_ma,input_mw,input_active
```

Cells for channels that were not requested (protocol `null`) are empty; booleans
are `true`/`false`. The legacy `pd` key is written into the `input_*` columns.
Files are LF-terminated UTF-8, written with the Python `csv` module. `measure`
CSV is aggregate-only by protocol design (see above).

## Library use

Everything the CLI does is available to Python:

```python
from udbctl.client import UdbClient
from udbctl.transport import simulator_transport

with UdbClient(simulator_transport(source="int", fresh=True)) as client:
    print(client.request("info"))
    client.request("power.target.set", {"mv": 3300, "ilim_ma": 2000})
    client.request("power.target.on")
    result = client.request(
        "measure.read", {"channel": "target", "duration_ms": 200, "interval_ms": 50}
    )
    print(result["avg_mv"], result["avg_ma"])
    print(client.request("power.target.off"))
```

Direct simulator use without JSONL (deterministic tests can inject a clock):

```python
from udbctl.simulator import Simulator

sim = Simulator(source="int")          # factory default SOURCE is OFF
print(sim.handle_request({"id": 1, "cmd": "power.target.set", "args": {"mv": 3300}}))
print(sim.handle_request({"id": 2, "cmd": "power.target.on"}))
print(sim.handle_request({"id": 3, "cmd": "telemetry.start", "args": {"channels": ["target"], "interval_ms": 50}}))
events = sim.drain_events()            # events due at the current real clock
print(events)
```

For a JSONL server over arbitrary streams use
`udbctl.server.JsonlServer(device, in_stream=..., out_stream=...)` or
`serve(device, ...)`. `UdbClient` exposes `call` (full envelope), `request`
(result only), `poll_event`, `drain_events` and maps error envelopes to
`UdbError(code, message, request_id, response)`.

## Tests and self-check

```bash
cd software/udbctl
python3 -m unittest discover -s tests -v
```

The suite currently has **180 tests** and takes about 20–25 s on the host. It is
pure `unittest` (no pytest). Coverage includes:

- `test_protocol.py` — JSONL encoding, request validation, error codes, helpers.
- `test_simulator.py` — defaults/limits, SOURCE gating, target/ext cycles,
  auto-range hysteresis, measurement statistics/sample counts, telemetry
  scheduling and shapes, GPIO, faults/VTREF, `sim.set`, state persistence and
  corrupt-state handling. Uses a fake clock for deterministic timing.
- `test_server.py` — JSONL framing, malformed input resilience, event ordering,
  real-time telemetry emission while idle, response/event interleaving.
- `test_client.py` — request/response matching, event buffering, unknown/bad
  line tolerance, error mapping, timeouts, EOF, explicit ids, subprocess
  integration.
- `test_macro.py` — recipe validation, YAML `on`/`off` coercion, execution,
  safe-off/keep policy, assert behavior, CSV capture.
- `test_cli.py` — help, info, state persistence across invocations,
  `--sim-fresh`, GPIO, measure/CSV, telemetry/CSV/JSON, raw mode, follow events,
  sequence run/validate and examples, failure/keep, sim/ext/fault flows,
  `serve` stdio and state file, demo.
- `test_reporting.py` — duration/channel parsing, CSV writers.

Some tests spawn `python -m udbctl serve` subprocesses; no network or hardware
is needed. Serial tests only assert that opening a nonexistent port fails.

Manual smoke commands used during development (fresh/isolated state where shown):

```bash
cd software/udbctl
python3 -m udbctl demo
python3 -m udbctl --sim-state /tmp/udbctl-demo-state.json --sim-fresh info
python3 -m udbctl --sim-state /tmp/udbctl-demo-state.json --sim-fresh --sim-source int \
  target set --mv 3300 --ilim-ma 2500
python3 -m udbctl --sim-state /tmp/udbctl-demo-state.json target on
python3 -m udbctl --sim-state /tmp/udbctl-demo-state.json \
  measure --channel target --duration 200ms --interval-ms 50 --csv /tmp/udbctl-measure.csv
python3 -m udbctl --sim-state /tmp/udbctl-demo-state.json \
  telemetry --channels target,ext,input --interval-ms 50 --duration 200ms --csv /tmp/udbctl-telemetry.csv
echo '{"id":1,"cmd":"info"}' | python3 -m udbctl --sim-state /tmp/udbctl-demo-state.json raw
```

## Interoperability notes (choices where the docs left room)

These are implemented by the simulator and expected by the CLI/recipe runner.
They should be reconciled with firmware before hardware bring-up:

- `info` includes extra fields beyond the v0.5 example: `hw`, `protocol`,
  `simulated`, `vtref_mv`, `telemetry`, `capabilities` (array of command names),
  full `target`/`ext` state objects. Hosts ignore unknown fields.
- `measure.read`: flat aggregate fields listed above; averages/rounded
  half-up; sample count `duration//interval + 1`; scheduled timestamps.
- `power.*.cycle`: result includes `off_ms` (and `settle_ms` for target);
  idempotent on/off; cycle is accepted from the off state and always waits
  `off_ms` before turning on.
- `telemetry.sample` includes both `input` and legacy `pd`; all four keys are
  always present (unrequested = `null`).
- `telemetry.start` requires both `channels` and `interval_ms`; starting while
  active replaces the session. `interval_ms` default 100 exists only in the CLI,
  not in the protocol.
- `measure.read` default `interval_ms` 100 when omitted. `power.*.cycle` default
  `off_ms` 200, `settle_ms` 0. These defaults are simulator choices where the
  protocol docs gave ranges but no default.
- `gpio.read` shapes: `{port,values}` with a port, `{ctrl,exp}` without.
- Malformed envelopes get `id:null`; command errors echo the request id.
- Unknown request argument keys are rejected with `E_ARG` by the simulator.
- `power.ext.range.set auto` resets to high (including when already auto/low);
  auto on enable/cycle starts high.
- `fault`, `fault.clear`, and `sim.set` are extensions/behaviors beyond the
  minimal command table: `fault`/`fault.clear` are documented in v0.5; `sim.set`
  is simulator-only. VTREF is modeled from the documented v0.5 `on` check.
- Errors carry free-form human messages; only `error.code` should be relied on.
  `error.message` is not part of a stable contract.

## Known limits and not implemented

- Host milestone only: no firmware, hardware, schematic, or `.easyeda` changes.
- Not implemented commands: `selftest`, `boot.set`, `reset.pulse`, `spi.xfer`,
  `i2c.scan`, `i2c.xfer`, `trigger.pulse`, `trigger.arm`, `buzzer.beep`,
  `macro.list/run/stop`, `fault` events from real protection, `uart`/`swo` data
  channels, and on-device local macros. Unknown commands get `E_UNKNOWN`.
- YAML steps `boot`, `reset`, `uart`, `swo`, `spi`, `i2c`, `trigger_out`,
  `trigger_wait`, `run`, `buzzer` are not implemented and are rejected before
  execution. `assert` supports state checks and current-range only.
- `measure --csv` is aggregate-only (protocol limitation); use `telemetry` for
  raw time series. There is no single command that returns both raw samples and
  aggregate statistics; run `telemetry --csv` and `measure` separately if both
  are needed.
- Serial backend is untested on hardware. No auto-detection of ports; pass
  `--serial-port`. No UART/SWO logging.
- Simulator is not a safety or electrical model: constant loads, ideal
  supplies, simple overcurrent latch, no noise/transients/thermal behavior;
  timebase is best-effort and can burst telemetry after blocking commands.
- State persistence is a single-user temp file without locking; concurrent CLI
  invocations against the same state can race (last writer wins).
- `--sim-state`/`--sim-fresh` and `sim ...` commands do not apply to serial
  devices. `demo` is simulator-only.
- Test suite requires PyYAML (installed); serial tests only exercise failure to
  open; no tests require a physical device.

## References

- [README.md](../../README.md) — project overview and confirmed decisions.
- [CHANGELOG.md](../../CHANGELOG.md) — version history (v0.5 protocol/CLI/YAML
  introduced; v0.6–v0.9 changes reflected above).
- [docs/report_v0.5.html](../../docs/report_v0.5.html) §6.2–6.6.
- [docs/report_v0.6.html](../../docs/report_v0.6.html) §7 (input source, `pd`
  alias).
- [docs/report_v0.7.html](../../docs/report_v0.7.html) §6 (input telemetry,
  range start high).
- [docs/report_v0.8.html](../../docs/report_v0.8.html) §6 (30 V/5 A ext, target
  2 A/3 A).
- [docs/report_v0.9.html](../../docs/report_v0.9.html) §6.1 (protocol/CLI
  boundary: `ilim_ma` 500–3000 mA, high range 0–5 A).
