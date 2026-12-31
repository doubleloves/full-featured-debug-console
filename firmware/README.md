# UDB-1 firmware — UDB-CTL core, RP2040 skeleton, I2C driver + board groundwork

This directory contains the UDB-1 firmware groundwork for the **Full-Featured Debug Console (UDB-1)**:

- a Pico SDK project that builds a real RP2040 `firmware.elf` and `firmware.uf2`;
- a transport-independent, host-testable **UDB-CTL JSONL protocol/state core**
  shared verbatim between firmware and host tests, with a deterministic mock
  HAL and 85 Python `unittest` protocol/command tests;
- an RP2040 HAL + minimal USB-CDC main loop;
- a hardware-independent **UI model** (`ui.c`, `ui.h`, `ui_font.h`): snapshot
  and dashboard line formatting, classic 5x7 font data and RGB565 row text
  rendering, six pages (Dashboard / Power / Measure / Keys / About / Settings),
  MENU-key navigation, PWM backlight control and two-press confirmation with
  on-screen result/error notices, covered by 16 C cases plus 2 sanity checks, plus the RP2040
  **ST7789/SPI transport** (`ui_st7789.c`) and 250 ms **main-loop dashboard
  task** (`ui_app.c`);
- **host-testable I2C device drivers** for the INA226 power monitor, the
  INA228 power/energy/charge monitor and the MCP23017 GPIO expander
  (`udb_i2c`, `udb_ina226`, `udb_ina228`, `udb_mcp23017`), plus a
  caller-configured **board composition layer** (`udb_board`) mapping them to
  HAL-facing measurement and ctrl-GPIO semantics. A deterministic fake I2C bus
  and 83 C unit tests cover this groundwork. **MCP23017 U57, the U33 INA226
  PD/input monitor, and the target/external INA226/INA228 measurement channels
  are now wired** to `hal_pico.c` through the I2C0 backend
  (J12 ctrl GPIO0-3, key pull-ups, safe BOOT/PWR defaults, PD/target/ext
  voltage-current-power; target/ext addresses and shunts are provisional until
  their pages are placed). `boot.set` drives J12 BOOT0/BOOT1 through U57,
  `reset.pulse` drives the shared open-drain nRESET gate, and `buzzer.beep`
  drives the local UI buzzer on GPIO16 PWM0A non-blockingly; `selftest`
  provides a partial quick/full hardware check; the `udb_board`
  composition layer remains unwired
  (see [I2C driver integration notes](#i2c-driver-integration-notes)).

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
# 1. Host build + all unit tests (protocol + I2C driver tests; no Pico SDK, no hardware)
make -C firmware test

# Optional: only the C driver unit tests (TAP output)
make -C firmware driver-test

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

- `make -C firmware test` → C driver suite **`# 83 driver tests, 0 failed`**,
  then Python `unittest` **`Ran 148 tests in 15.213s` / `OK`**: the 63 existing
  protocol tests + 83 per-case driver/board tests exposed by
  `tests/test_drivers.py` + 2 driver-binary sanity checks. The C driver suite and the full unittest
  suite also pass under an ASan+UBSan host build.
- Firmware build with Pico SDK 2.3.1 + Arm GNU Toolchain 15.3.Rel2, from an
  empty `firmware/build` via the documented `make` command → exit 0, ending
  with **`[111/111] Linking CXX executable firmware.elf`**. All firmware C
  sources (including the five driver/board files) compile with
  `-Wall -Wextra -Werror` and produced no compiler warnings (the only warnings
  in the build log are CMake's expected "no installed picotool / building from
  source" notices while picotool is bootstrapped). At that milestone the
  drivers were not referenced by `hal_pico.c`, so the linker garbage-collected
  them; MCP23017 is now referenced (see the next bullets).
- After reconciling `udb_pins.h` with the `MCU` schematic page (2026-12-31):
  `make -C firmware test` still passes 148 tests; the Pico SDK build rebuilt
  `hal_pico.c` and linked `firmware.elf` with no compiler warnings. This
  validates the macros/build only — there is still no hardware run.
- After the `TARGET_IO` (JTAG/SWD) page forced `GPIO6/GPIO29` to
  `SWDIO_OE_FWD/REV` (2026-12-31), the same checks were re-run:
  **148 tests OK**, Pico SDK build rebuilt `hal_pico.c` and linked
  `firmware.elf` without warnings. No hardware run.
- After wiring the MCP23017 U57 ctrl backend through I2C0 (2026-12-31):
  `hal_pico.c` now references `udb_mcp23017.c` and the Pico build links
  `hardware_i2c`; `make -C firmware test` still passes 148 tests and the Pico
  SDK build linked `firmware.elf` without warnings. `udb_ina226.c`,
  `udb_ina228.c` and `udb_board.c` remain unreferenced. No hardware run; the
  ctrl GPIO path has not been validated on a board.
- After wiring the U33 INA226 PD/input measurement (2026-12-31):
  `hal_pico.c` references `udb_ina226.c`; `make -C firmware test` still passes
  148 tests and the Pico SDK build linked `firmware.elf` without warnings.
  `udb_ina228.c` and `udb_board.c` remain unreferenced. No hardware run;
  neither the MCP23017 nor the U33 path has been validated on a board.
- After wiring the provisional target/ext measurement routes (2026-12-31):
  `hal_pico.c` also references `udb_ina228.c`; `make -C firmware test` still
  passes 148 tests and the Pico SDK build linked `firmware.elf` without
  warnings. Only `udb_board.c` remains unreferenced. No hardware run; the
  U11/U12/U13 identities are provisional and those channels have not been
  validated on a board.
- After adding `boot.set`/`reset.pulse` (2026-12-31): `make -C firmware test`
  → **152 tests OK** (4 new target-control cases; the C driver/board suite
  remains 83); the Pico SDK build rebuilt `hal_pico.c`/`udb_core.c` and
  linked `firmware.elf` without warnings. No hardware run; BOOT0/BOOT1 and
  nRESET pulses have not been validated on a board, and the shared nRESET gate
  also reaches the SWD target reset net.
- After adding `buzzer.beep` (2026-12-31): `make -C firmware test` → **156
  tests OK** (4 new buzzer cases; the C driver/board suite remains 83); the
  Pico SDK build linked `hardware_pwm` and rebuilt `firmware.elf` without
  warnings. No hardware run; the buzzer PWM path and real acoustic output have
  not been validated on a board.
- After adding the partial `selftest` command (2026-12-31): `make -C
  firmware test` → **160 tests OK** (4 new selftest cases; the C driver/board
  suite remains 83); the Pico SDK build rebuilt `udb_core.c` and linked
  `firmware.elf` without warnings. No hardware run; the full scope is expected
  to fail on the current board until TARGET_POWER/EXT_POWER monitors exist.
- After adding key/IN_C scanning to `selftest` (2026-12-31): `make -C
  firmware test` → **161 tests OK** (one new key/in_c mask case; the C
  driver/board suite remains 83); the Pico SDK build rebuilt `hal_pico.c` and
  `udb_core.c` and linked `firmware.elf` without warnings. No hardware run;
  the MCP23017 key/IN_C reads have not been validated on a board.
- After adding software overcurrent latching and `fault.clear` (2026-12-31):
  `make -C firmware test` → **166 tests OK** (5 new fault cases; the C
  driver/board suite remains 83); the Pico SDK build rebuilt `udb_core.c` and
  linked `firmware.elf` without warnings. No hardware run; no physical
  overcurrent injection or eFuse coordination has been tested.
- After adding the hardware-independent UI model/font (2026-12-31): `make -C
  firmware test` → **174 tests OK** (6 new C UI cases + 2 UI sanity checks; the
  driver/board cases remain 83); the Pico SDK build compiled `src/ui.c` and
  linked `firmware.elf` without warnings. Nothing references the UI code yet,
  so the linker drops it and the ELF/UF2 sizes are unchanged. No hardware run;
  the ST7789/SPI display transport has not been implemented or validated.
- After wiring the ST7789/SPI transport and UI app (2026-12-31): `make -C
  firmware test` still passes **174 tests OK** (the UI hardware drivers are not
  part of the host build); the Pico SDK build compiled `ui_st7789.c` and
  `ui_app.c`, linked `hardware_spi`, and produced `firmware.elf` without
  warnings. No hardware run; panel init sequencing, 320×240 orientation,
  INVON polarity, 40 MHz SPI timing and the backlight have not been validated.
- After adding the three UI pages and MENU navigation (2026-12-31): `make -C
  firmware test` → **177 tests OK** (9 C UI cases: 3 new page/cycle cases, plus
  2 UI sanity checks; driver/board cases remain 83); the Pico SDK build
  rebuilt `ui.c`/`ui_app.c` and linked `firmware.elf` without warnings after
  fixing an enum range warning. No hardware run; MENU polling/debounce and the
  pages have not been validated on a panel.
- After adding local UI key actions (2026-12-31): `make -C firmware test` →
  **181 tests OK** (4 new `@uiaction` protocol/command cases; UI C cases stay
  9 + 2 sanity); the Pico SDK build rebuilt `udb_core.c`/`ui_app.c`/`main.c`
  and linked `firmware.elf` without warnings. No hardware run; PWR/RST/AUTO/
  BOOT key actions and MENU paging have not been tested with real switches or
  a panel.
- After adding Power and Measure pages (2026-12-31): `make -C firmware test` →
  **183 tests OK** (11 C UI cases: 2 new page cases, plus 2 UI sanity checks;
  driver/board cases remain 83); the Pico SDK build rebuilt `ui.c` and linked
  `firmware.elf` without warnings. No hardware run; the two new pages and the
  five-page MENU cycle have not been validated on a panel.
- After adding the Settings page and backlight PWM (2026-12-31): `make -C
  firmware test` → **184 tests OK** (12 C UI cases: 1 new Settings-page case,
  plus 2 UI sanity checks; driver/board cases remain 83); the Pico SDK build
  rebuilt `ui.c`/`ui_st7789.c`/`ui_app.c` and linked `firmware.elf` without
  warnings. No hardware run; the backlight PWM, Settings page and AUTO-on-
  Settings behavior have not been validated on a panel.
- After adding two-press confirmation and result/error notices (2026-12-31):
  `make -C firmware test` → **188 tests OK** (16 C UI cases: 2 new pure
  state/screen cases plus 2 new `ui_app` behavior cases that drive the actual
  key/confirm/timeout/render path through the mock HAL and a fake display, plus
  2 UI sanity checks; driver/board cases remain 83). The Pico SDK build rebuilt
  `udb_core.c`/`ui.c`/`ui_app.c` and linked `firmware.elf` without warnings.
  No hardware run; double-press behavior, the 3 s windows, notice colors and
  the panel rendering of the feedback rows have not been validated on hardware.
- `firmware.elf`: 961 KB, `ELF 32-bit LSB executable, ARM, EABI5`, statically
  linked with debug info; `firmware.uf2`: 154 KB, 308 blocks, RP2040 family,
  flash address `0x10000000`. `arm-none-eabi-size`: text 83836, data 0,
  bss 24216 (the core state plus UI row/screen buffers is static; no heap use).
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
│   ├── udb_i2c.{h,c}       I2C bus vtable + 8/16/24/40-bit register helpers
│   ├── udb_ina226.{h,c}    INA226 driver: config/calibration, V/I/P reads, IDs
│   ├── udb_ina228.{h,c}    INA228 driver: 20-bit V/I/P, temp, energy/charge, IDs
│   ├── udb_mcp23017.{h,c}  MCP23017 driver: direction, pull-ups, latches, GPIO reads
│   ├── udb_board.{h,c}     caller-configured board layer: init, measure, ctrl GPIO
│   ├── ui.{h,c}            UI state snapshot, 320×240 dashboard lines, 5x7 text renderer
│   ├── ui_font.h           classic 5x7 bitmap font (BSD-2-Clause, see NOTICE.md)
│   ├── ui_st7789.{h,c}     ST7789V SPI1 transport (J16, 320×240 landscape, row-band writes)
│   ├── ui_app.{h,c}        idle-loop dashboard task (250 ms changed-row refresh)
│   ├── hal_pico.{h,c}      RP2040 HAL (clock, pins, placeholder power stage)
│   ├── udb_pins.h          RP2040 pin map — reconciled with the MCU schematic page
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
    ├── test_telemetry.py   telemetry validation, scheduling, samples, nulls
    ├── fake_i2c.{h,c}      deterministic fake I2C bus + INA226/INA228/MCP23017 register models + fault injection
    ├── driver_tests.c      C unit tests (TAP-style runner: --list / --run <name> / all)
    ├── test_drivers.py     unittest wrapper exposing each C driver case as its own test
    ├── ui_tests.c          C UI model/font/app tests (TAP-style runner)
    ├── test_ui.py          unittest wrapper exposing each C UI case as its own test
    └── test_ui_actions.py  local UI key actions through @uiaction
```

Host build outputs go to `firmware/build-host/udb_host`; the Pico build goes to
`firmware/build/`; the C driver test binary is `build-host/udb_driver_tests`.
All are git-ignored. The only runtime dependency is libc (`snprintf`/`strcmp`/
etc.); there is no external JSON library, no heap allocation in the parser or
core, and no external driver library.

---

## Real vs mocked

| Function | RP2040 firmware (`src/hal_pico.c`) | Host tests (`host/hal_mock.c`) |
|---|---|---|
| JSONL transport | Real USB CDC via Pico SDK stdio/TinyUSB; one line at a time; stdout carries only protocol objects | stdin/stdout of `build-host/udb_host` |
| Time | Real `to_ms_since_boot()` / `sleep_ms()` | Virtual millisecond clock; only `delay_ms` and `@advance` move it |
| SOURCE switch | Reads GPIO21/22 (INT/EXT sense, pull-downs); contradictory states → OFF | `@source off\|int\|ext` |
| External VTREF guard | Reads GPIO20 (VTREF sense; must be wired external-only) | `@vtref 0\|1` |
| Target set (V / Ilimit) | **Placeholder:** stores the configuration only; no voltage-select or current-limit hardware is driven yet | Simulated; load current `@load target <ma>` |
| Target enable | Drives `TARGET_EN` GPIO17 (active high, low at boot) | Simulated switch |
| External enable / cycle | Drives `EXT_EN` GPIO18; cycle is off-wait-on | Simulated switch |
| External range | Drives `EXT_RANGE_LOW` GPIO19; high/low selection is tracked | Simulated shunt: LOW clamps at 50 mA, HIGH at 5000 mA |
| I2C bus / device drivers | **I2C0 backend live** (GPIO4/5, 100kHz, 5ms transaction timeout) for U57 MCP23017 at 0x20, U33 INA226 at 0x41, and the provisional target U11 INA226 at 0x40 / external INA228 U12 0x44 and U13 0x45; the `udb_board` composition layer still compiles but is not wired | Deterministic fake I2C bus with transaction log, INA226-style 16-bit model, INA228 mixed 16/24/40-bit model, MCP23017 port model and fault injection |
| INA226/INA228 measurements | **All three channels wired.** PD U33 INA226 (0x41, 10mΩ, 5000mA); target U11 INA226 (provisional 0x40, 10mΩ, 3000mA); external high U12 INA228 (provisional 0x44, 10mΩ, 5000mA) and low U13 INA228 (provisional 0x45, 1Ω, 50mA) selected by the core's range. Default AVG_16 config, 40ms first-conversion wait, lazy probe and re-probe, negative/over-range rejected. TARGET_POWER/EXT_POWER pages are not placed yet, so measured hardware does not exist and a missing device yields `E_HW`; the identities are provisional | Protocol tests: simulated target/ext/pd readings (see below); driver/board tests: fake INA226/INA228 register values and calibration-driven scaling |
| GPIO port `exp` (J14) | **Real RP2040 GPIO23–26**; high-Z inputs at boot, direction/read/write wired | Simulated with `@pin ctrl\|exp <ch> 0\|1` |
| GPIO port `ctrl` (J12, MCP23017) | **Wired directly via U57 @0x20 port B GPB0–3** (IODIR/OLAT preserves other bits); keys GPA0–4 pull-ups enabled, GPB4–6 IN_C inputs, GPA6/GPA7/GPB7 BOOT0/BOOT1/PWR_EN driven low at init; lazily retried if target rail is off | Protocol tests: simulated; driver/board tests: fake MCP23017 model (IODIR/GPPU/OLAT/GPIO pin semantics) |
| Target control BOOT0/BOOT1 | **Wired:** U57 GPA6/GPA7 → U68 TXU0304 → J12.4/5; defaults 0/0 at boot; `boot.set` performs a read-modify-write of the port A latch | Simulated via `boot.set`; `@fail boot` injects E_HW |
| Target nRESET | **Wired:** `reset.pulse` drives RP2040 GPIO7 high for the requested time then low; GPIO7 drives Q52 (SWD) and Q53 (J12) gates, so both target-side nRESET outputs share the pulse; default low (released) | Simulated pulse advances the virtual clock and pumps telemetry; `@fail reset` injects E_HW |
| Local UI buzzer | **Wired:** `buzzer.beep` starts PWM0A on GPIO16 (256-count wrap, 50% duty, 2–4 kHz) into R146/Q21 low-side switch; core timer stops it after `ms` and leaves GPIO16 low. Mute setting not implemented | Simulated non-blocking timer reflected in `info.buzzer`; `@fail buzzer` injects E_HW; `@advance` expires it |
| Self-test | **Partial:** quick reads U57 ctrl GPIOs (MCP23017 path), J14 exp GPIOs and U57 keys/IN_C masks; full additionally samples PD/target/ext-high/ext-low INA channels and plays a 20 ms buzzer chirp. No SPI/I²C loopback, eFuse/voltage-select, SWO or macro checks | Protocol tests for quick/full shape, key/IN_C masks, scope validation and HAL failure injection via `@fail gpio/ui/measure/buzzer`; host controls `@keys <mask>` and `@inc <mask>` |
| Software overcurrent faults | **Wired as a partial eFuse substitute:** every 100 ms while target/ext is on (and on each sampled `measure.read`/telemetry value), target comparator > `ilim_ma` or ext comparator ≥ 5000 mA cuts that output, latches `E_OVERCURRENT` and emits `fault` + `power.state`; `info.target.fault`/`info.ext.fault` appear only while latched; `fault.clear` clears once outputs are off and stops the buzzer | `@load target/ext` over-limit scenarios, periodic and measure-path trips, `E_STATE` interlocks, `fault.clear`, no-fault clear; `info`/event shape |
| Local display UI | **Wired:** `ui.c` captures/formats the 320×240 dashboard and renders 5×7 RGB565 text; `ui_st7789.c` drives J16 via SPI1 at 40 MHz (GPIO10 SCK, GPIO11 MOSI, GPIO13 CS, GPIO14 DC, GPIO15 RST) in landscape, with backlight GPIO12 PWM (20 kHz, 25/50/75/100%) and row-band GRAM writes; `ui_app.c` refreshes changed rows every 250 ms from the idle main loop. Five keys are polled every 50 ms with two-sample debounce and rising-edge detection: MENU cycles Dashboard -> Power -> Measure -> Keys -> About -> Settings and cancels a pending prompt; PWR and RST need a matching second press within 3 s (yellow confirmation line); AUTO and BOOT run immediately and cancel any prompt; PWR toggles the target output via the core's SOURCE/VTREF/fault interlocks; RST emits a 20 ms nRESET pulse; AUTO toggles external range mode auto/high (on Settings it cycles backlight brightness); BOOT toggles BOOT0 (no automatic reset). Each action shows a green `LAST: ...` line for 3 s, or a red `LAST: ACTION FAILED (E_...)` line with the core error code. No tearing control; panel init/orientation/INVON and timing are unvalidated | C UI suite (16 cases + 2 sanity): default/active/fault screens, Power/Measure/Keys/About/Settings pages, six-page cycle/navigation, footer clearing, key/IN_C display, A-glyph pixels, 2× scaling, fallback/clipping, state capture from a fake HAL, confirmation state/timeout/wrap, feedback rows, and `ui_app` key/debounce/menu/backlight flow through a fake display; display transport is compile-checked only |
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

Not yet wired into the RP2040 side (still a safe skeleton, not a working power
instrument): the `udb_board` composition layer above (U33 INA226 PD/input, the
provisional target U11 and external U12/U13 measurement routes, and U57
MCP23017 are wired directly in `hal_pico.c`), target
voltage/current-limit DAC/PWM, eFuse/PTC/over-current response, fault
latching/`fault` events,
discharge timing, SOURCE=PD/5 V-only power budgeting, multiple USB CDC
interfaces (UDB-CTL + 2×TTL UART), CMSIS-DAP, UI.

---

## RP2040 pin map (MCU page, reconciled 2026-12-31)

`src/udb_pins.h` now follows the new `MCU` schematic page
([MCU.esch2](../hardware/UDB-1/sch/Schematic1/MCU.esch2),
[MCU_PLAN.md](../hardware/MCU_PLAN.md)): U55 RP2040 QFN-56, U56 W25Q16JV,
U57 MCP23017 at 0x20, 12 MHz ABM8 crystal, USB P2 via 27 Ω. The values are
GPIO numbers, not QFN pins. **They are reconciled with the schematic but the
firmware has not been run on hardware.**

| GPIO | Signal / net | Notes |
|---|---|---|
| 0/1 | RP_UART0_TX/RX | target UART0 via TARGET_UART |
| 2/3 | RP_SWCLK/RP_SWDIO | CMSIS-DAP target SWD |
| 4/5 | ISO_I2C_SDA/SCL | I2C0: U57 MCP23017 + isolated INA226 |
| 6 | SWDIO_OE_FWD | SWDIO forward output-enable (TXU0101 U60; active high, 10k pulldown) |
| 7 | RP_nRESET | target reset |
| 8/9 | RP_UART1_TX/RX | second TTL UART via TARGET_UART |
| 10–15 | LCD_SCK/MOSI/BL/CS/DC/RST | SPI1 + backlight PWM |
| 16 | BUZZER_CTRL | PWM0A |
| 17/18/19 | TARGET_EN/EXT_EN/EXT_RANGE_LOW | active high; power-stage 10k pulldowns |
| 20/21/22 | VTREF_SENSE/SOURCE_INT/SOURCE_EXT | sense inputs |
| 23–26 | EXP_GPIO0–3 | J14 expansion |
| 27/28 | MCP_INT_A/MCP_INT_B | U57 INTA/INTB, 10k pull-ups |
| 29 | SWDIO_OE_REV | SWDIO reverse output-enable (TXU0101 U61; active high, 10k pulldown) |

MCP23017 mapping: GPA0–4 = `KEY_PWR/RST/MENU/BOOT/AUTO`, GPA5 = `IN_C1`,
GPA6 = `CTRL_BOOT0`, GPA7 = `CTRL_BOOT1` (both output-only pins), GPB0–3 =
`CTRL_GPIO0–3` (J12), GPB4–6 = `IN_C2–4`, GPB7 = `CTRL_PWR_EN` (output-only).
U57 NC11/NC14 remain NC. Own SWD uses U55 pins 25/24 → J17; U55 USB pins
47/46 → 27 Ω → `RP_USB_DP/DM` → GL852G P2. U55 GPIO6/GPIO29 are
`SWDIO_OE_FWD/REV`; all 30 GPIOs are allocated. Target SWO goes to FT4232H
CH B RXD through the TARGET_IO SWD level translator and is not an RP2040
input. The TARGET_CTRL page uses the three MCP23017 spare outputs (via
TXU0304PW U68) for J12 BOOT0/BOOT1/PWR_EN and GPB0–3 (via TXU0104 U69) for
J12 GPIO0–3; J12 GPIO inputs, PWR_GOOD, J14 SPI/I²C and J15 TRIG are not
implemented in this revision.

Still **not wired** in firmware: `udb_board` (hal_pico.c drives the I²C devices
directly), target SWD/UART interfaces (TARGET_IO JTAG/SWD and TARGET_UART TX/RX
level shifters are placed, but no target SWD/UART backend is implemented), the
full J12/J14 control semantics (TARGET_CTRL is placed with BOOT/PWR/GPIO
outputs only; PWR_GOOD, J14 SPI/I²C and J15 TRIG are absent), MCP23017
interrupt use, CMSIS-DAP, PWR_EN control and the target voltage/current-limit
power stage. The pin map is recorded so those backends can use the same macros.

---

## I2C drivers and HAL integration

The I2C driver groundwork adds register-level, host-testable drivers for three
devices on the UDB-1 control I²C bus (INA226, INA228, MCP23017) and a
caller-configured board composition layer (`udb_board`) over them.

**MCP23017 U57 is now wired** (2026-12-31): `hal_pico.c` owns I2C0 on GPIO4/5
at 100kHz with a 5ms per-transaction timeout and initializes U57 at 0x20
lazily. Port A GPA0–4 are key inputs with internal pull-ups, GPA5 is IN_C1,
GPA6/GPA7 are BOOT0/BOOT1 outputs; port B GPB0–3 are J12 ctrl outputs,
GPB4–6 are IN_C2–4 inputs, GPB7 is PWR_EN. BOOT0/BOOT1/PWR_EN are driven low at
init; ctrl GPIO config/write/read go through `udb_mcp23017` and preserve the
other latch bits. Keys/IN_C are consumed by `selftest` and the local UI (Keys
page and key actions); there is no dedicated live key-event stream in the
JSONL protocol.

**Target-control boot straps and nRESET are now wired** (2026-12-31):
`boot.set` reads the U57 port A output latch, updates GPA6 (BOOT0)/GPA7
(BOOT1), and writes it back, preserving the other bits; U68 TXU0304 translates
to `VTREF_CTRL`. `reset.pulse` drives GPIO7 high for the requested 1–5000 ms
(pumping telemetry) and then low; Q52/Q53 are open-drain gates, so low means
released and the pulse reaches both the J12 and SWD nRESET nets. Two
deviations are intentional and documented: the TARGET_CTRL page has no
VTREF_CTRL sense, so the commands are not gated with `E_STATE` (outputs are
power-off isolated through the TXU and target-side pull-ups); and BOOT0/BOOT1
default low rather than high-Z because U68's OE is tied to +3V3. J12 PWR_EN
(GPB7) is still driven low at init only; no protocol command controls it.

**Local buzzer is now wired** (2026-12-31): `buzzer.beep` starts PWM0A on
GPIO16 with an 8-bit wrap and 50% duty at the requested 2000–4000 Hz (default
2700 Hz). The UI page's Q21 is a low-side N-MOS switch, so the square wave
drives BZ1 directly; `pico_buzzer_stop()` sets the channel level to 0, disables
the slice and returns GPIO16 to SIO low. The command is non-blocking: the core
records `buzzer_off_ms = now + ms`, and `udb_core_tick()` (plus `info` and
blocking-command `core_wait()` loops) stops it when due. `info.buzzer` reports
`{active,hz,remaining_ms}`. There is no mute setting yet. No hardware
validation has been performed.

**Partial selftest is now implemented** (2026-12-31): `selftest` defaults to
`scope:"quick"`, which reads all four `ctrl` channels (`mcp23017` item) and
all four `exp` channels (`gpio_exp` item), reads U57 keys GPA0–4 and
`IN_C1–4` into a `keys` item (`pressed_mask`, `in_c_mask`), then reports
`ok`, `source` and `vtref`. The key mask is active-low-derived (bit set =
pressed); `IN_C1` is GPA5 and `IN_C2–4` are GPB4–6 raw comparator levels.
`scope:"full"` additionally samples PD U33, target U11, external high
U12 and external low U13 into `ina_pd`/`ina_target`/`ina_ext_high`/
`ina_ext_low` items, and performs a 20 ms 2700 Hz buzzer chirp (`buzzer`
item). A failed read/measure/start makes that item and the overall `ok`
false; measurement items carry `{mv,ma,mw}`. The full test does not change
target/ext output state and leaves the buzzer off. SPI/I²C loopback,
eFuse/voltage-select, SWO loopback and other v0.5 selftest items are not
implemented yet. Full scope reads the INA paths directly, so an item can fail
when its rail is unpowered or the monitor pages are not placed; `ina_ext_low`
uses the 50 mA range and may fail while external current is above 50 mA. No
hardware validation has been performed.

**Software overcurrent faults are now implemented** (2026-12-31): while the
target or external output is on, `udb_core_tick()` samples the active channel
at most every 100 ms (HIGH range for ext); `measure.read` and telemetry
samples are also checked. Target trips when measured current is above
`ilim_ma`; ext trips at `>= 5000 mA` (the simulator/mock clamp and the current
high-range limit). A trip calls the corresponding HAL off, clears the logical
output, latches `E_OVERCURRENT`, and queues `fault` followed by `power.state`.
While latched, `power.target.on/cycle` or `power.ext.on/cycle` return
`E_STATE`, and `info.target`/`info.ext` include `fault:{code,latched}`.
`fault.clear` clears latched faults once the outputs are off and stops any
buzzer beep, returning `{cleared,faults:[]}`; it does not probe a load while
the output is off. This is a slow software fallback for the unplaced
eFuse/PTC: target currents above the 3 A measurement ceiling make the sample
unavailable rather than trip, ext currents above the 5 A ceiling similarly
fail the measurement, and hardware eFuse/PD/DFP faults are still absent. No
hardware validation has been performed.

**Local TFT UI model, font, ST7789 transport and dashboard task are now wired**
(2026-12-31):
`ui.h`/`ui.c` define `ui_state_t`, `ui_screen_t`, `ui_capture_state()`,
`ui_format_screen()` and `ui_text_draw_row()`. The dashboard is 320×240
landscape: two 16-pixel header rows at 2× (26 characters), then 26 body rows
at 1× starting at y=32 (53 characters, 8 px each). The body shows source/VTREF,
target/ext status and measurements, PD input, key/IN_C masks, boot straps,
telemetry, buzzer, latched faults, serial and page name. Six pages are
formatted: Dashboard, Power (path status/config/faults/sample validity),
Measure (latest PD/target/ext snapshots, ext range mode, faults), Keys (raw
key/IN_C/boot/telemetry/buzzer/fault view), About (firmware/protocol/
hardware/flash/display/I2C/UI/serial) and Settings (backlight %, refresh/key
polling and UI info); each footer
shows `PAGE ... (MENU=NEXT)`. `ui_capture_state()`
reads PD always and target/ext only while on; it never changes outputs. Text
rendering uses the classic 5×7 font (ASCII 0x20–0x7E, six-column cells, one
blank row) and clips to the supplied RGB565 buffer. `ui_st7789.c` resets and
initializes the 240×320 panel for 320×240 landscape (MADCTL 0x60, COLMOD 0x55,
INVON, normal mode, display on) over SPI1 at 40 MHz on GPIO10/11/13/14/15,
clears GRAM, configures GPIO12 as a 20 kHz PWM backlight (0–100%), and streams 320×16 RGB565 row
bands (the only framebuffer is a 10 KiB row buffer). `ui_app.c` is called from
the idle main loop: it refreshes at most every 250 ms, redraws only changed
rows, colors fault text red, and pauses while a blocking core command runs.
All five keys are polled every 50 ms with a two-sample debounce and a
rising-edge check. MENU cycles Dashboard -> Power -> Measure -> Keys -> About -> Settings
and cancels any pending prompt. PWR and RST require two presses: the first
arms a yellow `CONFIRM: PRESS PWR/RST AGAIN ... (Ns)` line for 3 s, and a
matching second press within the window executes. A different gated key
replaces the prompt; AUTO and BOOT cancel it and run immediately. After every
action (including Settings backlight steps) a green `LAST: ...` line is shown
for 3 s, or a red `LAST: ACTION FAILED (E_STATE|E_SAFETY|E_HW)` line when the
shared core rejects or fails the action; `udb_core_ui_action_ex()` supplies
the error code. PWR toggles the target output through the same
SOURCE/VTREF/fault interlocks as `power.target.on/off`; RST asserts the shared
nRESET gate for 20 ms; AUTO toggles external range mode between auto and high,
or cycles the backlight 25/50/75/100% while the Settings page is showing; BOOT
toggles BOOT0 only (use RST separately to reset the target). PWR/AUTO queue and
flush `power.state` events immediately; failed actions leave state unchanged.
There is no tearing control. The single SPI
bus/refresh can add tens of milliseconds of main-loop latency on a full redraw.
Panel init/orientation/inversion/SPI timing are unvalidated on hardware. Host
tests cover formatting, pages/navigation, glyph pixels, scaling/fallback/
clipping, fake-HAL state capture, the confirmation state machine and the
`ui_app` key/timeout/render flow through a fake display; core key actions are
also exercised via `@uiaction`; the font table attribution/license is in
[NOTICE.md](../NOTICE.md).

**U33 INA226 PD/input measurement is now wired** (2026-12-31): the same I2C0
bus initializes U33 at 0x41 with `udb_ina226_default_config(10 mΩ, 5000 mA)`
(AVG_16, 1.1ms conversions), waits 40ms for the first conversion, and maps bus
voltage/current/power to `udb_channel_t PD` with `UDB_RANGE_HIGH`. Reverse
current or current above 5000mA is rejected; a read error clears readiness for
lazy re-probe.

**Target and external measurement routes are now wired with provisional
identities** (2026-12-31): TARGET_POWER/EXT_POWER pages are still missing, so
the firmware uses the frozen baseline values — target INA226 U11 at 0x40
(10 mΩ, 3000 mA max), external high-range INA228 U12 at 0x44 (10 mΩ, 5000 mA)
and external low-range INA228 U13 at 0x45 (1 Ω, 50 mA). `pico_measure()` picks
U12/U13 from the core's requested range, reports that range in the sample, and
rejects negative or over-maximum current. All three devices are probed only on
first use (not at boot), wait 40ms for one AVG_16 conversion, and are re-probed
after a read error. If the parts are absent or unpowered, target/ext
`measure.read` returns `E_HW` and those telemetry channels stay `null`.
`udb_board` is still not wired. No hardware validation has been performed.

### Files and layering

- `src/udb_i2c.{h,c}` — transport-agnostic bus vtable (`write`/`read`) and
  8/16/24/40-bit register helpers. No Pico SDK dependency.
- `src/udb_ina226.{h,c}` — TI INA226 config/calibration, bus/shunt voltage,
  current, power and ID reads. No Pico SDK dependency.
- `src/udb_ina228.{h,c}` — TI INA228 config/calibration, 20-bit bus/shunt
  voltage, current, power, die temperature, energy, charge and ID reads. No
  Pico SDK dependency.
- `src/udb_mcp23017.{h,c}` — MCP23017 init, direction, pull-ups, output latches,
  latch readback and GPIO/input reads for ports A/B. No Pico SDK dependency.
- `src/udb_board.{h,c}` — caller-configured composition layer: per-role init
  status/optional policy, HAL-shaped measurement (target/pd/ext high/low) and
  ctrl GPIO semantics over the MCP23017. No Pico SDK dependency.
- `tests/fake_i2c.{h,c}` — deterministic fake I²C bus + device models + fault
  injection (host tests only).
- `tests/driver_tests.c` — 83 C unit tests, TAP-style output, `--list` and
  `--run <name>` modes.
- `tests/test_drivers.py` — `unittest` wrapper that runs each C case as its own
  test so driver coverage appears in the normal `make test` report.

All driver and board sources are part of the Pico SDK firmware target, so they
are cross-compiled with `-Wall -Wextra -Werror`. `hal_pico.c` now calls
`udb_mcp23017.c`, `udb_ina226.c` and `udb_ina228.c`; only `udb_board.c` is not
referenced and is dropped by the linker.

### I2C bus abstraction (`udb_i2c.h`)

```c
typedef struct udb_i2c_bus {
    void *ctx;
    int (*write)(void *ctx, uint8_t addr7, const uint8_t *data, size_t len);
    int (*read)(void *ctx, uint8_t addr7, uint8_t *data, size_t len);
} udb_i2c_bus_t;
```

- `addr7` is a 7-bit address. Each callback performs one START..STOP
  transaction and returns `0`, or a negative status:
  `UDB_I2C_ERR_ARG` (-1), `UDB_I2C_ERR_NACK` (-2), `UDB_I2C_ERR_TIMEOUT` (-3),
  `UDB_I2C_ERR_BUS` (-4). Any other non-zero return from a backend is
  normalised to `UDB_I2C_ERR_BUS` by the helpers.
- `udb_i2c_write_reg(bus, addr7, reg, data, len)` sends the register pointer
  followed by 1..`UDB_I2C_REG_WRITE_MAX` (16) data bytes in one transaction.
- `udb_i2c_read_reg(bus, addr7, reg, data, len)` writes the register pointer
  and then performs a **separate** read transaction (STOP + START, no repeated
  START). The INA226, INA228 and MCP23017 all accept this sequence. A later
  RP2040 backend may combine it into a repeated-start transfer if desired.
- `udb_i2c_write_reg16` / `udb_i2c_read_reg16` are big-endian 16-bit
  convenience wrappers. `udb_i2c_write_reg24` / `read_reg24` and
  `write_reg40` / `read_reg40` do the same for the INA228's 24-bit and 40-bit
  registers. Existing 16-bit APIs and tests are unchanged.
- `tests/fake_i2c.c` implements the three register models; see
  [Fake I2C bus and test coverage](#fake-i2c-bus-and-test-coverage).

The abstraction intentionally has no pins, bus instance, clock, locking, or
timeout policy. A future RP2040 backend owns those choices.

### INA226 (`udb_ina226.h`)

Address range 0x40–0x4F. Register map (16-bit registers, big-endian):
`0x00` CONFIG, `0x01` SHUNT (`signed`, 2.5 µV/LSB), `0x02` BUS (unsigned,
1.25 mV/LSB), `0x03` POWER (unsigned, 25 × Current_LSB), `0x04` CURRENT
(`signed`), `0x05` CALIBRATION, `0xFE` manufacturer ID (0x5449), `0xFF` die ID
(0x2260 / 0x2261; revision in bits 3:0).

**Init sequence** (`udb_ina226_init`):

1. Validate arguments and configuration *before* any bus transaction.
2. Read manufacturer ID and die ID; require manufacturer `0x5449` and
   `(die_id & 0xFFF0) == 0x2260` (the revision nibble is masked; TI documents
   die IDs `0x2260` and `0x2261`). A wrong device ID
   is rejected **before any register write**, so a wrong address cannot
   reconfigure an unrelated device.
3. Write CONFIG, then CALIBRATION.

There is no software reset; init assumes a powered INA226 in its power-on
state. It does **not** wait for the first conversion: the caller must allow at
least `averaging × (bus conversion time + shunt conversion time)` before
expecting valid data (default 16 × (1.1 ms + 1.1 ms) ≈ 35.2 ms).

**Configuration** (`udb_ina226_config_t`): `shunt_uohm`, `max_current_ma`,
`averaging` (`AVG_1..AVG_1024`), `bus_conversion_time` / `shunt_conversion_time`
(`140 µs..8244 µs`), and `mode` (power-down / triggered / continuous variants).
The defaults from `udb_ina226_default_config()` are `AVG_16`, 1.1 ms for both
conversions, continuous shunt+bus measurement → CONFIG = `0x4527`. The config
word is `0x4000 | avg<<9 | bus_conv<<6 | shunt_conv<<3 | mode` (the reserved
POR pattern bit 14 is kept set, matching the datasheet/Linux default).

**Calibration** (datasheet equations 1/2, `0.00512` fixed scaling):

```text
Current_LSB[uA] = smallest whole µA value such that:
    max_current_ma * 1000 / LSB <= 32767       (signed 15-bit current register)
    and CAL <= 65535
CAL = round(5,120,000,000 / (Current_LSB[uA] * shunt_uohm))
```

Validation limits: `shunt_uohm` 1..10,000,000 (1 µΩ..10 Ω), `max_current_ma`
1..100,000, and `max_current_ma * shunt_uohm <= 81,920,000 nV` (the ±81.92 mV
shunt full scale). Out-of-range or unrepresentable configurations return
`UDB_INA226_ERR_RANGE` without touching the bus.

Examples verified by the C tests:

| shunt / max current | Current_LSB | CAL | CONFIG |
|---|---|---|---|
| 10 mΩ / 3 A (target baseline) | 92 µA | 5565 (0x15BD) | 0x4527 |
| 10 mΩ / 5 A | 153 µA | 3346 (0x0D12) | 0x4527 |
| 10 mΩ / 8192 mA (exact full scale) | 251 µA | 2040 (0x07F8) | 0x4527 |
| 1 µΩ / 1 A (CAL-clamped) | 78126 µA | 65535 (0xFFFF) | 0x4527 |

`dev.current_lsb_ua`, `dev.calibration` and `dev.config` expose the chosen
values. Reads:

| Function | Register | Conversion | Sign / rounding |
|---|---|---|---|
| `udb_ina226_read_bus_voltage_mv` | 0x02 | 1.25 mV/LSB | unsigned; nearest mV |
| `udb_ina226_read_shunt_voltage_uv` | 0x01 | 2.5 µV/LSB | signed two's complement; nearest µV, half away from zero |
| `udb_ina226_read_current_ma` | 0x04 | × `current_lsb_ua` | signed two's complement; nearest mA, half away from zero |
| `udb_ina226_read_power_mw` | 0x03 | × 25 × `current_lsb_ua` | **unsigned** per datasheet; nearest mW |
| `udb_ina226_read_manufacturer_id` / `_device_id` | 0xFE / 0xFF | raw 16-bit | — |

The power register is unsigned, so reverse current is not sign-extended into
power; current and shunt voltage are returned as negative values.

**Errors:** `UDB_INA226_OK`, `_ERR_ARG` (NULL/bad address/bad enum), `_ERR_NACK`
(device/pointer/data NACK), `_ERR_I2C` (timeout or other bus error), `_ERR_RANGE`
(config/value out of range), `_ERR_ID` (wrong manufacturer/die ID). Bus NACKs
map to `_ERR_NACK`; timeouts and other bus errors map to `_ERR_I2C`. On any init
failure `dev->initialized` is false. A failure after CONFIG was written (e.g.
CALIBRATION NACK) can leave the chip partly configured; retrying init is safe.

### INA228 (`udb_ina228.h`)

Datasheet: **TI INA228, SLYS021A (revised May 2022)** — <https://www.ti.com/lit/ds/symlink/ina228.pdf>. Address range 0x40–0x4F.
It drives the UDB-1 external-supply monitors (high range 10 mΩ, low range 1 Ω);
`hal_pico.c` wires it for U12/U13 at provisional addresses 0x44/0x45 (the
EXT_POWER page is not placed yet).

Register map (all registers big-endian on the wire; widths differ):

| Addr | Register | Width | Meaning / scaling |
|---|---|---|---|
| 0x00 | CONFIG | 16 | RST(15), RSTACC(14), CONVDLY(13:6), TEMPCOMP(5), ADCRANGE(4) |
| 0x01 | ADC_CONFIG | 16 | MODE(15:12), VBUSCT(11:9), VSHCT(8:6), VTCT(5:3), AVG(2:0); reset 0xFB68 |
| 0x02 | SHUNT_CAL | 16 | bit15 reserved; bits14:0 SHUNT_CAL; reset 0x1000 |
| 0x03 | SHUNT_TEMPCO | 16 | not written by this driver |
| 0x04 | VSHUNT | 24 | bits23:4 = signed 20-bit; 312.5 nV/LSB (range 0) / 78.125 nV/LSB (range 1) |
| 0x05 | VBUS | 24 | bits23:4 = 20-bit; 195.3125 µV/LSB |
| 0x06 | DIETEMP | 16 | signed; 7.8125 m°C/LSB |
| 0x07 | CURRENT | 24 | bits23:4 = signed 20-bit; × CURRENT_LSB (Equation 4) |
| 0x08 | POWER | 24 | unsigned, full 24-bit; 3.2 × CURRENT_LSB (Equation 5) |
| 0x09 | ENERGY | 40 | unsigned accumulator; 16 × 3.2 × CURRENT_LSB (Equation 6) |
| 0x0A | CHARGE | 40 | signed two's-complement accumulator; CURRENT_LSB (Equation 7) |
| 0x3E | MANUFACTURER_ID | 16 | 0x5449 |
| 0x3F | DEVICE_ID | 16 | DIEID(15:4)=0x228, REV_ID(3:0); reset 0x2281 |

**20-bit alignment:** VSHUNT, VBUS and CURRENT hold the 20-bit ADC/calculation
result left-justified in a 24-bit register (bits 23:4); bits 3:0 are reserved
and zero. The driver reads 3 bytes, shifts right by 4 and sign-extends the
20-bit fields for VSHUNT and CURRENT. POWER is a full 24-bit unsigned result
(not left-justified); ENERGY and CHARGE are 40-bit accumulators.

**ID verification:** datasheet SLYS021A gives `DEVICE_ID` reset value 0x2281
(DIEID 0x228, REV_ID 1): the device ID base is 0x2280 with the revision in bits
3:0. The driver checks `(id & 0xFFF0) == 0x2280`, so both 0x2280 and 0x2281 are
accepted; manufacturer must be 0x5449. IDs are read **before any write**, so a
wrong address cannot reconfigure another device.

**Init sequence** (`udb_ina228_init`): validate arguments/config (no bus
traffic on error) → read/verify IDs → write CONFIG → write ADC_CONFIG → write
SHUNT_CAL (datasheet §8.2.2 ordering). No soft reset, no accumulator reset and
no conversion-ready polling: init assumes a powered device and returns
immediately. Callers must wait at least `AVG × sum(active conversion times)`
before the first valid result; the default is 16 × 2 × 1.052 ms ≈ 33.664 ms for
continuous shunt+bus.

**Configuration** (`udb_ina228_config_t`): `shunt_uohm`, `max_current_ma`,
`adc_range` (`UDB_INA228_ADC_RANGE_163_84MV` = ADCRANGE 0 / ±163.84 mV, or
`UDB_INA228_ADC_RANGE_40_96MV` = ADCRANGE 1 / ±40.96 mV), `averaging`
(1..1024), `bus_conversion_time` / `shunt_conversion_time` /
`temp_conversion_time` (50 µs..4120 µs) and `mode` (shutdown, triggered, or
continuous variants; 0x0..0xF).

Defaults from `udb_ina228_default_config()`: range 0, `AVG_16`, 1052 µs for all
three conversion fields, continuous shunt+bus mode (0xB) → **ADC_CONFIG =
0xBB6A**. CONFIG gets only the ADCRANGE bit (0x0000 or 0x0010); RST, RSTACC,
CONVDLY and TEMPCOMP stay 0. Power-on ADC_CONFIG is 0xFB68 (continuous all,
1052 µs, AVG 1), shown here only for context.

**Calibration** (datasheet Equations 2 and 3):

```text
CURRENT_LSB[A] = Maximum Expected Current / 2^19
SHUNT_CAL = 13107.2e6 × CURRENT_LSB[A] × R_SHUNT[Ω]
          = 131072 × CURRENT_LSB[µA] × R_SHUNT[µΩ] / 10^7
SHUNT_CAL register value = SHUNT_CAL × 4 when ADCRANGE = 1
```

The driver keeps integer arithmetic deterministic: `CURRENT_LSB` is the
smallest **whole-µA** value such that the expected maximum current fits the
signed 20-bit CURRENT register (≤ 524287), and the rounded base `SHUNT_CAL` is
at least 1. If the base rounds to zero for very small shunts, the LSB is raised
until it is 1. SHUNT_CAL is a **15-bit field** (≤ 32767); if the resulting value
(×4 for ADCRANGE=1) exceeds 32767, init returns `UDB_INA228_ERR_RANGE`. This
means configurations that would need a sub-µA LSB are rejected — notably a 1 Ω
shunt in ADCRANGE=1 (base 13107 × 4 = 52428). The UDB-1 external monitors can
use ADCRANGE=0 for both 10 mΩ/5 A and 1 Ω/50 mA.

Validation: `shunt_uohm` 1..10,000,000, `max_current_ma` 1..100,000, and
`max_current_ma × shunt_uohm` ≤ 163,840,000 nV (±163.84 mV) for ADCRANGE=0 or
≤ 40,960,000 nV (±40.96 mV) for ADCRANGE=1; bad enums → `ERR_ARG`.

Examples verified by the C tests:

| Shunt / max current | Range | Current_LSB | SHUNT_CAL |
|---|---|---|---|
| 10 mΩ / 5 A (ext high baseline) | 0 | 10 µA | 1311 (0x051F) |
| 10 mΩ / 3 A | 0 | 6 µA | 786 (0x0312) |
| 1 Ω / 50 mA (ext low baseline) | 0 | 1 µA | 13107 (0x3333) |
| 10 mΩ / 4 A | 1 | 8 µA | 4196 (0x1064; base 1049 × 4) |
| 1 µΩ / 1 A (CAL floor) | 0 | 39 µA | 1 (0x0001) |
| 1 Ω / 40 mA | 1 | 1 µA | **rejected** (base 13107 × 4 > 32767) |

Reads (all values are returned as integers with documented rounding):

| Function | Register | Scaling | Sign / rounding |
|---|---|---|---|
| `udb_ina228_read_bus_voltage_mv` | 0x05 | 195.3125 µV/LSB | unsigned; nearest mV (rounded) |
| `udb_ina228_read_shunt_voltage_uv` | 0x04 | range 0: 312.5 nV/LSB; range 1: 78.125 nV/LSB | signed 20-bit; nearest µV, half away from zero |
| `udb_ina228_read_current_ma` | 0x07 | × `current_lsb_ua` | signed 20-bit; nearest mA, half away from zero |
| `udb_ina228_read_power_mw` | 0x08 | × 3.2 × `current_lsb_ua` | unsigned 24-bit; nearest mW |
| `udb_ina228_read_die_temperature_mc` | 0x06 | 7.8125 m°C/LSB | signed 16-bit; nearest m°C, half away from zero |
| `udb_ina228_read_energy_uj` | 0x09 | × 51.2 × `current_lsb_ua` µJ (16 × 3.2 × LSB) | unsigned 40-bit; nearest µJ |
| `udb_ina228_read_charge_uc` | 0x0A | × `current_lsb_ua` µC | signed 40-bit; exact |
| `udb_ina228_read_manufacturer_id` / `_device_id` | 0x3E / 0x3F | raw 16-bit | — |

The driver exposes `dev.current_lsb_ua`, `dev.shunt_cal`, `dev.adc_config`,
`dev.config`, `dev.adc_range`, `dev.shunt_uohm` and `dev.max_current_ma`.
ENERGY/CHARGE accumulate only in continuous mode (triggered modes leave them
invalid per datasheet §7.3.2), roll over on overflow and are **not** reset by
this driver. Reading them does not clear them. In continuous mode the driver
does not stop conversions.

**Errors:** `UDB_INA228_OK`, `_ERR_ARG` (NULL/bad address/bad enum), `_ERR_NACK`
(device/pointer/data NACK), `_ERR_I2C` (timeout/other bus error), `_ERR_RANGE`
(config/value out of range), `_ERR_ID` (wrong manufacturer/device ID). Bus NACKs
→ `_ERR_NACK`; timeouts/other bus errors → `_ERR_I2C`; config errors are
detected before any bus transaction; ID errors before any write. On any init
failure `dev->initialized` is false; a failure after CONFIG/ADC_CONFIG were
written can leave the device partially configured, and retrying init is safe.

**Not implemented for INA228 yet:** soft reset, RSTACC accumulator clear,
CONVDLY, TEMPCOMP/SHUNT_TEMPCO compensation, DIAG_ALRT/threshold registers,
alert handling, conversion-ready polling, triggered-mode sequencing, and a
sub-µA CURRENT_LSB mode. Register data is read as big-endian; 24/40-bit helpers
are covered by host tests only (no hardware run).

### MCP23017 (`udb_mcp23017.h`)

Address range 0x20–0x27. The driver uses the power-on default banking:
**BANK=0** (interleaved A/B register pairs, 8-bit register addresses) and
**SEQOP=0** (sequential operation enabled), so A/B register pairs are written
in one transaction. `init()` assumes the expander is in its power-on BANK=0
state and writes `IOCON=0x00`; a device previously switched to BANK=1 would need
a power cycle or a bank-aware re-init (not implemented).

**Init sequence** (`udb_mcp23017_init`):

| Step | Transaction | Purpose |
|---|---|---|
| 1 | `IOCON (0x0A) = 0x00` | BANK=0, SEQOP=0 sequential on, alerts/polarity defaults |
| 2 | `IODIR A/B (0x00) = 0xFF, 0xFF` | all pins inputs / high-Z first (safe against stale outputs) |
| 3 | `GPPU A/B (0x0C) = 0x00, 0x00` | internal pull-ups off |
| 4 | `OLAT A/B (0x14) = 0x00, 0x00` | latches low |

Paired writes 2–4 use sequential addressing. The driver then operates on:

| API | Register | Notes |
|---|---|---|
| `udb_mcp23017_set_direction(dev, port, input_mask)` | IODIR A/B (0x00/0x01) | bit=1 input/high-Z, bit=0 output; writes **only** IODIR |
| `udb_mcp23017_set_pullups(dev, port, pullup_mask)` | GPPU A/B (0x0C/0x0D) | bit=1 enables the internal pull-up |
| `udb_mcp23017_write_latch(dev, port, value)` | OLAT A/B (0x14/0x15) | output latch write; does not alter direction/pull-ups |
| `udb_mcp23017_read_latch(dev, port, &value)` | OLAT A/B | reads the latch back |
| `udb_mcp23017_read_gpio(dev, port, &value)` | GPIO A/B (0x12/0x13) | pin levels: inputs read the external level (or 1 with pull-up if floating); outputs read the driven latch |
| `udb_mcp23017_read_input(dev, port, &value)` | GPIO A/B | alias of `read_gpio` for input-reading call sites; the MCP23017 has no separate input register |

**Latch preservation:** direction changes write only IODIR and never OLAT. A
latch value therefore survives output → input → output transitions, and
preloading a latch while the port is an input is safe (pins stay high-Z until
the direction is switched). The tests verify this for both ports. There is no
INTCAP/interrupt support and no BANK=1 support.

**Errors:** `UDB_MCP23017_OK`, `_ERR_ARG` (NULL/bad address/bad port), `_ERR_NACK`,
`_ERR_I2C` (timeout/other bus error). NACK maps to `_ERR_NACK`; other bus errors
map to `_ERR_I2C`; init failures leave `initialized=false`.

### Board composition layer (`udb_board.h`)

`udb_board` composes the drivers above into a caller-configured board image with
HAL-facing measurement and ctrl-GPIO semantics. It is host-tested against the
fake I2C bus and is **not wired into `hal_pico.c`**. It hardcodes no addresses,
pins, shunts or ranges; every value comes from `udb_board_config_t`.

**Configuration** (`udb_board_config_t`):

| Field | Meaning |
|---|---|
| `i2c` | caller-supplied `udb_i2c_bus_t` (required) |
| `target` | INA226 spec `{addr7, shunt_uohm, max_current_ma}` for `UDB_CHANNEL_TARGET` |
| `input` | INA226 spec for `UDB_CHANNEL_PD` (the input/PD monitor) |
| `ext_high` | INA228 spec `{addr7, shunt_uohm, max_current_ma, adc_range}` for `UDB_RANGE_HIGH` |
| `ext_low` | INA228 spec for `UDB_RANGE_LOW` |
| `ctrl_addr7` | MCP23017 7-bit address |
| `ctrl_port` | MCP23017 port A/B whose low nibble carries ctrl GPIO0..3 |
| `optional_mask` | `UDB_BOARD_OPTIONAL_*` bits; 0 means all five roles required |

The board initializes each role with the driver defaults (INA226 `AVG_16`,
1.1 ms, continuous shunt+bus; INA228 `AVG_16`, 1052 µs, continuous shunt+bus)
using the caller's shunt/max-current and, for INA228, `adc_range`. Per-role
averaging/conversion overrides are not exposed yet (use the drivers directly
if needed). There are no hardcoded board values in `udb_board.c`.

**Init policy** (`udb_board_init`): validates `board`/`config`/bus callbacks,
`optional_mask` bits and `ctrl_port` before any bus traffic (ARG otherwise),
then attempts **all five roles** in order `target`, `input`, `ext_high`,
`ext_low`, `ctrl` even if one fails. Per-role status is recorded in
`board->dev_status[UDB_BOARD_ROLE_*]`; successful roles set bits in
`board->ready_mask`. Every role is required by default. If a required role
fails, init returns the first required failure in that role order and sets
`initialized=false`; the board is then unusable (measure/GPIO return `STATE`)
until a later successful init. If only optional roles fail, init returns `OK`
and sets `initialized=true`; operations needing a failed optional role return
`STATE` (for example ext LOW measurement or ctrl GPIO).

Board statuses: `OK`, `ARG` (bad argument/enum/config/address), `STATE` (board
not initialized, role unavailable, or GPIO write to an input), `NACK`, `I2C`
(timeout/other bus error), `RANGE`, `ID`. Driver error classes are translated
without loss; see `udb_board_status_t`.

**Measurement** (`udb_board_measure(board, channel, range, &sample)`):

| Channel | Source | `sample.range` |
|---|---|---|
| `UDB_CHANNEL_TARGET` | target INA226 | `HIGH` (range arg ignored, as in the HAL mock) |
| `UDB_CHANNEL_PD` | input INA226 | `HIGH` (range arg ignored) |
| `UDB_CHANNEL_EXT`, `UDB_RANGE_HIGH` | ext-high INA228 | `HIGH` |
| `UDB_CHANNEL_EXT`, `UDB_RANGE_LOW` | ext-low INA228 | `LOW` |

It reads bus voltage, signed current and power from the selected device and
fills `mv`/`ma`/`mw`/`range`. `*out` is written only after all reads and checks
succeed, so an error never publishes a partial sample. HAL sample fields are
unsigned: a **negative (reverse) current** is rejected with `RANGE` instead of
wrapping, and a current **above the selected role's configured
`max_current_ma`** is also `RANGE` (exactly the configured maximum is accepted).
Invalid channel, or an invalid range for EXT, returns `ARG`; driver read errors
map to the corresponding board status. `STATE` if the board is not initialized
or the selected role is unavailable.

**Ctrl GPIO** (`udb_board_ctrl_gpio_config/write/read`): channels 0..3 map to
bits 0..3 of the configured ctrl MCP23017 port; bits 4..7 remain inputs/latches
low. MCP23017 init leaves all pins high-Z inputs, pull-ups off, latches low.
The board shadows the low-nibble IODIR/OLAT:

- `config(channel, dir)`: `OUT` clears the IODIR bit, `IN` sets it; **only
  IODIR is written**, so the output latch is preserved across
  output→input→output.
- `write(channel, value)`: requires the channel to be configured as an output
  (`STATE` otherwise); updates the OLAT bit and preserves the other channels.
- `read(channel, &value)`: output channels read **OLAT**; input channels read
  **GPIO** pin levels (external drive; pull-ups are off by default).

Errors from the device propagate, and shadows are updated only after a
successful transaction. Channel outside 0..3, invalid direction, or NULL
arguments return `ARG`; an uninitialized board or unavailable ctrl role returns
`STATE`. The board owns this expander port: direct MCP23017 writes behind its
back can desync the shadows. Pull-up control is not exposed.

The 17 board unit tests cover: full init and derived calibration/config;
invalid config before bus traffic; first-required-error/ID propagation; required
ctrl failure and re-init recovery; optional ext-low and optional ctrl policies;
target/PD/ext-high/ext-low measurement values and address routing; INA228
ADCRANGE=1 board configuration; negative-current rejection; current above max
and exact-max boundaries; second/third-read failure with no partial sample;
NACK/timeout/bus error mapping; invalid channel/range/uninitialized state; ctrl
GPIO defaults/high-Z/write-requires-output; multi-channel latches and
direction-change preservation; OLAT-vs-GPIO read register selection; port B;
and ctrl error propagation with unchanged shadows.

The layer deliberately does **not** implement: HAL vtable glue or wiring; power
switch/enable, SOURCE, VTREF or discharge control (core/HAL concerns); range
auto-selection (the caller passes LOW/HIGH); voltage/temperature/energy/charge
in `udb_sample_t`; pull-up configuration; or per-role averaging/conversion
overrides. It has no hardware-run validation.

### Fake I2C bus and test coverage

`tests/fake_i2c.c` is a deterministic, allocation-free host fake with:

- a transaction log (address, direction, bytes) used to assert exact register
  sequences;
- a **raw 16-bit-register device** model (INA226-style pointer, big-endian
  words, pointer auto-increment per word; INA226 POR defaults);
- an **INA228 model** with mixed 16/24/40-bit registers, byte-addressable
  big-endian register widths (VSHUNT/VBUS/CURRENT/POWER 3 bytes;
  ENERGY/CHARGE 5 bytes; the rest 2 bytes), datasheet power-on defaults
  (`ADC_CONFIG=0xFB68`, `SHUNT_CAL=0x1000`, manufacturer 0x5449, die ID
  0x2281); tests set raw result registers and the driver applies the datasheet
  scaling;
- an **MCP23017 model** with IODIR/GPPU/OLAT/IOCON, computed GPIO pin reads
  (external input drive overrides pull-ups; outputs read the latch), GPIO writes
  updating OLAT, and per-port external pin stimulus;
- error injection: absent address, persistent read/write NACK, NACK on the Nth
  write/read attempt, or an arbitrary forced bus error (timeout/bus/non-status
  value normalisation).

The 83 C cases cover: I²C 8/16/24/40-bit helper argument validation, byte
order, max payload, NACK/timeout/bus-error mapping; INA226 default/custom
CONFIG encoding, calibration scaling and CAL-clamp/full-scale boundaries, ID
verification (including revision 1 and wrong IDs), ID/write/read NACK paths,
signed shunt and current rounding, unsigned power scaling, calibration-
dependent scaling and read error paths; INA228 default/custom ADC_CONFIG,
SHUNT_CAL scaling with ADCRANGE=1 ×4, CAL floor/15-bit ceiling and full-scale
boundaries, ID verification (0x2280/0x2281 reset, wrong manufacturer/die IDs),
ID/write/read NACK paths, 20-bit left-justified sign extension with reserved
low nibble set, signed shunt/current, unsigned power, temperature, energy and
charge scaling and boundary values, and read error paths; MCP23017 init
sequence, address bounds, bad arguments, write NACK paths, latch preservation
through direction changes, port A/B independence, pull-ups with external
drive, mixed-direction GPIO reads, exact register sequences, preloading latches
while inputs, and read/write error paths; plus 17 udb_board cases covering
all-device init and calibration, optional/required init policy and status
propagation, target/PD/ext-high/ext-low measurement and address routing,
negative/out-of-range current rejection, no-partial-sample read failures,
range-ignoring target/PD, ext ADC range 1, ctrl GPIO high-Z defaults, latches,
direction changes, OLAT-vs-GPIO reads, port A/B and GPIO error propagation.

Run them:

```bash
make -C firmware driver-test    # C suite: 83 cases, TAP output
make -C firmware ui-test        # C UI suite: 16 cases, TAP output
make -C firmware test           # driver-test + ui-test + Python unittest (63 protocol + 4 target-control + 4 buzzer + 5 selftest + 5 fault + 4 UI actions + 83 driver/board + 2 driver sanity + 16 UI + 2 UI sanity = 188)
```

`tests/test_drivers.py` queries `udb_driver_tests --list` and runs each case via
`--run <name>`; it fails with a clear message if the binary has not been built.
The board tests use the fake bus with five attached devices (two INA226, two
INA228, one MCP23017) and the provisional baseline addresses only in the test
configuration — never in `udb_board.c`. There are no hardware-run claims for
any of this.

Sanitizer audit (2026-12-31): `make -C firmware sanitize` (also available as
root `make sanitize`) builds the three host binaries into
`build-host-sanitize/` with `-fsanitize=address,undefined`, then runs the same
188-test suite against them via `UDB_HOST_BIN`/`UDB_DRIVER_TEST_BIN`/
`UDB_UI_TEST_BIN`. All 188 tests passed under Apple clang 21.0.0 with no
ASan/UBSan diagnostics; leak detection is disabled (`detect_leaks=0`) because
it is not supported on macOS. The sanitizer directory is git-ignored and
removed by `make -C firmware clean`.

### I2C driver integration notes

**MCP23017 ctrl GPIO, U33 PD and the provisional target/external channels are
wired.** `hal_pico.c` drives U57 over I2C0, reads U33 for `PD`, U11 for
`target`, and selects U12/U13 for `ext` by the core's requested range. The
target and external monitors are probed lazily and read only while their output
is on; they do not exist on placed schematic pages yet, so on a board without
those parts `measure.read` returns `E_HW` and those telemetry channels stay
`null`. The 63 protocol tests are unchanged; `udb_board` remains a host-tested
composition layer and the driver/board tests exercise it on the fake bus.

The design baseline and current schematic (2026-12-31) are:

| Device | Design-baseline role | 7-bit address / shunt |
|---|---|---|
| INA226 U33 | total input monitor at LTC4359 common output, I²C behind ISO1540 (**placed**, INPUT_TELEMETRY) | 0x41, 10 mΩ |
| INA226 U11 / INA228 U12/U13 | target output / external high-range / low-range monitors (**schematic pages not placed yet**; TARGET_POWER/EXT_POWER; firmware already probes these provisional values) | 0x40 / 0x44 / 0x45, 10 mΩ / 10 mΩ / 1 Ω — provisional |
| MCP23017 U57 | keys, IN_C1–4, J12 `ctrl` GPIO0–3 and BOOT0/BOOT1/PWR_EN outputs (**placed**, MCU + TARGET_CTRL pages) | 0x20, `ctrl_port = PORT_B` (GPB0–3); GPA6/GPA7/GPB7 = BOOT0/BOOT1/PWR_EN |

The MCU page fixes the control bus pins (I2C0 GPIO4/5), MCP23017 U57 address
0x20 and `ctrl_port = PORT_B`, and puts IN_C1–4 on GPA5/GPB4–6. These I2C0
pins, address and ctrl port are wired in `hal_pico.c` for the MCP23017 path;
GPA6/GPA7/GPB7 are BOOT0/BOOT1/PWR_EN outputs used by TARGET_CTRL. The INA226
U33 address is fixed by INPUT_TELEMETRY; target/external INA addresses and
shunts are still provisional and must be reconciled when TARGET_POWER and
EXT_POWER are placed. `hal_pico.c` drives the I²C devices directly rather than
through `udb_board`; the target voltage/current-limit power stage, physical
high-side switches/eFuse/PTC and PD/DFP power budgeting remain unwired.

Suggested follow-ups (after TARGET_POWER/EXT_POWER are placed):

1. Reconcile U11/U12/U13 addresses, shunts, max currents and ADC ranges with
   the final schematic/BOM; update `udb_pins.h`/`udb_board.*` constants and
   tests. Add bus recovery to the I2C0 backend if hardware bring-up needs it.
2. Optionally migrate `hal_pico.c` to `udb_board_init()`/
   `udb_board_measure()`/`udb_board_ctrl_gpio_*` once those values are frozen;
   the direct driver path currently compiled into the HAL covers the wired
   subset, and `udb_board` remains host-tested groundwork. Preserve
   input/high-Z defaults and latch bits; J14 `exp` GPIO stays direct RP2040
   GPIO.
3. Implement real target voltage selection and current-limit DAC/PWM in
   `target_set()`, plus physical high-side/eFuse/PTC handling and PD/DFP
   fault/power-budget logic. The core keeps its SOURCE, hysteresis and safety
   logic; the board layer does not switch power paths or choose the ext range.
4. Add board-level/hardware bring-up tests; re-run the host tests and Pico
   build after every change.

Not covered by this milestone: INA226/INA228 Mask/Enable and Alert registers,
soft reset, RSTACC accumulator clearing, conversion-ready polling, INA228
temperature compensation, MCP23017 interrupts/INTCAP, BANK=1, 16-bit port
helpers, bus recovery, per-role averaging/conversion overrides in the board
config, pull-up control via the board GPIO API, and any physical-layer/timing
validation. The drivers and board layer are host-tested against a fake bus
only.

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
`gpio.config/write/read`, `telemetry.start/stop`, `boot.set`, `reset.pulse`,
`buzzer.beep`, `selftest`, `fault.clear`.
Other commands listed in the
v0.5 report (`spi.*`, `i2c.*`, `trigger.*`, `macro.*`) return `E_UNKNOWN` for
now.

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
| boot straps at boot | `boot0=0`, `boot1=0` (driven low; not high-Z) |
| `boot.set` fields | both `boot0` and `boot1` required, integer `0`/`1` |
| `reset.pulse` time | `ms` `1..5000`, required and blocking; pumps telemetry |
| `buzzer.beep` time | `ms` `1..5000`, required; non-blocking |
| `buzzer.beep` tone | `hz` `2000..4000` optional, default **2700** |
| `selftest` scope | `"quick"` (default) or `"full"` |
| software fault check | every **100 ms** while target/ext is on, plus `measure.read`/telemetry samples |
| target overcurrent | trip when measured current **> `ilim_ma`** (up to the 3 A measurement ceiling) |
| ext overcurrent | trip when measured current **≥ 5000 mA** |
| parsing input | `gpio.config`: `{port:"ctrl"\|"exp", channel, dir:"in"\|"out"}`; `gpio.write`: `{port, channel, value}`; `gpio.read`: `{port?}` |

`power.state` event `data` fields: `source` (`off`/`int`/`ext`), `target_on`,
`target_mv`, `target_ilim_ma`, `ext_on`, `ext_range_mode`, `ext_range`.
`ts_ms` is a 32-bit monotonic millisecond count since boot (wraps after ~49.7
days; the core handles wrap for scheduling).

### Command reference

On success, `ok:true` and `result` is:

| Command | Args | `result` | Notes |
|---|---|---|---|
| `info` | — | `fw`, `protocol`, `hw`, `serial`, `source`, `target{mv,ilim_ma,on[,fault]}`, `boot{boot0,boot1}`, `buzzer{active,hz,remaining_ms}`, `ext{on,range_mode,range[,fault]}`, `telemetry{active,interval_ms,channels}`, `capabilities[]` | `source` comes from the mechanical switch; `boot` is the last successfully applied strap state; `buzzer` is the current non-blocking beep state; `fault:{code:"E_OVERCURRENT",latched:true}` appears on target/ext only while latched |
| `power.target.set` | `mv` required, `ilim_ma?` | `{mv, ilim_ma, on:false}` | Refused with `E_STATE` while target output is ON. Configuration only; allowed regardless of SOURCE. Emits `power.state`. |
| `power.target.on` | — (unknown args ignored) | `{mv, ilim_ma, on}` | Requires **SOURCE=INT** (`E_STATE`) and no latched target fault (`E_STATE`); refuses with `E_SAFETY` if external VTREF is present. Idempotent when already ON (no new event). Emits `power.state` on change. |
| `power.target.off` | — | `{mv, ilim_ma, on:false}` | Always allowed (also while ON); idempotent; emits `power.state` only if it was ON. Calls HAL off/discharge. |
| `power.target.cycle` | `off_ms?`, `settle_ms?` | `{mv, ilim_ma, on:true, off_ms, settle_ms}` | Requires SOURCE=INT and no latched target fault (`E_STATE`) and no VTREF (`E_SAFETY` checked before and after the off period). Off → wait → on at current `mv` → wait settle. `off_ms`/`settle_ms` are measured actuals. Emits off then on only for actual transitions. |
| `power.ext.on` | — | `{on, range, range_mode}` | Requires **SOURCE=EXT** (`E_STATE`) and no latched ext fault (`E_STATE`); idempotent when already ON; auto mode starts on HIGH. Emits `power.state`. |
| `power.ext.off` | — | `{on:false, range, range_mode}` | Always allowed; idempotent. |
| `power.ext.cycle` | `off_ms?` | `{on:true, range, range_mode, off_ms}` | Requires SOURCE=EXT and no latched ext fault (`E_STATE`); off → wait → on (auto resets HIGH). Emits transitions. |
| `power.ext.range.set` | `mode:"auto"\|"high"` | `{mode, range:"high"}` | `"low"`/other → `E_ARG`. Both modes select/remain HIGH immediately; auto then adapts. Emits `power.state` if mode/range changed. |
| `measure.read` | `channel`, `duration_ms`, `interval_ms?` | `{channel, samples, start_ms, end_ms, duration_ms, interval_ms, avg{mv,ma,mw}, min{...}, max{...}, last{...}}`; for `ext` also `range`, `range_mode`, `range_switches` | Blocking. See sampling rule below. HAL failure → `E_HW`. |
| `gpio.config` | `port`, `channel`, `dir` | `{port, channel, dir}` | Switching in→out drives the latch low before enabling the driver. Switching to in makes the pin high-Z. HAL failure → `E_HW`, state unchanged. |
| `gpio.write` | `port`, `channel`, `value` | `{port, channel, value}` | Requires configured output, else `E_STATE`. |
| `gpio.read` | `port?` | with port: `{port, values:[4 ints]}`; without: `{ports:{ctrl:[...], exp:[...]}}` | Outputs read back the pad/latch; inputs read the pin. |
| `telemetry.start` | `channels[]`, `interval_ms` | `{active:true, channels:[...], interval_ms}` | Restart/replace allowed while active (also resets the schedule). Response echoes requested channel order. No partial commit on invalid args. |
| `telemetry.stop` | — | `{active:false}` | Idempotent; also clears the stored subscription so `info` shows `active:false, interval_ms:0, channels:[]`. |
| `boot.set` | `boot0`, `boot1` (required, each `0`/`1`) | `{boot0, boot1}` | Drives U57 GPA6/GPA7 through U68 to J12.4/5. Defaults 0/0. No SOURCE/VTREF_CTRL gate (the TARGET_CTRL page has no VTREF_CTRL sense); safe because U68 is powered from VTREF_CTRL and power-off isolated. HAL failure → `E_HW`, shadow unchanged. |
| `reset.pulse` | `ms` (required `1..5000`) | `{ms}` | Blocking: asserts the shared J12+SWD open-drain nRESET gate for `ms` (pumping telemetry), then releases it. No VTREF_CTRL gate. HAL failure → `E_HW`. |
| `buzzer.beep` | `ms` (required `1..5000`), `hz?` (`2000..4000`, default `2700`) | `{ms, hz}` | Non-blocking local UI beep. Starts GPIO16 PWM0A; the core stops it after `ms` (serviced by `udb_core_tick()` and during blocking commands). A new beep restarts the timer/tone. HAL failure → `E_HW`, previous timer/state unchanged. |
| `selftest` | `scope?:"quick"\|"full"` (default `"quick"`) | `{scope, ok, source, vtref, items[]}`; items are `{"name","ok"}`, `keys` adds `pressed_mask`/`in_c_mask`, and full-scope INA items add `{mv,ma,mw}` | Partial check of the wired subset. Quick: `mcp23017` (ctrl GPIO read), `gpio_exp` (J14 read), `keys` (U57 keys/IN_C masks). Full adds `ina_pd`, `ina_target`, `ina_ext_high`, `ina_ext_low`, and a 20 ms 2700 Hz `buzzer` chirp. Any failed item makes `ok` false. Does not switch target/ext outputs. Unknown args ignored. |
| `fault.clear` | — (unknown args ignored) | `{cleared, faults:[]}` | Clears latched target/ext software faults when their outputs are off and stops any buzzer beep. `cleared` is true only if a latch was actually cleared. If a faulted output is somehow still on, returns `E_STATE`. Does not probe a load while off; a re-enabled overload can trip again. |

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
- **`fault`** — `{"event":"fault","ts_ms":N,"data":{"code":"E_OVERCURRENT","channel":"target"|"ext","latched":true}}`.
  Emitted by the software overcurrent monitor before the matching `power.state`;
  the output is switched off and the fault remains latched until `fault.clear`.
- **Not implemented yet:** `trigger.captured`, `macro.state`.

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
11. Software overcurrent checks run every 100 ms while target/ext is on and on
    every `measure.read`/telemetry sample. A target sample above `ilim_ma` or
    an ext sample at/above 5000 mA switches that output off, latches
    `E_OVERCURRENT`, and queues `fault` then `power.state`. A latched fault
    makes `on`/`cycle` return `E_STATE`; `fault.clear` clears latches once the
    outputs are off and stops the buzzer. If a HAL off call fails during a
    trip, the logical output is still forced off and the fault remains latched.

---

## Host test harness and test-only controls

`make -C firmware test` builds `build-host/udb_host` and
`build-host/udb_driver_tests`, runs the C driver suite (see
[I2C drivers](#i2c-drivers-groundwork-not-wired-into-the-hal)), then runs the
Python `unittest` suite. The JSONL harness links the same `src/udb_core.c` and
`src/udb_json.c` as the firmware; only the HAL differs. Like a device, stdout
contains only protocol objects; diagnostics go to stderr. The driver tests are
separate from the JSONL harness: they link the real drivers against
`tests/fake_i2c.c` and do not touch the core or HAL.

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
| `@keys <mask>`, `@inc <mask>` | Set simulated MCP23017 key mask (bits 0..4, 1 = pressed) / IN_C1..4 raw levels (bits 0..3) |
| `@uiaction pwr\|rst\|auto\|boot` | Invoke the local UI key action path in the core (PWR toggle, 20 ms reset pulse, auto/high range toggle, BOOT0 toggle) |
| `@fail <op> 0\|1` | Inject HAL failure; `<op>` ∈ `target_set`, `target_on`, `target_off`, `ext_on`, `ext_off`, `ext_range_set`, `measure`, `gpio`, `boot`, `reset`, `buzzer`, `ui` |
| `@advance <ms>` | Advance the virtual clock 1 ms at a time, ticking the core each ms (deterministic telemetry and SOURCE interlock events) |

The Python client (`tests/udbctl_client.py`) spawns the harness, sends requests,
matches responses by id, collects events around each response, and exposes
`advance()`, `control()`, and raw-line helpers for malformed-framing tests.
Everything uses only the Python standard library.

### Test coverage (63 protocol + 4 target-control + 4 buzzer + 5 selftest + 5 fault + 4 UI actions + 83 driver/board + 2 driver sanity + 16 UI + 2 UI sanity = 188 unittest tests)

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
- `test_target_ctrl.py` — `info` boot defaults/capabilities, `boot.set`
  success/echo/info state, missing/wrong-type/out-of-range args, HAL failure
  leaving the shadow unchanged, `reset.pulse` validation at 1/5000 ms,
  virtual-clock timing after a pulse, telemetry pumped during the pulse, and
  pulse failure without consuming time.
- `test_buzzer.py` — `info.buzzer` defaults/capability, default 2700 Hz,
  non-blocking measurement while a beep is active, exact auto-stop on idle
  ticks, custom frequency/restart, expiry during `reset.pulse`, argument
  validation and HAL failure leaving the state unchanged.
- `test_selftest.py` — quick/default shape and capabilities, full INA
  measurements and 20 ms buzzer chirp, `source`/`vtref` reporting, scope
  validation, key/IN_C masks via `@keys`/`@inc`, GPIO/UI/measure/buzzer failure
  injection marking individual items and overall `ok`, and state left unchanged
  after failure.
- `test_fault.py` — no-fault `fault.clear`, periodic target/ext overcurrent
  trips, `fault` + `power.state` events, latched `info` fault fields, `E_STATE`
  interlocks for on/cycle, clear/re-enable, measurement-path trip with
  overcurrent first sample and zero tail, and `fault.clear` stopping a beep.
- `driver_tests.c` — 83 C driver/board cases (run standalone by
  `make driver-test` and individually via `test_drivers.py`); see
  [Fake I2C bus and test coverage](#fake-i2c-bus-and-test-coverage) for the
  case list: I²C helpers (8/16/24/40-bit), INA226 config/calibration/ID/signed
  scaling/power scaling/error paths, INA228 config/SHUNT_CAL/range and ID
  verification/20-bit alignment/signed and unsigned scaling/energy-charge-
  temperature/error paths, MCP23017 init/direction/pull-up/latch/port/
  GPIO/register-sequence/error paths, and udb_board init/optional policy/
  measure routing and current checks/ctrl GPIO semantics/error propagation.
- `test_drivers.py` — 83 per-case driver/board tests plus 2 driver-binary
  sanity checks (binary built, cases discovered), so the Python report is
  extended by 85 tests.
- `ui_tests.c` / `test_ui.py` — 16 C cases plus 2 UI-binary sanity checks:
  default/active/fault dashboard formatting, Power/Measure/Keys/About/Settings
  pages, six-page cycle/name, key/IN_C and timestamp display, A-glyph pixels, 2× scaling,
  fallback/clipping, fake-HAL state capture, the confirmation state machine/
  timeout/wrap, feedback rows, and the `ui_app` debounce/confirm/menu/backlight
  flow through a fake display.
- `test_ui_actions.py` — local key-action path through `@uiaction`: PWR toggle
  with SOURCE/fault interlocks and events, AUTO range toggle with HAL failure,
  BOOT0 toggle with HAL failure, and the 20 ms reset pulse's virtual-clock
  advance.

The JSONL tests use a fresh harness process per test so virtual time starts at
0. Run a single module/test normally with `unittest`, e.g.:

```bash
cd firmware && PYTHONPATH=tests python3 -m unittest test_power -v
cd firmware && PYTHONPATH=tests python3 -m unittest test_drivers -v   # needs driver-build first
```

---

## Known limitations / next steps

- **No hardware run yet.** The RP2040 pin map in `src/udb_pins.h` is now
  reconciled with the MCU schematic page but has not been validated on a real
  board; verify it before energising any output. GPIO/USB-CDC and the
  I2C0/MCP23017 ctrl path, U33 PD and the provisional target/ext measurement
  routes are compiled into the HAL; the target voltage/current-limit hardware,
  high-side switches, eFuse/PTC, discharge path and `udb_board` composition
  layer are not wired yet.
- **I2C driver logic is host-tested against a fake bus only.** On RP2040
  the MCP23017 U57 ctrl path, U33 PD and the provisional target/ext measurement
  routes are wired and build, but have not been run on hardware; U11/U12/U13
  do not exist on the placed schematic pages yet, so target/ext measurements
  return `E_HW` (those telemetry channels are `null`).
  INA226/INA228 init
  assumes a powered device in its power-on state, does not issue a soft reset,
  does not wait for the first conversion (the HAL adds a 40ms wait) and does
  not implement Mask/Enable or Alert registers. The INA228 driver supports the external-supply monitors
  (10 mΩ high range, 1 Ω low range at ADCRANGE=0) but uses a whole-µA
  CURRENT_LSB, so configurations needing sub-µA LSBs or SHUNT_CAL > 32767 are
  rejected (e.g. 1 Ω with ADCRANGE=1). It does not clear or accumulate
  ENERGY/CHARGE on the host side, implement RSTACC, CONVDLY, TEMPCOMP/
  SHUNT_TEMPCO or DIAG_ALRT/threshold handling, and it assumes continuous mode
  for valid accumulations. MCP23017 does not implement interrupts/INTCAP or
  BANK=1 and there are no 16-bit port helpers.
- **The board layer is host-tested against a fake bus only.** `udb_board_init`
  uses the drivers' default conversion/averaging settings (no per-role
  overrides); measurement rejects negative current and current above the
  configured maximum with `RANGE` because HAL sample fields are unsigned;
  target/PD samples report `range=HIGH`; the board does not implement the HAL
  vtable, power switches, SOURCE/VTREF, auto-range decisions, or voltage/
  temperature/energy/charge in `udb_sample_t`, and its ctrl GPIO helpers only
  cover the low nibble of one expander port without pull-up control. Its
  direction/latch shadows assume the board owns that MCP23017 port.
- The three I2C driver sources are compiled into the Pico target and are
  referenced by `hal_pico.c` (MCP23017, INA226 and INA228); only
  `udb_board.c` is still unreferenced and garbage-collected from the linked
  image.
- **Target-control deviations:** the TARGET_CTRL page has no VTREF_CTRL sense,
  so `boot.set`/`reset.pulse` do not return `E_STATE` when VTREF_CTRL is
  absent; the outputs are instead power-off isolated by U68/Q52/Q53. BOOT0/
  BOOT1 default low rather than high-Z (U68 OE tied to +3V3), and the nRESET
  pulse drives both J12 and SWD nRESET because they share `RP_nRESET`.
  PWR_GOOD is not wired, and J12 PWR_EN (GPB7) is only driven low at init —
  no protocol command controls it. Keys/IN_C are read by `selftest` and the
  local UI; the five keys drive page navigation and actions (PWR/RST use
  two-press confirmation), and IN_C is shown on the Keys page. There is no
  dedicated live key-event stream in the JSONL protocol.
- **Local buzzer** is a non-blocking PWM beep with no mute setting yet; the
  actual tone, drive strength and acoustic output have not been measured on
  hardware. The 2700 Hz default is a chosen value, not a measured resonance.
- **Selftest is partial.** It covers the expander/GPIO reads, the four INA
  channels, key/IN_C scans and the buzzer chirp. v0.5's SPI/I²C loopback,
  eFuse/voltage-select, SWO-loopback and macro checks are not implemented.
  Full scope will report failures until TARGET_POWER/EXT_POWER monitors are
  placed, and it briefly sounds the buzzer.
- **Fault handling is software-only and partial.** There is no physical
  eFuse/PTC or PD/DFP fault reporting; target/ext overcurrent is detected from
  INA samples (target above `ilim_ma` up to the 3 A measurement ceiling, ext at
  ≥5 A). A target current above 3 A or ext above 5 A makes the measurement fail
  rather than latch a fault. `fault.clear` clears once outputs are off and does
  not probe the load; its simulator model is stricter (it still knows the
  simulated load).
- **Display UI has six pages, backlight PWM, two-press confirmation and result notices, but no hardware validation.**
  The ST7789/SPI transport, 320×240 orientation, INVON polarity, 40 MHz timing
  and GPIO12 PWM backlight (20 kHz, 25/50/75/100% via AUTO on Settings) have
  not been validated on hardware. At 50 ms polling with two-sample
  debounce, MENU cycles Dashboard/Power/Measure/Keys/About/Settings and
  cancels a pending prompt; PWR and RST need a matching second press within
  3 s; PWR toggles target power and RST emits a 20 ms reset pulse; AUTO
  toggles ext range mode outside Settings and BOOT toggles BOOT0 only (use RST
  separately). Each action shows a 3 s `LAST: ...` line, or
  `LAST: ACTION FAILED (E_...)` with the core error code; AUTO/BOOT cancel
  prompts and run immediately, while MENU cancels and pages. There is no
  tearing control; a full 28-row redraw can add tens of
  milliseconds of main-loop latency, and UI refresh pauses during blocking core
  commands.
- No hardware eFuse/PTC or PD/DFP fault handling, PD/5V-only power budgeting,
  SPI/I²C/trigger and additional UI pages, macros,
  CMSIS-DAP or multiple CDC interfaces. Those remain on the roadmap
  from the v0.5/v0.8/v0.9 baselines.
- HAL failure on forced safety shutdowns (`sync_source` target/ext off) is not
  reported as a latched fault event yet; the logical output is marked off.
- JSON parser is intentionally a small strict subset (fixed pools, C strings,
  no NUL in strings, int64 integers); it is not a general-purpose JSON library.
- A `.uf2` was produced but not flashed; no on-device protocol run has been
  performed in this environment.
