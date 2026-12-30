# UDB-1 firmware — milestone 1: UDB-CTL core + RP2040 skeleton

This directory is the first firmware milestone for the **Full-Featured Debug Console (UDB-1)**:

- a Pico SDK project that builds a real RP2040 `firmware.elf` and `firmware.uf2`;
- a transport-independent, host-testable **UDB-CTL JSONL protocol/state core**
  shared verbatim between firmware and host tests;
- a deterministic **mock HAL** and 63 Python `unittest` tests that drive the real
  host-built core over JSONL;
- an RP2040 HAL + minimal USB-CDC main loop.

Firmware version reported by `info`: `0.1.0` (protocol tag `UDB-CTL/1`).
The protocol baseline is `docs/report_v0.5.html` §6.2–6.4, with the
v0.8/v0.9 power-limit extensions (target `ilim_ma` 500–3000 mA; external supply
0–30 V / 5 A, auto range 30/20 mA hysteresis). This milestone has **not been
run on hardware**; see [Real vs mocked](#real-vs-mocked) for exactly what the
RP2040 build does today.

---

## Quick start

Requirements: CMake ≥ 3.20, Ninja, Python 3 (stdlib only; `pytest` is not
needed), a C11 host compiler, and for the firmware target Pico SDK 2.3.1 plus
an Arm GNU Toolchain that includes newlib.

```bash
# 1. Host build + unit tests (no Pico SDK, no hardware)
make -C firmware test

# 2. RP2040 firmware (uses the official Arm GNU Toolchain; see toolchain note)
make -C firmware firmware \
    PICO_SDK_PATH=/Users/yp/pico-sdk \
    PICO_TOOLCHAIN_PATH=/Users/yp/tools/arm-gcc-expanded/Payload
```

Equivalent manual build:

```bash
cmake -S firmware -B firmware/build -G Ninja \
    -DPICO_SDK_PATH=/path/to/pico-sdk \
    -DPICO_TOOLCHAIN_PATH=/path/to/arm-gnu-toolchain \
    -DPICO_BOARD=pico
cmake --build firmware/build
```

Outputs (all in `firmware/build/`): `firmware.elf`, **`firmware.uf2`**,
`firmware.bin`, `firmware.hex`, and `firmware.elf.map`. `PICO_BOARD` defaults
to `pico`; override it for a custom board. The boot ROM accepts `firmware.uf2`
over USB mass storage (hold BOOTSEL while resetting the RP2040). On a Pico the
USB CDC console enumerates as a serial port; the firmware prints **no banner**.

### Toolchain note (important on this machine)

The Homebrew `arm-none-eabi-gcc` 16.2.0 at `/opt/homebrew/bin` is installed
**without newlib** (there is no `arm-none-eabi/lib/libc.a`). It gets through
compilation but fails linking the SDK boot stage:

```text
/opt/homebrew/opt/arm-none-eabi-binutils/bin/arm-none-eabi-ld: cannot find -lg: Invalid argument
/opt/homebrew/opt/arm-none-eabi-binutils/bin/arm-none-eabi-ld: cannot find -lc: Invalid argument
collect2: error: ld returned 1 exit status
```

Use the complete **Arm GNU Toolchain** instead. On the current development
machine it is already unpacked at
`/Users/yp/tools/arm-gcc-expanded/Payload` (Arm GNU Toolchain 15.3.Rel2, GCC
15.3.1, newlib present). Pass its prefix as `PICO_TOOLCHAIN_PATH` (as above) or
put its `bin/` first on `PATH`. The host build/tests do not use this toolchain.

The Pico SDK's `picotool` was not installed, so the first configure downloads
and builds it inside `firmware/build/_deps/picotool` (needs network access once).

### Verified locally

- `make -C firmware test` → **`Ran 63 tests in 15.060s` / `OK`** (63/63 `ok`).
- Firmware build with Pico SDK 2.3.1 + Arm GNU Toolchain 15.3.Rel2, from an
  empty `firmware/build` via the documented `make` command → exit 0, ending
  with **`[106/106] Linking CXX executable firmware.elf`**. The four firmware
  sources are compiled with `-Wall -Wextra -Werror` and produced no compiler
  warnings (the only warnings in the build log are CMake's expected
  "no installed picotool / building from source" notices while picotool is
  bootstrapped).
- `firmware.elf`: 713 KB, `ELF 32-bit LSB executable, ARM, EABI5`, statically
  linked with debug info; `firmware.uf2`: 102 KB, 204 blocks, RP2040 family,
  flash address `0x10000000`. `arm-none-eabi-size`: text 57108, data 0,
  bss 11632 (the core state is static; no heap use in the core).
- Core 0 stack is raised from the 2 KiB Pico default to 3 KiB
  (`PICO_STACK_SIZE=0xC00`, `UDB_STACK_SIZE` overrides), verified in the map:
  `__StackBottom=0x20041400`, `__StackTop=0x20042000`.

---

## Directory layout

```text
firmware/
├── CMakeLists.txt          Pico SDK firmware project
├── Makefile                host + test + firmware convenience targets
├── README.md               this file
├── src/
│   ├── udb_json.{h,c}      strict, dependency-free JSON reader (fixed pools)
│   ├── udb_hal.h           HAL boundary: pins/time/measure/gpio ops
│   ├── udb_core.{h,c}      UDB-CTL commands, state machine, safety, events, telemetry
│   ├── hal_pico.{h,c}      RP2040 HAL (clock, pins, placeholder power stage)
│   ├── udb_pins.h          PLACEHOLDER pin map — reconcile with final schematic
│   └── main.c              RP2040 USB-CDC JSONL transport loop
├── host/
│   ├── hal_mock.{h,c}      deterministic mock HAL (virtual clock, simulated loads, fault injection)
│   └── main.c              host JSONL harness + test-only @controls
└── tests/
    ├── udbctl_client.py    stdlib JSONL subprocess client
    ├── udbtest.py          shared unittest base + helpers
    ├── test_protocol.py    framing, JSON parsing, ids, errors, info, events
    ├── test_power.py       target/ext power, interlocks, cycles, ranges, HAL failures
    ├── test_measure_gpio.py measure aggregation/auto-range, GPIO commands
    └── test_telemetry.py   telemetry validation, scheduling, samples, nulls
```

Host build outputs go to `firmware/build-host/udb_host`; the Pico build goes to
`firmware/build/`. Both are git-ignored. The only runtime dependency is libc
(`snprintf`/`strcmp`/etc.); there is no external JSON library and no heap
allocation in the parser or core.

---

## Real vs mocked

| Function | RP2040 firmware (`src/hal_pico.c`) | Host tests (`host/hal_mock.c`) |
|---|---|---|
| JSONL transport | Real USB CDC via Pico SDK stdio/TinyUSB; one line at a time; stdout carries only protocol objects | stdin/stdout of `build-host/udb_host` |
| Time | Real `to_ms_since_boot()` / `sleep_ms()` | Virtual millisecond clock; only `delay_ms` and `@advance` move it |
| SOURCE switch | Reads two placeholder GPIOs (INT/EXT sense, pull-downs); contradictory states → OFF | `@source off\|int\|ext` |
| External VTREF guard | Reads a placeholder VTREF-sense GPIO (must be wired external-only) | `@vtref 0\|1` |
| Target set (V / Ilimit) | **Placeholder:** stores the configuration only; no voltage-select or current-limit hardware is driven yet | Simulated; load current `@load target <ma>` |
| Target enable | Drives placeholder `TARGET_EN` GPIO (active high, low at boot) | Simulated switch |
| External enable / cycle | Drives placeholder `EXT_EN` GPIO; cycle is off-wait-on | Simulated switch |
| External range | Drives placeholder `EXT_RANGE_LOW` GPIO; high/low selection is tracked | Simulated shunt: LOW clamps at 50 mA, HIGH at 5000 mA |
| INA226/INA228 measurements | **Not implemented:** `measure()` fails → `measure.read` returns `E_HW`, telemetry channels are `null` | Simulated target/ext/pd readings (see below) |
| GPIO port `exp` (J14) | **Real RP2040 GPIO0–3** on placeholder pins; high-Z inputs at boot, direction/read/write wired | Simulated with `@pin ctrl\|exp <ch> 0\|1` |
| GPIO port `ctrl` (J12, MCP23017) | **Not implemented:** no I²C driver yet → `E_HW` | Simulated |
| Serial | `"UDB1-" + RP2040 unique board id` | `UDB1-MOCK` |
| Safety/state rules, protocol, telemetry, auto-range | **The same `udb_core.c`** | **The same `udb_core.c`** |

Mock measurement model (host tests):

```text
target: mv = target_on ? target_mv : 0,  ma = target_on ? target_load_ma : 0
ext:    mv = ext_on ? ext_mv : 0,        ma = ext_on ? min(ext_load_ma, range_limit) : 0
pd:     mv = pd_mv,                      ma = min(pd_load_ma, 5000)
mw = mv * ma / 1000 (integer)
```

Defaults: target load 120 mA, ext load 100 mA / 5000 mV, PD 15000 mV / 500 mA;
range limits LOW = 50 mA, HIGH = 5000 mA. Reading an overloaded LOW range clamps,
like a real shunt/amplifier, which is what makes the auto-range tests realistic.

Not in this milestone (RP2040 side is a safe skeleton, not a working power
instrument): pin map validation against the schematic, target voltage/current
limit DAC/PWM, INA drivers, MCP23017 driver, eFuse/PTC/over-current response,
fault latching/`fault` events, discharge timing, SOURCE=PD/5 V-only power
budgeting, multiple USB CDC interfaces (UDB-CTL + 2×TTL UART), CMSIS-DAP, UI.

---

## UDB-CTL protocol subset

Each request/response/event is one UTF-8 JSON object on its own line (`LF`; a
trailing `CR` is tolerated), from §6.2 of the v0.5 report. Responses echo the
request `id`; async events carry `event`, `ts_ms`, `data`. Unknown fields in
requests and unknown event names should be ignored (forward compatibility).

```text
→ {"id":1,"cmd":"info"}
← {"id":1,"ok":true,"result":{"fw":"0.1.0","protocol":"UDB-CTL/1",...}}
→ {"id":2,"cmd":"power.target.set","args":{"mv":3300,"ilim_ma":2000}}
← {"id":2,"ok":true,"result":{"mv":3300,"ilim_ma":2000,"on":false}}
← {"event":"power.state","ts_ms":0,"data":{"source":"off","target_on":false,...}}
```

Implemented commands: `info`, `power.target.set/on/off/cycle`,
`power.ext.on/off/cycle`, `power.ext.range.set`, `measure.read`,
`gpio.config/write/read`, `telemetry.start/stop`. Other commands listed in the
v0.5 report (`selftest`, `boot.set`, `reset.pulse`, `spi.*`, `i2c.*`,
`trigger.*`, `buzzer.beep`, `macro.*`, `fault.clear`) return `E_UNKNOWN` for now.

### Framing, ids, errors

- Request `id` is required: an integer in `1..4294967295`; it is echoed
  unchanged. Missing/invalid ids get a response with **`id: 0`**.
- Malformed JSON, non-object roots and over-long lines also get `id: 0`.
  Once a valid `id` is known, command/argument errors echo that id.
- Blank / whitespace-only lines are ignored (no response).
- Max line length: **1024 bytes**. Longer lines are rejected before parsing:
  `E_ARG` `"line too long"`.
- JSON parser limits: 48 value nodes, 384 bytes of decoded strings, nesting
  depth 8, integers must fit in int64; fractions/exponents parse but integer
  fields reject them (`E_ARG`). `\u0000` is rejected. Unknown args may contain
  arbitrary JSON within those limits.
- Error codes used: `E_ARG` (malformed input / missing or wrong-typed field /
  invalid enum), `E_RANGE` (numeric value outside its permitted range or set),
  `E_STATE` (state/SOURCE forbids the command), `E_SAFETY` (VTREF back-power
  interlock), `E_HW` (HAL failure), `E_UNKNOWN` (unknown command). `E_BUSY` and
  `E_TIMEOUT` are reserved and never emitted yet.
- Error shape: `{"id":N,"ok":false,"error":{"code":"E_...","message":"..."}}`;
  a failed response has no `result`, and a successful one has no `error`.
- Requests are executed sequentially; only one outstanding request is assumed.

### Defaults and limits

| Item | Value |
|---|---|
| target config at boot | `mv=3300`, `ilim_ma=2000`, output OFF |
| target `mv` set | `1800`, `3300`, `5000` only |
| target `ilim_ma` | `500..3000` mA; omitted/default **2000** (v0.8/v0.9 extension) |
| target cycle timing | `off_ms` `50..5000` default **100**; `settle_ms` `0..2000` default **0** |
| ext cycle `off_ms` | `50..5000` default **100** |
| ext range mode | `"auto"` (default) or `"high"`; `"low"` can never be forced |
| ext auto range | starts/stays HIGH when unpowered or forced; HIGH→LOW when sample current **< 20 mA**, LOW→HIGH when **> 30 mA**; adapts only while ext is ON |
| measure `duration_ms` | `10..60000` |
| measure `interval_ms` | `10..1000` default **100** |
| telemetry `interval_ms` | `50..1000`; **required** |
| telemetry channels | non-empty array from `target`, `ext`, `pd`; duplicates rejected; max 3 |
| GPIO channel | `0..3`; default direction `in` (high-Z); writes require `out` |
| GPIO value | `0` or `1` (integer) |
| parsing input | `gpio.config`: `{port:"ctrl"\|"exp", channel, dir:"in"\|"out"}`; `gpio.write`: `{port, channel, value}`; `gpio.read`: `{port?}` |

`power.state` event `data` fields: `source` (`off`/`int`/`ext`), `target_on`,
`target_mv`, `target_ilim_ma`, `ext_on`, `ext_range_mode`, `ext_range`.
`ts_ms` is a 32-bit monotonic millisecond count since boot (wraps after ~49.7
days; the core handles wrap for scheduling).

### Command reference

On success, `ok:true` and `result` is:

| Command | Args | `result` | Notes |
|---|---|---|---|
| `info` | — | `fw`, `protocol`, `hw`, `serial`, `source`, `target{mv,ilim_ma,on}`, `ext{on,range_mode,range}`, `telemetry{active,interval_ms,channels}`, `capabilities[]` | `source` comes from the mechanical switch |
| `power.target.set` | `mv` required, `ilim_ma?` | `{mv, ilim_ma, on:false}` | Refused with `E_STATE` while target output is ON. Configuration only; allowed regardless of SOURCE. Emits `power.state`. |
| `power.target.on` | — (unknown args ignored) | `{mv, ilim_ma, on}` | Requires **SOURCE=INT** (`E_STATE`); refuses with `E_SAFETY` if external VTREF is present. Idempotent when already ON (no new event). Emits `power.state` on change. |
| `power.target.off` | — | `{mv, ilim_ma, on:false}` | Always allowed (also while ON); idempotent; emits `power.state` only if it was ON. Calls HAL off/discharge. |
| `power.target.cycle` | `off_ms?`, `settle_ms?` | `{mv, ilim_ma, on:true, off_ms, settle_ms}` | Requires SOURCE=INT and no VTREF (`E_SAFETY` checked before and after the off period). Off → wait → on at current `mv` → wait settle. `off_ms`/`settle_ms` are measured actuals. Emits off then on only for actual transitions. |
| `power.ext.on` | — | `{on, range, range_mode}` | Requires **SOURCE=EXT** (`E_STATE`); idempotent when already ON; auto mode starts on HIGH. Emits `power.state`. |
| `power.ext.off` | — | `{on:false, range, range_mode}` | Always allowed; idempotent. |
| `power.ext.cycle` | `off_ms?` | `{on:true, range, range_mode, off_ms}` | Requires SOURCE=EXT; off → wait → on (auto resets HIGH). Emits transitions. |
| `power.ext.range.set` | `mode:"auto"\|"high"` | `{mode, range:"high"}` | `"low"`/other → `E_ARG`. Both modes select/remain HIGH immediately; auto then adapts. Emits `power.state` if mode/range changed. |
| `measure.read` | `channel`, `duration_ms`, `interval_ms?` | `{channel, samples, start_ms, end_ms, duration_ms, interval_ms, avg{mv,ma,mw}, min{...}, max{...}, last{...}}`; for `ext` also `range`, `range_mode`, `range_switches` | Blocking. See sampling rule below. HAL failure → `E_HW`. |
| `gpio.config` | `port`, `channel`, `dir` | `{port, channel, dir}` | Switching in→out drives the latch low before enabling the driver. Switching to in makes the pin high-Z. HAL failure → `E_HW`, state unchanged. |
| `gpio.write` | `port`, `channel`, `value` | `{port, channel, value}` | Requires configured output, else `E_STATE`. |
| `gpio.read` | `port?` | with port: `{port, values:[4 ints]}`; without: `{ports:{ctrl:[...], exp:[...]}}` | Outputs read back the pad/latch; inputs read the pin. |
| `telemetry.start` | `channels[]`, `interval_ms` | `{active:true, channels:[...], interval_ms}` | Restart/replace allowed while active (also resets the schedule). Response echoes requested channel order. No partial commit on invalid args. |
| `telemetry.stop` | — | `{active:false}` | Idempotent; also clears the stored subscription so `info` shows `active:false, interval_ms:0, channels:[]`. |

`power.target.set`/`power.ext.range.set` results and all echo-style results may
contain additional fields in later firmware versions; hosts must ignore
unknown fields.

### Events

- **`power.state`** — emitted when target/ext on/off state, target voltage or
  current limit, range mode, active ext range, or SOURCE changes (including
  the forced-off shutdown when the mechanical switch moves away from an active
  output). Not emitted for a no-op (already-on `on`, already-off `off`, a
  `target.set`/`range.set` that changes nothing).
- **`telemetry.sample`** — `{"event":"telemetry.sample","ts_ms":N,"data":{"target":{...}|null,"ext":{...}|null,"pd":{...}|null}}`.
  `data` always has all three keys; a channel is `null` when it is not
  subscribed **or** when its measurement failed. `target`/`pd` objects are
  `{mv,ma,mw}`; `ext` adds `range:"low"|"high"` and reports the range the
  sample was taken on. ext auto-range switches happen after the sample and
  queue a `power.state` event.
- **Not implemented yet:** `fault`, `trigger.captured`, `macro.state`.

Ordering and timing:

- Normal commands emit the response first, then any events caused by the
  command. Blocking commands (`measure.read`, `power.*.cycle`) pump the core so
  telemetry and SOURCE-change events may be emitted **before** their response
  (e.g. events arriving during the off/settle window). Clients must match
  responses by `id` and tolerate events at any point.
- Telemetry scheduling: first sample due at `start_ms + interval_ms`; after
  each sample the next due time is `now + interval_ms` (missed slots are
  skipped, never burst-replayed). The firmware ticks roughly every 1 ms from
  its idle loop and every ≤10 ms while blocked in a command, so intervals are
  best-effort at that granularity; the mock clock is exact.
- `measure.read` sampling: samples are taken at `start_ms + k*interval_ms` for
  `k = 0 .. ceil(duration_ms/interval_ms)-1`; the call then waits out the
  remainder so `end_ms - start_ms == duration_ms` with the mock clock (on
  hardware `end_ms` can be slightly later due to sleep/tick granularity).
  `samples = ceil(duration_ms / interval_ms)` (e.g. 40 ms / 10 ms → 4 samples;
  25 ms / 10 ms → 3 samples, at 0/10/20 ms, ending at 25 ms).
  `avg` is the per-field mean rounded to nearest integer (`(sum + n/2) / n`);
  `min`/`max`/`last` are per-field. `range_switches` counts range changes during
  the read; the reported `range` is the range selected at the end.
- The core is single-threaded; `ts_ms` comes from the HAL clock at event
  creation time.

### Safety and state rules (enforced in `udb_core.c`, not the HAL)

1. Outputs default OFF; `udb_core_init()` also calls target off / ext off /
   range HIGH as belt-and-braces after the HAL initialises pins safe.
2. SOURCE is a read-only mechanical input. `power.target.on`/`target.cycle`
   require SOURCE=INT; `power.ext.on`/`ext.cycle` require SOURCE=EXT; other
   combinations return `E_STATE`. Software can never change SOURCE.
3. When SOURCE moves away from the active output's position, that output is
   switched off immediately (also when the switch moves OFF) and a
   `power.state` event is emitted. This is checked on every tick and before
   every request is dispatched.
4. `power.target.set` is refused while the target output is ON (`E_STATE`);
   it is configuration-only and permitted while SOURCE is OFF/EXT.
5. External VTREF present (back-power guard) makes `power.target.on` and
   `power.target.cycle` fail with `E_SAFETY` without enabling the target.
   Cycle checks before turning off and again before turning on.
6. Target turn-off and external turn-off are always accepted (safe direction),
   regardless of SOURCE, and are idempotent.
7. Range modes are only `auto`/`high`; LOW is never forceable. Auto starts on
   HIGH, uses 30/20 mA hysteresis while ext is ON, and never adapts while ext
   is OFF. `ext.on` (re)starts auto on HIGH.
8. GPIO pins default to inputs/high-Z; `gpio.write` requires an output
   configuration (`E_STATE`). in→out drives the latch low first.
9. A failed HAL operation (`E_HW`) does not commit the logical state change
   (e.g. target_on failure leaves target logically OFF; failed off leaves it
   logically ON); `measure.read`/telemetry failures never emit fake samples.
10. Telemetry failures degrade to `null` per channel; `measure.read` fails with
    `E_HW`.

---

## Host test harness and test-only controls

`make -C firmware test` builds `build-host/udb_host` and runs the Python
`unittest` suite. The harness links the same `src/udb_core.c` and
`src/udb_json.c` as the firmware; only the HAL differs. Like a device, stdout
contains only protocol objects; diagnostics go to stderr.

Lines beginning with `@` are **test-harness controls**, never understood by
the firmware build. They produce no protocol response; the tests follow them
with a normal request (`info`) as a barrier to collect events produced by the
control:

| Control | Effect |
|---|---|
| `@source off\|int\|ext` | Move the simulated SOURCE switch; the core is ticked so the interlock acts immediately |
| `@vtref 0\|1` | External VTREF present/absent |
| `@load target\|ext\|pd <ma>` | Simulated load current in mA |
| `@extmv <mv>`, `@pdmv <mv>` | Simulated ext / PD voltage in mV (clamped ranges) |
| `@pin ctrl\|exp <ch> 0\|1` | Set an input-pin level for GPIO channel 0..3 |
| `@fail <op> 0\|1` | Inject HAL failure; `<op>` ∈ `target_set`, `target_on`, `target_off`, `ext_on`, `ext_off`, `ext_range_set`, `measure`, `gpio` |
| `@advance <ms>` | Advance the virtual clock 1 ms at a time, ticking the core each ms (deterministic telemetry and SOURCE interlock events) |

The Python client (`tests/udbctl_client.py`) spawns the harness, sends requests,
matches responses by id, collects events around each response, and exposes
`advance()`, `control()`, and raw-line helpers for malformed-framing tests.
Everything uses only the Python standard library.

### Test coverage (63 tests)

- `test_protocol.py` — `info` defaults/capabilities, id echo, unknown command,
  unknown fields ignored, error shape, missing args, malformed JSON corpus
  (trailing commas, comments/Nan/Infinity, bad numbers, bad escapes, lone
  surrogates, control chars, multiple values, non-object roots), id validation
  and boundaries, blank/CRLF/whitespace handling, `\u` escapes, line-too-long,
  parser resource limits, event shape.
- `test_power.py` — target set validation/boundaries/defaults, set-only-when-off,
  SOURCE interlock for on/cycle, VTREF `E_SAFETY`, on/off idempotence, cycle
  timings, event sequences/timestamps, source-change forced shutdown, ext
  on/off/cycle, ext range mode validation/events, HAL failure paths
  (no state commit on `E_HW`).
- `test_measure_gpio.py` — target on/off readings, PD channel, sample counts
  and durations, default interval, validation and boundaries, ext HIGH range,
  auto-range 20/30 mA boundaries and hysteresis, forced HIGH vs auto, auto
  restart from unpowered, range-switch HAL failure, GPIO both ports, input
  latches, direction changes, write-low-before-output, validation, HAL failure.
- `test_telemetry.py` — start/stop validation, invalid restart retaining
  config, interval boundaries 50/1000, all/subset channels and null fields,
  requested channel order, stop/restart scheduling, samples while target is
  on/off, auto-range telemetry + `power.state` ordering, measure-failure nulls,
  and telemetry pumped during blocking `measure.read` and `power.target.cycle`.

The tests use a fresh harness process per test so virtual time starts at 0.
Run a single module/test normally with `unittest`, e.g.:

```bash
cd firmware && PYTHONPATH=tests python3 -m unittest test_power -v
```

---

## Known limitations / next steps

- **No hardware run yet.** The RP2040 pin map in `src/udb_pins.h` is a
  placeholder; verify it against the frozen schematic before energising any
  output. The target voltage/current-limit hardware, INA226/INA228, MCP23017,
  high-side switches, eFuse/PTC and discharge path are not driven by this
  milestone.
- Measurements return `E_HW` on RP2040; telemetry subscribed channels are
  `null` until INA drivers land. `ctrl` GPIO commands return `E_HW` until the
  MCP23017 driver lands.
- No `fault`/`fault.clear`, latched faults, eFuse/over-current handling,
  PD/5V-only power budgeting, `selftest`, boot/reset, SPI/I²C/trigger/buzzer,
  macros, CMSIS-DAP, multiple CDC interfaces, or UI. Those remain on the
  roadmap from the v0.5/v0.8/v0.9 baselines.
- HAL failure on forced safety shutdowns (`sync_source` target/ext off) is not
  reported as a latched fault event yet; the logical output is marked off.
- JSON parser is intentionally a small strict subset (fixed pools, C strings,
  no NUL in strings, int64 integers); it is not a general-purpose JSON library.
- A `.uf2` was produced but not flashed; no on-device protocol run has been
  performed in this environment.
