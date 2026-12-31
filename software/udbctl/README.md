# udbctl — UDB-CTL host CLI, simulator, and YAML recipes

Host software for the **Full-Featured Debug Console (UDB-1)**: a Python package,
CLI, JSONL client, deterministic device simulator, CSV capture, and a host-side
YAML recipe runner.

> **Protocol ownership:** the committed firmware core in
> [`firmware/src/udb_core.c`](../../firmware/src/udb_core.c) and its
> [`firmware/README.md`](../../firmware/README.md) are canonical for the shared
> UDB-CTL subset. This host software has been reconciled with it (see
> [Firmware interoperability](#firmware-interoperability)); simulator-only
> features are additive and documented separately.

Status: host software + simulated device; **not validated against UDB-1
hardware** (no working device exists yet). The serial backend is implemented
but untested on hardware. See [Simulated vs real](#simulated-vs-real) and
[Known limits](#known-limits-and-not-implemented).

Protocol background: [report_v0.5.html](../../docs/report_v0.5.html) §6.2–6.6
(frames, core commands, events, CLI, YAML), plus the later decisions in v0.6
(input source / `pd` alias), v0.7 (isolated input telemetry), v0.8 (external
supply 0–30 V / 5 A, target 2 A continuous / 3 A limit), and v0.9
(`ilim_ma` 500–3000 mA; high range 0–5 A). Where those documents and the
firmware disagree, the firmware core wins.

## Contents

```text
software/udbctl/
├── README.md                  this file
├── pyproject.toml             packaging, `udbctl` console script, package data
├── udbctl/
│   ├── protocol.py            UDB-CTL JSONL framing/validation, limits, helpers
│   ├── simulator.py           firmware-canonical simulator + simulator-only extras
│   ├── server.py              JSONL stdin/stdout server loop (telemetry while idle)
│   ├── transport.py           subprocess-pipe and pyserial transports
│   ├── client.py              UdbClient: requests, event buffering, error mapping
│   ├── operations.py          measure / telemetry high-level operations
│   ├── reporting.py           duration/channel parsing, measure flattening, CSVs
│   ├── render.py              human-readable renderers for firmware & sim shapes
│   ├── macro.py               YAML recipe loading/validation/execution
│   ├── cli.py                 argparse CLI (the `udbctl` command)
│   ├── recipes/demo.yaml      built-in simulator demo recipe
│   └── __main__.py            `python -m udbctl`
├── examples/
│   ├── boot_current.yaml      real-device/firmware-compatible 3.3 V recipe
│   └── ext_auto_range.yaml    external-supply auto-range recipe (SOURCE=EXT)
└── tests/
    ├── test_protocol.py, test_simulator.py, test_server.py,
    ├── test_client.py, test_macro.py, test_cli.py, test_reporting.py,
    ├── test_target_ctrl.py, test_buzzer.py, test_selftest.py, test_fault.py
    └── test_firmware_interop.py   optional firmware host-harness interop tests
```

## Requirements and running

- Python **3.9+** (developed/tested on Python 3.13, macOS).
- **PyYAML** for YAML recipes.
- **pyserial** only for `--device serial`.
- `unittest` (standard library) for tests — no pytest.
- For the firmware interop tests: a C11 host compiler and the committed
  firmware harness built with `make -C firmware host` (details below).

Run from this directory without installing:

```bash
cd software/udbctl
python3 -m udbctl --help
python3 -m udbctl demo
```

Optional editable install (provides the `udbctl` console script and packages the
demo recipe):

```bash
python3 -m pip install -e .
udbctl --version
```

## Quick start (built-in simulator)

`--device sim` is the default. Each CLI invocation spawns
`python -m udbctl serve` and speaks real UDB-CTL JSONL over pipes, so the
protocol path is exercised even without hardware.

SOURCE is the simulated mechanical switch and defaults to **OFF** (firmware /
v0.5 default), so select INT before enabling the target. Simulator state
persists between CLI invocations.

```bash
cd software/udbctl

# Scripted tour (target, GPIO, measure, telemetry, SOURCE=EXT auto-range).
# Uses a fresh private simulator state; it does not touch your saved state.
python3 -m udbctl demo

python3 -m udbctl sim set --source int     # SOURCE=INT; persisted
python3 -m udbctl target set --mv 3300 --ilim-ma 2000
python3 -m udbctl target on
python3 -m udbctl measure --channel target --duration 2s --interval-ms 50 --csv boot_current.csv
python3 -m udbctl telemetry --channels target,ext,pd --interval-ms 100 --duration 10s --csv telemetry.csv
python3 -m udbctl boot set --boot0 1 --boot1 0     # J12 target BOOT straps
python3 -m udbctl reset pulse --ms 50             # shared J12/SWD nRESET pulse
python3 -m udbctl buzzer beep --ms 150            # local UI buzzer (2700 Hz default)
python3 -m udbctl selftest --scope quick          # partial expander/GPIO self-test
python3 -m udbctl target off

# Back to factory defaults (SOURCE=OFF, loads 120/100 mA, ext 5000 mV, ...).
python3 -m udbctl sim reset
```

`--sim-source {off,int,ext}` applies the simulated switch before a single
command (and persists it): e.g. `python3 -m udbctl --sim-source int target on`.
`--sim-fresh` ignores saved simulator state for that invocation. For a fully
ephemeral run, set `UDBCTL_SIM_STATE=` (empty) in the environment. `demo` always
uses a private temporary state.

## Firmware interoperability

The committed firmware milestone builds two things relevant here:

- `firmware/src/udb_core.c` — the canonical UDB-CTL core; and
- `firmware/build-host/udb_host` — a host JSONL harness linking the **same**
  core to a deterministic mock HAL (virtual clock, simulated loads). It also
  accepts test-only `@source`, `@load`, `@extmv`, `@pdmv`, `@pin`, `@vtref`,
  `@fail` and `@advance` control lines.

Build and test the firmware side from the repository root:

```bash
make -C firmware host     # builds firmware/build-host/udb_host
make -C firmware test     # builds the harness and runs the firmware unittest suite
```

`udbctl` can talk to that harness through the same client, operations, renderers
and CSV code as serial hardware, using the external-process backend:

```bash
cd software/udbctl
python3 -m udbctl --device process --process-cmd ../../firmware/build-host/udb_host info
python3 -m udbctl --device process --process-cmd ../../firmware/build-host/udb_host gpio read
python3 -m udbctl --device process --process-cmd ../../firmware/build-host/udb_host measure --channel pd --duration 10ms --interval-ms 10
```

The harness's virtual clock only advances on `@advance`, control lines, or
blocking commands (`measure.read`, cycles); the process backend sends none of
its own, so a plain CLI `target on` against a fresh harness reports `E_STATE`
(SOURCE defaults OFF) and a plain CLI `telemetry` window captures no samples.
For SOURCE/load setup and deterministic events use the firmware tests or the
client-level interop tests (which send `@` controls through
`UdbClient.send_raw_line`). `--device process` is therefore mainly a
testing/bring-up backend; the CLI does not inject vendor-specific control lines
in normal operation.

**Integration tests** live in
[`tests/test_firmware_interop.py`](tests/test_firmware_interop.py). They drive
the harness through `UdbClient` + `SubprocessTransport` and through the CLI's
process backend, covering `info`, target set/on/off/cycle, `measure.read`
sampling/shape, PD, ext auto-range, telemetry events, GPIO shapes, unknown-arg
ignoring, raw mode and a full `boot_current.yaml` recipe. If the harness is not
built, each test skips with:

```text
firmware host harness not built at ...; run `make -C firmware host` (or `make -C firmware test`) and retry
```

Override the harness path with `UDB_HOST_BIN=/path/to/udb_host`.

**Canonical differences from the earlier host-only simulator** now reconciled:

| Item | Now (firmware-canonical) |
|---|---|
| `measure.read` count | `ceil(duration_ms / interval_ms)` samples (`40/10 → 4`, `100/50 → 2`); default interval 100 ms |
| `measure.read` result | nested `avg`/`min`/`max`/`last` `{mv,ma,mw}`, `start_ms`/`end_ms`; ext adds `range`, `range_mode`, `range_switches` |
| `power.*.cycle` defaults | target `off_ms=100`, `settle_ms=0`; ext `off_ms=100` |
| Malformed/unidentifiable requests | error response with **`id: 0`** |
| Unknown request args | **ignored** (top-level unknown fields too); `args: null` is an error |
| Telemetry | wire channels `target`/`ext`/`pd`; `telemetry.sample.data` keys `{target,ext,pd}` with `null` for unsubscribed/failed channels; no `input` key; schedule skips missed slots |
| `telemetry.stop` | `{active:false}`; inactive `info.telemetry` is `{active:false,interval_ms:0,channels:[]}` |
| `gpio.read` without port | `{ports:{ctrl:[...],exp:[...]}}` |
| GPIO direction change | in→out drives latch low; out→in clears latch |
| Auto range | adapts only while ext is ON; after a sample; high→low when sample **< 20 mA**, low→high when **> 30 mA**; no dwell timer; LOW/HIGH readings clamp at 50/5000 mA; starts HIGH |
| Protocol tag / versions | `protocol: "UDB-CTL/1"`; firmware `fw: "0.1.0"`, `hw: "UDB-1"`; simulator advertises `fw: "0.1.0-sim"`, `hw: "UDB-1-sim"`, `simulated: true` |
| Channel naming | wire canonical is `pd`; host CLI also accepts `input` and maps it to `pd` before sending (the simulator accepts both; firmware only knows `pd`) |

Host-only extras are preserved where additive: external VTREF injection,
`info.input` (input-source model), `info.vtref_mv`, `simulated`, and `sim.set`.
`fault`/`fault.clear` are shared firmware behavior, though the simulator knows
its simulated loads and can enforce stricter `fault.clear` preconditions. A
serial client must not require host-only fields/commands; firmware has no
`sim.*` commands.

## Simulated vs real

**Real host software**

- JSONL framing/validation (firmware rules: id 0 for uncorrelatable requests,
  ignored unknown args, 1024-byte line limit, blank lines ignored), response/id
  matching, event buffering at any point in the stream, sequential requests.
- CLI, CSV writers, measure flattening, YAML recipe loader/runner.
- Simulator state machine aligned with `udb_core.c` for the shared subset:
  SOURCE gating, limits, cycles/timings, range mode/hysteresis/clamps, sampling
  and aggregation, telemetry schedule/shape, GPIO direction/readback, VTREF
  guard, BOOT0/BOOT1 shadow state, nRESET pulse timing, non-blocking buzzer
  deadlines and partial selftest shapes. Fault latches/events share the
  firmware wire shape, but the simulator trips from its load model; persistence
  and `sim.set` remain simulator-only.
- Serial transport using pyserial (`--device serial`) — implemented, **not
  tested against hardware**. `--device process` exercises the same
  client/operations/render path against the firmware harness.

**What the simulator fakes**

- Voltages/currents/power are computed from constant simulated loads and the
  output state; no analog model, noise, inrush, thermal behavior, or
  time-varying load. Host defaults mirror the firmware mock HAL: target load
  120 mA; ext 100 mA at 5000 mV; PD 15000 mV / 500 mA. Readings are exact,
  with ext LOW/HIGH clamping at 50/5000 mA.
- SOURCE, external VTREF, input-source/level model, GPIO input levels and HAL
  failures are simulator configuration (`sim.set`, CLI options for `serve`).
  Real firmware reads SOURCE/VTREF from pins and has no software SOURCE change.
- Auto-range and telemetry use real sleeps in the CLI/server; unit tests inject
  a fake clock. Like the firmware mock, the host simulator reports scheduled
  `measure` spans (`end_ms = start_ms + duration_ms`) and the requested cycle
  `off_ms`/`settle_ms`; real firmware hardware may report slightly larger
  actuals because of tick/sleep granularity.
- `sim.set`, state files, and the simulator's load-model-driven trip/clear
  behavior do not exist in firmware; firmware detects overcurrent from INA
  samples and clears faults once outputs are off.

**Not yet verified**

- No real hardware/firmware device run; serial framing against real USB CDC
  (DTR, enumeration, timeouts) is unverified.
- The firmware host harness is deterministic but its virtual clock does not
  advance during host-side telemetry polling, so CLI-level telemetry capture
  against the harness yields no samples unless controls are injected.
- Real firmware `measure()`/GPIO `ctrl` are placeholders returning `E_HW` in
  this milestone; the host CLI surfaces such errors normally.

## JSONL protocol

One UTF-8 JSON object per line, LF terminated (trailing CR tolerated). Requests
and responses match by `id` (integer `1..4294967295`); events are asynchronous
and carry no `id`. One request is outstanding at a time, executed in order.
Events may appear before, between, or after responses (firmware blocking
commands emit telemetry/SOURCE events before their response); clients must match
by `id` and tolerate events at any point. `UdbClient` buffers events while
waiting for a response.

```text
→ {"id":1,"cmd":"measure.read","args":{"channel":"ext","duration_ms":40,"interval_ms":10}}
← {"id":1,"ok":true,"result":{"channel":"ext","samples":4,"start_ms":0,"end_ms":40,"duration_ms":40,"interval_ms":10,"avg":{"mv":5000,"ma":10,"mw":50},"min":{"mv":5000,"ma":10,"mw":50},"max":{"mv":5000,"ma":10,"mw":50},"last":{"mv":5000,"ma":10,"mw":50},"range":"low","range_mode":"auto","range_switches":1}}
← {"event":"power.state","ts_ms":0,"data":{"source":"ext","target_on":false,"target_mv":3300,"target_ilim_ma":2000,"ext_on":true,"ext_range_mode":"auto","ext_range":"low"}}
```

- Success responses have `result` and no `error`; failures have
  `error:{code,message}` and no `result`. Error codes: `E_ARG`, `E_RANGE`,
  `E_STATE`, `E_BUSY`, `E_HW`, `E_TIMEOUT`, `E_SAFETY`, `E_UNKNOWN`
  (`E_BUSY`/`E_TIMEOUT` reserved; host-side `E_IO`/`E_HOST` are CLI/client
  codes). Error messages are free-form; rely on codes.
- **Malformed requests:** invalid JSON, non-object root, missing/invalid `id`
  → `{"id":0,"ok":false,"error":{"code":"E_ARG",...}}`. Once a valid id is
  known, missing/invalid `cmd` or non-object `args` echo that id. The server
  stays alive. Blank/whitespace-only lines are ignored.
- **Unknown fields/args:** unknown top-level request fields and unknown
  argument keys are ignored (forward compatibility, matching firmware).
  `args: null` / non-object args are `E_ARG`; absent `args` means `{}`.
  `cmd` must be a non-empty string (`"   "` dispatches and yields `E_UNKNOWN`).
- **Line limit:** requests longer than **1024 bytes** (excluding trailing
  CR/LF) are rejected with `id:0`, `E_ARG` "line too long", before parsing.
  The host server enforces this. The firmware JSON parser has additional fixed
  resource limits (48 value nodes, 384 decoded string bytes, depth 8, int64,
  no `\u0000`); the host parser is more permissive, so keep requests modest.
  The host rejects NaN/Infinity as invalid JSON.
- Unknown commands → `E_UNKNOWN` with the echoed id.

### Commands (shared subset)

Units: mV, mA, mW, ms. Integers only. Limits from firmware/v0.9.

| Command | Args | Behaviour / result |
|---|---|---|
| `info` | — (unknown args ignored) | `fw`, `protocol`, `hw`, `serial`, `source`, `target{mv,ilim_ma,on}`, `boot{boot0,boot1}`, `buzzer{active,hz,remaining_ms}`, `ext{on,range_mode,range}`, `telemetry{active,interval_ms,channels}`, `capabilities[]`. Simulator adds `simulated`, `input`, `vtref_mv` and latches `target.fault`/`ext.fault` only when set. |
| `power.target.set` | `{mv:1800|3300|5000, ilim_ma?:500..3000}` | Only while target is OFF (`E_STATE` otherwise). `ilim_ma` default **2000** when omitted. Returns `{mv,ilim_ma,on:false}`. Emits `power.state` if the setting changed. |
| `power.target.on` | — | Requires `SOURCE=INT` (`E_STATE`), no external VTREF (`E_SAFETY`), and (simulator) no latched fault/overcurrent. Idempotent if already on. Returns `{mv,ilim_ma,on:true}`. |
| `power.target.off` | — | Always allowed, idempotent. Returns `{mv,ilim_ma,on:false}`. |
| `power.target.cycle` | `{off_ms?:50..5000, settle_ms?:0..2000}` | Defaults **100** / **0**. Requires `SOURCE=INT`, no VTREF (checked before switching off and again before turning on); simulator also checks faults/overcurrent. Off → wait → on at current setpoint → settle. Returns `{mv,ilim_ma,on:true,off_ms,settle_ms}` (firmware hardware reports measured actuals; the host simulator, like the firmware mock, reports the requested values). Emits off/on only for actual transitions. |
| `power.ext.on` / `off` | — | `on` requires `SOURCE=EXT` and (simulator) no fault/overcurrent; idempotent; auto mode always starts HIGH. `off` always allowed. Result `{on,range,range_mode}`. |
| `power.ext.cycle` | `{off_ms?:50..5000}` | Default **100**; requires `SOURCE=EXT`; off → wait → on (auto resets HIGH). Returns `{on:true,range,range_mode,off_ms}` (firmware hardware: measured actual; host simulator: requested value). |
| `power.ext.range.set` | `{mode:"auto"|"high"}` | Both modes start/remain HIGH; LOW never forceable. Emits `power.state` if mode/range changed. Returns `{mode,range:"high"}`. |
| `measure.read` | `{channel:"target"|"ext"|"pd", duration_ms:10..60000, interval_ms?:10..1000}` | Blocking sampling; default interval **100**. See sampling rule/shape below. |
| `gpio.config` | `{port:"ctrl"|"exp", channel:0..3, dir:"in"|"out"}` | Default input. in→out drives latch low before enabling; out→in clears latch. Returns `{port,channel,dir}`. |
| `gpio.write` | `{port, channel:0..3, value:0|1}` | Requires configured output (`E_STATE`). Returns `{port,channel,value}`. |
| `gpio.read` | `{port?}` | With port: `{port,values:[4]}`; without: `{ports:{ctrl:[4],exp:[4]}}`. Outputs read back latch; inputs read pin. |
| `telemetry.start` | `{channels:["target"|"ext"|"pd",...], interval_ms:50..1000}` | Non-empty array, max 3, duplicates rejected (`E_ARG`); interval required. Restart replaces config/schedule; invalid restart leaves old subscription intact. Returns `{active:true,channels:[...],interval_ms}` echoing requested order. |
| `telemetry.stop` | — | Idempotent; clears subscription. Returns `{active:false}`. |
| `boot.set` | `{boot0:0|1, boot1:0|1}` | Both fields required. Stores and returns `{boot0,boot1}`; both start at 0. No SOURCE/VTREF_CTRL gate (firmware TARGET_CTRL has no VTREF_CTRL sense); outputs are power-off isolated. |
| `reset.pulse` | `{ms:1..5000}` | Blocking open-drain nRESET pulse: assert for `ms`, then release; telemetry pumps during the window. Returns `{ms}`. No VTREF_CTRL gate; the firmware pulse is shared by J12 and SWD nRESET. |
| `buzzer.beep` | `{ms:1..5000, hz?:2000..4000}` | Non-blocking local UI beep; default tone **2700 Hz**. Returns `{ms,hz}` and expires after `ms`; a new beep restarts the timer/tone. |
| `selftest` | `{scope?:"quick"\|"full"}` | Default **quick**. Returns `{scope,ok,source,vtref,items[]}`. Quick items: `mcp23017`, `gpio_exp`, `keys` (`pressed_mask`, `in_c_mask`). Full adds `ina_pd`, `ina_target`, `ina_ext_high`, `ina_ext_low` (with `mv/ma/mw`) and `buzzer` (20 ms chirp). Simulator always reports all items ok and zeros for the key masks; full advances the fake/real clock by 20 ms. |
| `sim.set` | simulator-only | See below. Firmware returns `E_UNKNOWN`. |
| `fault.clear` | `{}` | Clears latched target/ext faults (outputs must be off) and stops the buzzer; returns `{cleared,faults:[]}`. Simulator additionally refuses while its simulated load is still over the limit. |

Not implemented in firmware/host core: `spi.*`, `i2c.*`, `trigger.*`,
`macro.*` (firmware returns
`E_UNKNOWN`). Host CLI does not expose them.

### SOURCE, VTREF, and faults

SOURCE models the mechanical OFF/INT/EXT switch, default **OFF**:

- `off`: both outputs forced off; target/ext on/cycle → `E_STATE`.
- `int`: only target on/cycle allowed. `ext`: only ext on/cycle allowed.
- `power.*.off` always accepted. Firmware reads SOURCE from pins; software
  cannot move it. In the simulator, `sim.set {"source": ...}`/`--sim-source`/
  `sim set --source` moves the simulated switch and forces unselected outputs
  off with a `power.state` event.

External VTREF: firmware reads the VTREF-sense pin; simulator uses
`sim.set {"external_vtref_mv": 1..5500}`. `target.on`/`cycle` fail `E_SAFETY`
while present; `sim.set` refuses to apply nonzero VTREF while target is on.
`info.vtref_mv` is a simulator-only field.

Faults share the wire shape `info.target.fault`/`info.ext.fault` (only while
latched), a `fault` event followed by `power.state`, and `fault.clear`, but the
trigger model differs:

- **Simulator:** target load > `ilim_ma` at enable → `E_SAFETY` + latched
  `E_OVERCURRENT`; ext load > 5000 mA → same. Raising a load above the limit
  while an output is on trips immediately. `fault.clear` is refused (`E_STATE`)
  while the corresponding load is still over the limit.
- **Firmware:** every 100 ms while target/ext is on, and on each
  `measure.read`/telemetry sample, the active INA channel is checked (target
  > `ilim_ma`, ext ≥ 5000 mA). A trip switches the output off, latches the
  fault and queues `fault` then `power.state`. `fault.clear` clears once the
  outputs are off and does not probe the load; an overload can trip again after
  re-enable. There is no physical eFuse/PD/DFP fault reporting yet.

### Auto-range (firmware canonical)

- `high` mode forces HIGH (0–5 A). `auto` mode selects HIGH on ext enable/cycle
  and after `range.set auto`; adapts **only while ext is ON**.
- After each ext sample (measure or telemetry): HIGH → LOW if sample current
  **< 20 mA**; LOW → HIGH if sample current **> 30 mA**. 20–30 mA is hysteresis.
  There is **no dwell timer**. The sample itself reports the range it was taken
  on (old range); a range switch queues `power.state` after the sample, and the
  next sample uses the new range. `measure.read` reports final `range`,
  `range_mode`, and `range_switches` (count during that read); telemetry
  samples carry `ext.range`.
- Simulated ext current is clamped by the selected shunt: LOW at 50 mA, HIGH at
  5000 mA (matching the firmware mock). Example: a 10 mA load on HIGH switches
  to LOW after the first sample; a 100 mA load read on LOW clamps to 50 mA for
  that sample, then switches HIGH so later samples read 100 mA.
- Unpowered ext (off) never adapts and reads zeros on the current range.

### `measure.read` sampling and result

Samples are taken at `start + k*interval` for `k = 0..ceil(duration/interval)-1`;
the call then waits out the remainder. No sample is taken at
`start + duration`. Examples: 40/10 → 4 samples (0/10/20/30), end 40; 25/10 → 3
samples (0/10/20), end 25; 100/50 → 2 samples (0/50), end 100; 10/1000 → 1
sample, end 10. The sample count is fixed by this rule; the host simulator (like
the firmware mock) reports `start_ms`/`end_ms` as scheduled timestamps with
`end_ms - start_ms == duration_ms`. Real firmware hardware may report a slightly
later `end_ms` because of tick/sleep granularity; unit tests inject a fake clock
and get exact spans as well.

Firmware-canonical result (all integers; averages rounded to nearest):

```json
{
  "channel": "ext",
  "samples": 4,
  "start_ms": 0,
  "end_ms": 40,
  "duration_ms": 40,
  "interval_ms": 10,
  "avg": {"mv": 5000, "ma": 10, "mw": 50},
  "min": {"mv": 5000, "ma": 10, "mw": 50},
  "max": {"mv": 5000, "ma": 10, "mw": 50},
  "last": {"mv": 5000, "ma": 10, "mw": 50},
  "range": "low",
  "range_mode": "auto",
  "range_switches": 1
}
```

Only ext results include `range`/`range_mode`/`range_switches`. Target readings
are zero while the target is off; PD readings are zero when the simulated input
source is `none`. PD is channel `"pd"` on the wire; the host
CLI accepts `--channel input` as an alias and sends `pd` (the simulator also
accepts `input` and canonicalizes the result to `pd`). The host flattening
helper (`reporting.flatten_measure_result`) converts firmware nested results to
flat host keys and still tolerates the old host-only flat fields.

### Telemetry

`telemetry.start` emits `telemetry.sample` at `interval_ms`: first sample due at
`start + interval`; after each sample, the next due time is `now + interval`.
Missed slots are skipped, never burst-replayed. Blocking commands pump ticks in
≤10 ms slices so telemetry (and SOURCE events) can be emitted before their
response.

Sample shape (data always has exactly these three keys; `null` when not
subscribed or when the channel's measurement failed):

```json
{"event":"telemetry.sample","ts_ms":100,"data":{
  "target":{"mv":3300,"ma":120,"mw":396},
  "ext":{"mv":5000,"ma":100,"mw":500,"range":"high"},
  "pd":{"mv":15000,"ma":500,"mw":7500}}}
```

Wire channels are `target`, `ext`, `pd`; there is **no `input` key**. The host
CLI accepts `--channels ...input...` and maps it to `pd` before sending; the
simulator accepts the alias too and echoes canonical `pd`. Missing channels are
`null`. A range switch during telemetry is ordered: sample (old range), then
`power.state` (new range), then the next sample on the new range. Telemetry is
not persisted in simulator state and does not survive a restart.

### Host-vs-firmware `info` differences

Canonical firmware info has exactly the fields listed above; the simulator's
`info` is a superset: it appends `simulated: true`, `input` (host input-source
model), `vtref_mv`, and the capability entry `sim.set`; `target.fault`/
`ext.fault` and `fault.clear` are shared shapes. The CLI renders both shapes (it
omits the input line for firmware info). Recipe assertions against firmware
should avoid the simulator-only `assert.input_active`; `source`, `target_on`,
`target_mv`, `target_ilim_ma`, `ext_on`, `ext_range`, `ext_range_mode`,
`telemetry_active`, and `current_between_ma` work with both.

### Simulator-only `sim.set`

Configures the simulated environment; not part of UDB-CTL (firmware returns
`E_UNKNOWN`). Allowed args (all optional; unknown keys rejected; validation is
atomic):

| Arg | Range / values | Effect |
|---|---|---|
| `source` | `off|int|ext` | Move SOURCE; forces unselected outputs off. |
| `target_load_ma` | 0–5000 | Simulated target load; > `ilim_ma` while on trips. |
| `ext_load_ma` | 0–8000 | Simulated ext load (else clamped by range); > 5000 while on trips (sim extension). |
| `ext_supply_mv` | 0–30000 | Simulated external supply voltage. |
| `external_vtref_mv` | 0–5500 | Simulated external VTREF. |
| `input` | `{active?: data_hv|pd_power|data_5v|none, mv?:0..30000, ma?:0..5000}` | Simulated input-source model. Changing active loads defaults: data_hv 15000/500, pd_power 15000/500, data_5v 5000/900, none 0/0; none forces 0/0. |
| `gpio_input` | `{ctrl?: [0|1 x4], exp?: [0|1 x4]}` | External pin levels for inputs. |

Result: `{source,target_load_ma,ext_load_ma,ext_supply_mv,external_vtref_mv,
input:{active,mv,ma},faults:{target,ext},gpio_input:{ctrl,exp}}`. `sim.set {}`
returns the current configuration. Unit tests/defaults align with firmware mock:
target load 120 mA, ext 100 mA / 5000 mV, input data_hv 15000 mV / 500 mA.

### Events

| Event | When | Data |
|---|---|---|
| `telemetry.sample` | Per schedule while active | `{target,ext,pd}` objects or `null` |
| `power.state` | Source/switch/setpoint/limit/range mode/range changes, including source-change forced shutdown and auto-range switches | `{source,target_on,target_mv,target_ilim_ma,ext_on,ext_range_mode,ext_range}` |
| `input.state` | Simulator-only: `sim.set` changes active input source | `{active,valid,ts_ms}` |
| `fault` | Target/ext software overcurrent latch (firmware checks INA samples; simulator uses its load model) | `{code:"E_OVERCURRENT",channel:"target"|"ext",latched:true}` |

Firmware does not implement `trigger.captured` or `macro.state` yet.
Hosts must ignore unknown events/fields; the CLI's JSONL mode prints events it
receives, and telemetry ignores non-sample events for CSV rows (human mode
prints them).

## Simulator state persistence

To make separate CLI invocations behave like one device, the built-in simulator
persists state in JSON and passes `--state-file` to its child server:

- Resolution: `--sim-state PATH` → `$UDBCTL_SIM_STATE` (empty = ephemeral) →
  default `$TMPDIR/udbctl-sim-<uid>.json`. `serve` uses `--state-file PATH`.
- Persisted: serial, SOURCE, target setpoint/on/fault, ext on/range/range_mode/
  fault, GPIO directions/output latches/input levels, simulated loads, input
  state, external VTREF. Not persisted: telemetry session, queued events, clock.
- Saved after every handled valid request. Outputs inconsistent with SOURCE are
  forced off on load. `--sim-fresh` ignores an existing state file (and writes a
  fresh one after the first request); `sim reset` deletes it and starts fresh.
  Corrupt/unsupported state is an error (exit 2), recoverable with `--sim-fresh`
  or `sim reset`. Not locked: avoid concurrent mutating CLI commands on one
  state file.
- `serve --state-file PATH [--fresh]`: if the file exists, saved fields win;
  seed flags only initialize a new state. CLI `--sim-source` is applied as a
  `sim.set` after connect, so it overrides saved state.

`--sim-state`/`--sim-fresh`/`--sim-source` and `sim ...` commands do not apply
to serial/process backends.

## CLI reference

`udbctl --help` / `udbctl <command> --help`. Common options can be placed before
the command or after the leaf command.

| Option | Meaning |
|---|---|
| `--device {sim,serial,process}` | Backend; default `sim`. |
| `--serial-port PORT`, `--baud N` | Serial backend (default 115200); USB CDC mostly ignores line coding. |
| `--process-cmd CMD` | External JSONL process backend (`shell`-style split); e.g. `firmware/build-host/udb_host`. |
| `--json` | Emit received protocol JSONL frames on stdout. |
| `--timeout SEC` | Per-request timeout override (defaults: measure duration + 10 s, cycle timings + 10 s, else 10 s). |
| `--sim-source {off,int,ext}` | Simulator: apply SOURCE before the command (persisted). |
| `--sim-state PATH`, `--sim-fresh` | Simulator state file / ignore saved state. |

Exit codes: `0` success; `1` device error / recipe step failure / raw request
returned an error; `2` CLI usage, recipe validation, host transport/CSV errors;
`130` interrupted.

### Command → protocol mapping

| CLI | Protocol / behaviour |
|---|---|
| `info` | `info` (human renderer handles both firmware and simulator info) |
| `selftest [--scope {quick,full}]` | `selftest` (partial: expander/GPIO; full adds INA channels and a 20 ms buzzer chirp) |
| `target set --mv {1800,3300,5000} [--ilim-ma N]` | `power.target.set` |
| `target on` / `off` / `cycle [--off-ms N] [--settle-ms N]` | `power.target.on/off/cycle` |
| `ext on` / `off` / `cycle [--off-ms N]` / `range {auto,high}` | `power.ext.*` |
| `measure --channel {target,ext,pd,input} [--duration 2s] [--interval-ms 50] [--range auto|high] [--csv FILE]` | Optional `power.ext.range.set` (ext only) then `measure.read`; `input` maps to `pd` |
| `telemetry [--channels target,ext,pd] [--interval-ms 100] [--duration 10s] [--csv FILE]` | `telemetry.start`, collect events, `telemetry.stop` |
| `gpio config|write|read ...` | `gpio.config/write/read` |
| `boot set --boot0 {0,1} --boot1 {0,1}` | `boot.set` |
| `reset pulse --ms N` | `reset.pulse` (blocking; timeout scales with `ms`) |
| `buzzer beep --ms N [--hz HZ]` | `buzzer.beep` (non-blocking; hz 2000..4000, default 2700) |
| `fault clear` | `fault.clear` (firmware: clears latches once outputs are off; simulator also checks its simulated load) |
| `sim set ...`, `sim show`, `sim reset` | Simulator configuration / reset (sim only) |
| `sequence validate RECIPE.yaml`, `sequence run RECIPE.yaml [--keep-power-on-error]` | Host YAML recipes |
| `raw [JSON ...]`, `--follow-ms MS` | Raw JSONL requests; prints every received frame |
| `demo` | Built-in demo on a fresh private simulator |
| `serve` | Simulator as a JSONL device on stdin/stdout |

Durations accept `ms`/`s` suffixes (`2s`, `250ms`, `1.5s`) or bare milliseconds.
Channel alias: `input` → `pd` (CLI maps before sending; help text lists both).
The CLI removes duplicates from its comma-separated `--channels` list before
sending; the device protocol itself rejects duplicate channels (`E_ARG`), which
raw JSONL clients will see.

**`--json` mode.** Each received frame is printed as one compact JSON object,
in arrival order. Composite commands may print multiple frames: `measure
--channel ext --range auto` prints the `power.ext.range.set` response then the
`measure.read` response; `telemetry` prints the start response, every event,
then the stop response. Firmware events emitted during a blocking command are
printed at their arrival point relative to frames (possibly before the
response), exactly as received. A device error prints its error envelope and
exits 1; host-side usage errors go to stderr with no stdout frames. `raw` always
emits JSONL.

**`measure --csv`.** `measure.read` returns aggregate statistics only, so the
file has one data row (flattened by the host). For a time series use
`telemetry --csv`. Paths are relative to the current working directory.

**`telemetry`.** `--duration` is a host-side collection window (default 1 s, max
1 h; not a protocol field). A small grace period (≤ half an interval, capped at
50 ms) is added so the last due sample is not lost; sample count can differ by
about one from `duration/interval`, and sampling is best-effort. With `--csv`,
rows are written after stopping and human mode prints a summary plus non-sample
events; without `--csv`, human mode prints samples live. `--json` prints all
frames. Against the firmware harness's virtual clock with no controls, no
telemetry events become due during the window; the command still completes with
0 samples.

**`raw`.** Inputs are JSON objects with `cmd`, optional `args`, optional `id`.
If `id` is omitted the host auto-assigns one; explicit ids are sent as given and
advance the auto-id counter. Device errors are printed and later requests
continue (exit 1 at the end); host/transport errors abort (exit 2). Requests come
from positional arguments (each may contain newlines) or stdin. `--follow-ms N`
keeps printing events for N ms after the last request (useful with
`telemetry.start` without a stop). Events received around blocking firmware
responses are printed in arrival order (firmware may emit them before the
response).

**`serve`.** Device-side simulator JSONL endpoint:

```bash
printf '%s\n' '{"id":1,"cmd":"info"}' '{"id":2,"cmd":"power.target.on"}' |
  python3 -m udbctl serve --source int --state-file /tmp/udbctl-sim.json
```

`serve` prints only JSONL to stdout; startup/state errors go to stderr (exit 2).
It runs until stdin EOF, emitting due telemetry events while waiting, then
flushes queued events and exits 0. Options: `--source` (default `off`),
`--serial` (default `UDB1-SIM-0001`), `--target-load-ma` (120), `--ext-load-ma`
(100), `--ext-supply-mv` (5000), `--input-active` (data_hv), `--input-mv`,
`--input-ma`, `--external-vtref-mv` (0), `--state-file PATH`, `--fresh`. Seed
flags apply only to a new state or with `--fresh`.

**Serial backend.** `udbctl --device serial --serial-port /dev/cu.usbmodemXXXX
info` speaks the same JSONL protocol over pyserial (no flow control, 115200
default). pyserial is only imported for this backend. It is implemented but
**untested on hardware**; `--device process` covers the same host code path
against the firmware harness. `--sim-*` options are rejected for serial/process;
`sim ...` and `demo` require the simulator.

**`demo`.** Runs `udbctl/recipes/demo.yaml` (15 steps) on a fresh private
simulator: sim config, target 3.3 V on, GPIO config/write/read, target measure,
telemetry capture, safe target off, SOURCE→EXT with 15 mA load, auto-range
measure (HIGH→LOW), state assertions, outputs off. Ignores saved simulator
state and `--sim-state`/`--sim-fresh`; rejects non-simulator backends. `--json`
emits step records + final summary.

## YAML recipes (host sequences)

Recipes follow v0.5 format: `name`, optional `description`, `steps:`, optional
`on_error`. Steps are single-key mappings. Recipes are **host** sequences;
on-device Flash macros (`macro.*`) are not implemented.

```yaml
name: boot_current
description: Power a 3.3 V target, capture current/telemetry and drive one GPIO
on_error: safe_off
steps:
  - power_target: {state: off}                 # YAML 1.1 off/on booleans accepted
  - power_target: {state: on, mv: 3300, ilim_ma: 2000}
  - wait: {ms: 100}
  - measure: {channel: target, duration_ms: 600, interval_ms: 50, file: boot_current.csv}
  - telemetry: {channels: [target, pd], interval_ms: 100, duration_ms: 500, file: telemetry.csv}
  - gpio: {op: config, port: exp, channel: 0, dir: out}
  - gpio: {op: write, port: exp, channel: 0, value: 1}
  - gpio: {op: read, port: exp}
  - assert: {source: int, target_on: true, target_mv: 3300, current_between_ma: [1, 500]}
  - power_target: {state: off}
```

Run shipped examples:

```bash
# Simulator (SOURCE=INT). Outputs are written to the current directory.
python3 -m udbctl --sim-fresh --sim-source int sequence run examples/boot_current.yaml
python3 -m udbctl --sim-fresh --sim-source ext sequence run examples/ext_auto_range.yaml

# Build the firmware harness (from repo root: make -C firmware host), then run
# the same recipe against the real firmware core through a process wrapper that
# selects SOURCE=INT; see tests/test_firmware_interop.py for the wrapper and
# automated coverage. Plain recipes work unchanged because the runner only uses
# shared commands.
python3 -m udbctl sequence validate examples/boot_current.yaml
python3 -m udbctl sequence validate examples/boot_current.yaml --json
```

Output files in `file:` fields are relative to the current working directory.
Recipes can drive outputs and write files; review untrusted recipes. There is no
shell `run` step.

### Supported steps

| Step | Fields | Execution / protocol |
|---|---|---|
| `power_target` | `{state: on|off|cycle, mv?:1800|3300|5000, ilim_ma?:500..3000, off_ms?:50..5000, settle_ms?:0..2000}` | If `mv`/`ilim_ma` present, first `power.target.set` (output must already be OFF; ilim-only uses current `info.target.mv`). Then on/off/cycle. `off_ms`/`settle_ms` only with cycle; `mv`/`ilim_ma` invalid with off. |
| `power_ext` | `{state: on|off|cycle, range?:auto|high, off_ms?:50..5000}` | Optional `power.ext.range.set` first, then ext on/off/cycle. `off_ms` only with cycle. |
| `boot` | `{boot0:0|1, boot1:0|1}` | `boot.set`; both fields required. Defaults are 0/0. |
| `reset` | `{ms:1..5000}` | `reset.pulse`; blocking pulse with telemetry pumping. |
| `buzzer` | `{ms:1..5000, hz?:2000..4000}` | `buzzer.beep`; non-blocking, default 2700 Hz. |
| `wait` | `{ms:0..600000}` | Host sleep. |
| `measure` | `{channel, duration_ms:10..60000, interval_ms?:10..1000, range?:auto|high, file?:path}` | `measure.read` (ext range first). With `file` writes aggregate CSV (host-flattened). Result is the firmware shape. |
| `telemetry` | `{channels:[...], interval_ms:50..1000, duration_ms:10..3600000, file?:path}` | Host capture. With file writes CSV, result `{count}`; without file result `{count, samples:[event envelopes]}`. |
| `gpio` | `{op: config|write|read, port, channel?, dir?, value?}` | Maps to `gpio.config/write/read`; read port optional. |
| `assert` | `{source?, target_on?, target_mv?, target_ilim_ma?, ext_on?, ext_range?, ext_range_mode?, input_active?, telemetry_active?, channel?, current_between_ma?: [min,max]}` | Host-side checks; state fields via `info`, current range via a 10 ms `measure.read` on `channel` (default target) checking `avg.ma` (firmware nested or legacy flattened). `input_active` is simulator-only. Failure `E_ASSERT` with expected/observed. |
| `sim_set` | same args as `sim.set` | Simulator-only; firmware returns `E_UNKNOWN` (step fails and safe-off applies). |

Validation covers the whole recipe **before any command is sent**. Recipe
schema validation is stricter than the wire protocol (it rejects unknown step
fields to catch typos); the firmware ignores unknown request args. `sequence
validate` validates shape only; state-dependent failures appear at run time.

Unsupported/documented steps: `uart`, `swo`, `spi`, `i2c`, `trigger_out`,
`trigger_wait`, `run` — rejected at validation.
`run` (host shell) is intentionally not implemented. Unsupported `assert`
fields (`uart_contains`, `pwr_good`, `trigger`) are rejected.

YAML 1.1 note: unquoted `on`/`off`/`yes`/`no` arrive as booleans; the loader
maps booleans to `"on"`/`"off"` for `state` and `source`. Quoting also works.
Boolean assert fields require real booleans.

### Failure policy

Default `on_error: safe_off`: on a runtime failure (device error, assertion,
CSV write error) the runner stops at that step and attempts `power.target.off`
then `power.ext.off` **before** reporting the failure (a broken stdout cannot
prevent safe-off). Set `on_error: keep` or pass `--keep-power-on-error` to leave
outputs as they are. Pre-run validation errors abort before anything is powered.

`sequence run --json` prints one JSON object per step (`step, action, args, ok,
result|error, file?`) and a final `{sequence, ok, steps, completed, ...}`
summary (failure includes `failed_step`, `failed_action`, `error`,
`safe_off_attempted`, `safe_off_errors`). Exit 1 on step failure.

## CSV formats

`measure --csv` and YAML `measure` `file:` write header + one aggregate row
(firmware result flattened):

```text
channel,samples,start_ms,end_ms,duration_ms,interval_ms,
avg_mv,min_mv,max_mv,last_mv,avg_ma,min_ma,max_ma,last_ma,
avg_mw,min_mw,max_mw,last_mw,range,range_mode,range_switches
```

Non-ext rows leave range fields blank. Legacy flat measure results are also
accepted by the flattener. Historical host files used `start_ts_ms`/`end_ts_ms`,
`range_switched` and input metadata columns; those names are gone (aligned with
the firmware result).

`telemetry --csv` and YAML `telemetry` `file:` write one row per
`telemetry.sample`:

```text
ts_ms,target_mv,target_ma,target_mw,ext_mv,ext_ma,ext_mw,ext_range,
pd_mv,pd_ma,pd_mw
```

Unrequested/`null` channels leave cells empty. The legacy `input` key is
accepted as a fallback for old captures and written into the `pd_*` columns.
Files are LF-terminated UTF-8. `measure` CSV is aggregate-only by protocol
design; for a time series run `telemetry`.

## Tests and self-check

```bash
cd software/udbctl
python3 -m unittest discover -s tests -v
```

The suite contains **235 tests**: 218 host-only tests plus 17 firmware-harness
interop tests. The interop tests run when `firmware/build-host/udb_host` is
present and skip with a clear build hint otherwise; the full suite takes about
25 s with the harness (about 1.5 s of that is the interop tests).

Coverage:

- `test_protocol.py` — envelopes, id 0 framing, unknown args, args null, line
  limit 1024 bytes, NaN/Infinity, pd/input alias, strict telemetry channels,
  helpers.
- `test_simulator.py` — firmware-canonical defaults/info/measure count/shape,
  cycles/defaults, auto-range no-dwell/hysteresis/clamps, telemetry scheduling
  (missed-slot skip, tick timestamps, shape/order), GPIO latch rules, faults/
  VTREF, `sim.set`, persistence/corrupt state, unknown args, id 0.
- `test_server.py` — JSONL framing, malformed input recovery, line limit, event
  ordering, real-time telemetry while idle.
- `test_client.py` — request/response matching, event buffering before/after
  responses, error/timeout/EOF handling, raw control lines, subprocess
  integration, canonical shapes.
- `test_macro.py` — recipe validation, YAML on/off coercion, boot/reset/buzzer
  steps, execution against the simulator, safe-off ordering (including reporter
  failure), assertions, nested measure stats, CSV capture.
- `test_cli.py` — help/info, persistence, `--sim-fresh`, GPIO, measure/CSV,
  telemetry/CSV/JSON, raw, sequence examples and failure policy, sim/ext/fault
  flows, serve stdio/state file, demo, process-backend usage.
- `test_reporting.py` — duration/channel parsing, measure flattening, CSV
  writers, pd columns.
- `test_firmware_interop.py` — real firmware harness via `UdbClient` +
  `SubprocessTransport` and CLI `--device process`; target/ext/measure/
  telemetry/GPIO/unknown-args/raw/recipe coverage plus clean `E_UNKNOWN`
  handling for simulator-only extensions and `fault.clear` through the CLI.
  Build prerequisite:
  `make -C firmware host` or `make -C firmware test`.
- `test_fault.py` — firmware-harness overcurrent flow: periodic target trip,
  `fault` event shape, latched `info.target.fault`, `fault.clear` and re-enable;
  the CLI fault-clear path is covered in `test_firmware_interop.py`.
- `test_target_ctrl.py` — boot-strap defaults/capabilities, `boot.set`
  validation and simulator persistence, `reset.pulse` validation/timing and
  telemetry pumping, CLI human/JSON output, and firmware-harness interop
  (`boot.set`, `reset.pulse`, `info.boot`, post-pulse measure clock).
- `test_buzzer.py` — `info.buzzer` defaults/capability, non-blocking beep
  timing/expiry and restart, tone boundaries, validation, CLI human/JSON
  output, and firmware-harness virtual-time expiry.
- `test_selftest.py` — quick/full simulator shapes and measurements,
  source/vtref/scope validation, CLI human/JSON output, firmware-harness full
  scope, key/IN_C masks via `@keys`/`@inc`, and post-full virtual clock.

Firmware interop specifically:

```bash
# from repo root
make -C firmware host
cd software/udbctl
python3 -m unittest tests.test_firmware_interop -v
# verify clean skip without a harness:
UDB_HOST_BIN=/nonexistent/udb_host python3 -m unittest tests.test_firmware_interop -v
```

No tests require physical hardware, network access or pytest. Some tests spawn
`python -m udbctl serve` or the firmware harness; serial tests only assert that
opening a nonexistent port fails.

Manual smoke commands with isolated simulator state:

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
  telemetry --channels target,ext,pd --interval-ms 50 --duration 200ms --csv /tmp/udbctl-telemetry.csv
echo '{"id":1,"cmd":"info"}' | python3 -m udbctl --sim-state /tmp/udbctl-demo-state.json raw

# firmware harness through the process backend
# (build first from the repository root: make -C firmware host)
python3 -m udbctl --device process --process-cmd ../../firmware/build-host/udb_host info
```

## Library use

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
    print(result["avg"]["mv"], result["avg"]["ma"])   # firmware-nested shape
    print(client.request("power.target.off"))
```

Direct simulator use (fake clock injection supported):

```python
from udbctl.simulator import Simulator

sim = Simulator(source="int")          # factory default SOURCE is OFF
print(sim.handle_request({"id": 1, "cmd": "power.target.set", "args": {"mv": 3300}}))
print(sim.handle_request({"id": 2, "cmd": "power.target.on"}))
print(sim.handle_request({"id": 3, "cmd": "measure.read", "args": {"channel": "target", "duration_ms": 20, "interval_ms": 10}}))
```

For the harness, use `SubprocessTransport([path])` with `UdbClient`;
`client.send_raw_line("@source int")` sends harness-only control lines (then
request `info` as an event barrier). `udbctl.server.JsonlServer` and `serve`
expose the simulator as a JSONL device on arbitrary streams. `UdbClient` maps
error envelopes to `UdbError(code, message, request_id, response)`.

## Interoperability notes / choices

- **Canonical wire behavior is firmware's**, including id 0, ignored unknown
  args, nested measure result, pd-only telemetry keys, gpio.read `ports` shape,
  cycle defaults 100/0, and no auto-range dwell. The simulator matches these
  for the shared subset.
- **Host channel alias:** CLI and simulator accept `input` as an alias for
  `pd` and map it before sending/echoing. Firmware rejects `input` (`E_ARG`);
  serial users of `udbctl` can still type it because the CLI maps it. Raw JSONL
  users must use `pd` with firmware.
- **Simulator-only additions:** `sim.set`, VTREF injection, input model, state
  persistence, `simulated`/extra info fields and extra capability names. They
  are additive and absent from firmware. A serial client must not require
  them; CLI `sim ...` is not portable to firmware. `fault.clear` is shared,
  though its simulator load check is stricter than firmware's off-state clear.
- **Recipe validation** is host-side and stricter than firmware's arg handling
  (unknown recipe fields are rejected). Recipe `assert.input_active` and
  `sim_set` are simulator-only; other asserts and shared steps work with
  firmware.
- **Parser limits:** host enforces the 1024-byte line limit and rejects
  NaN/Infinity, but otherwise uses Python's JSON parser, which is more
  permissive than firmware's fixed-pool parser. The CLI/recipes generate small,
  canonical requests.
- **Timing:** firmware blocked commands may emit events before their response;
  the host client buffers/eventually reports them in arrival order, and CLI
  JSONL output preserves arrival order. `measure` timestamps come from the
  device clock (`ts_ms` since boot on firmware, monotonic ms on simulator).
- **Host-only CSV field names** (`avg_mv`, `range_switches`, `pd_*`) are a
  presentation flattening of firmware structures, not additional wire fields.

## Known limits and not implemented

- No hardware bring-up; serial backend untested on real CDC; firmware target
  voltage/current-limit hardware, physical eFuse/PTC and PD/DFP fault handling,
  and SWD/UART/UI remain unimplemented or placeholder, while measurements,
  ctrl GPIO, boot/reset, buzzer, keys and software overcurrent latches are wired
  but not board-validated.
- Firmware/host core do not implement: SPI/I²C,
  trigger, on-device macros, UART/SWO data channels, SOURCE software control,
  target 1.2 V supply, PD budgeting.
- Host CLI and YAML recipes expose `boot` and `reset`; `run`/UART/etc. remain
  unsupported and are rejected during validation. Local Flash macros are
  absent.
- `buzzer.beep` is non-blocking with no mute setting; the simulator models the
  timer but does not persist an active beep across process restarts.
- `selftest` is partial: SPI/I²C loopback, eFuse/voltage-select, SWO loopback
  and macro checks are not implemented. The simulator cannot inject selftest
  item failures and always reports zero key/IN_C masks; firmware full scope
  fails its INA items until TARGET_POWER/EXT_POWER monitors exist and their
  rails are powered; `ina_ext_low` uses the 50 mA range.
- `measure --csv` is aggregate-only; for raw time series use `telemetry --csv`.
- Simulator is not an electrical/safety model: constant loads, ideal supplies,
  simple overcurrent latch, no noise/transients/thermal behavior; HAL failures
  are only injectable in the firmware mock harness, not in the host simulator.
- Simulator state persistence is a single-user temp file without locking.
- Firmware harness virtual time advances only on controls/blocking commands;
  CLI telemetry windows against it produce no events without injected controls.
  Interop tests cover event shape via the client and `@advance` controls.
- `info.input`, `vtref_mv`, `simulated`, fault fields and extras are simulator
  only; clients must treat them as optional.
- Only the shared commands listed above are covered; commands listed in v0.5
  return `E_UNKNOWN` on firmware.

## References

- [firmware/README.md](../../firmware/README.md) — canonical core, harness
  controls, host build, safety/state rules, sample/telemetry scheduling.
- [firmware/src/udb_core.c](../../firmware/src/udb_core.c) — canonical
  implementation.
- [README.md](../../README.md), [CHANGELOG.md](../../CHANGELOG.md).
- [docs/report_v0.5.html](../../docs/report_v0.5.html) §6.2–6.6;
  [v0.6](../../docs/report_v0.6.html) §7;
  [v0.7](../../docs/report_v0.7.html) §6;
  [v0.8](../../docs/report_v0.8.html) §6;
  [v0.9](../../docs/report_v0.9.html) §6.1.
