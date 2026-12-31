# Changelog

## Unreleased — software overcurrent faults and fault.clear (2026-12-31)

- Implemented software overcurrent protection for the target and external outputs as a slow fallback for the unplaced eFuse/PTC. While either output is on, `udb_core_tick()` samples it at most every 100 ms (HIGH range for ext); `measure.read` and telemetry samples are checked too. Target trips when measured current exceeds `ilim_ma`; ext trips at `>= 5000 mA`. A trip calls the HAL off, clears the logical output, latches `E_OVERCURRENT`, and queues a `fault` event (`{code,channel,latched:true}`) followed by `power.state`.
- Added fault state and protocol behavior: `info.target.fault`/`info.ext.fault` appear only while latched; `power.target.on/cycle` and `power.ext.on/cycle` return `E_STATE` while the corresponding fault is latched; `fault.clear` clears latches once outputs are off, stops the buzzer, and returns `{cleared,faults:[]}` (or `E_STATE` if a faulted output were still on). `fault.clear` is now advertised in `capabilities`.
- Limits documented: this is not a physical eFuse/PTC and there is no PD/DFP hardware fault reporting. Target currents above the 3 A measurement ceiling or ext currents above the 5 A ceiling make the measurement fail rather than latch a fault; `fault.clear` does not probe a load while off (the simulator still enforces its stricter load-model check). A HAL off failure during a trip still forces the logical output off.
- Firmware tests: added `firmware/tests/test_fault.py` (5 cases) → **166 tests OK** (63 protocol + 4 target-control + 4 buzzer + 5 selftest + 5 fault + 83 driver/board + 2 sanity); C driver/board suite unchanged at 83. Pico SDK 2.3.1 + Arm GNU Toolchain 15.3.Rel2 rebuilt `udb_core.c` and linked `firmware.elf` without warnings after enlarging `UDB_RESULT_MAX` to 896 and shrinking info fragments to satisfy `-Werror=format-truncation`. New sizes: ELF 871,568 bytes / 851 KB (text 70524, data 0, bss 11952), UF2 131,072 bytes / 128 KB / 256 blocks.
- `udbctl`: shared firmware fault behavior documented against the simulator's load-model variant; CLI `fault clear` now works against firmware; interop test updated and a new firmware-harness fault flow test added. **235 tests OK** (218 host-only + 17 firmware interop; was 234).
- Full repository `make test` passed: 166 firmware tests, 235 `udbctl` tests, S0 spec validation 0 error / 0 warn / 2 informational empty-module notices. Docs updated: root README, firmware README, udbctl README, simulator docstring, hardware README/MCU_PLAN and FILES.
- EasyEDA remains offline because the macOS session is still locked and the connector has no registered window. No schematic changes this round; the TARGET_CTRL/19-page final verification, 7th-DRC identification, and TARGET_POWER/EXT_POWER pages remain first items once the session is unlocked.

## Unreleased — key/IN_C scans in selftest (2026-12-31)

- Added `ui_inputs` to `udb_hal_t` and implemented it for the RP2040: U57 port A GPA0–4 are read as the five local keys (`pressed_mask`, bit 1 = pressed, active-low with internal pull-ups); IN_C1 is GPA5 and IN_C2–4 are GPB4–6, returned as raw levels in `in_c_mask`. A failed expander read returns non-zero.
- Extended `selftest`: the `quick` (and therefore `full`) scope now reports a `keys` item with `pressed_mask` and `in_c_mask`; a failed `ui_inputs` call marks the item and overall `ok` false. The host mock/HAL gained `keys_pressed`/`in_c` state, an independent `ui` failure injection, and harness controls `@keys <mask>`/`@inc <mask>`; firmware selftest emits `keys` failures via `@fail ui`.
- Firmware tests: added the key/IN_C mask case in `firmware/tests/test_selftest.py` → **161 tests OK** (63 protocol + 4 target-control + 4 buzzer + 5 selftest + 83 driver/board + 2 sanity); C driver/board suite unchanged at 83. Pico SDK 2.3.1 + Arm GNU Toolchain 15.3.Rel2 rebuilt `hal_pico.c`/`udb_core.c` and linked `firmware.elf` without warnings. New sizes: ELF 853,720 bytes / 834 KB (text 67572, data 0, bss 11808), UF2 124,928 bytes / 122 KB / 244 blocks.
- `udbctl`: simulator `selftest` now includes the `keys` item (zero masks); CLI renderer shows `pressed_mask`/`in_c_mask`; interop tests drive `@keys`/`@inc` against the firmware harness. Test count unchanged at **234 tests OK** (218 host-only + 16 firmware interop) because assertions were extended in existing tests.
- Full repository `make test` passed: 161 firmware tests, 234 `udbctl` tests, S0 spec validation 0 error / 0 warn / 2 informational empty-module notices. Docs updated: root README, firmware README, udbctl README, hardware README/UI page, MCU_PLAN and FILES.
- EasyEDA remains offline because the macOS session is still locked and the connector has no registered window. No schematic changes this round; the TARGET_CTRL/19-page final verification, 7th-DRC identification, and TARGET_POWER/EXT_POWER pages remain first items once the session is unlocked.

## Unreleased — partial selftest command (2026-12-31)

- Implemented the v0.5 `selftest` core command with an explicitly partial scope. `scope` defaults to `"quick"` and accepts `"quick"`/`"full"`; result shape is `{scope, ok, source, vtref, items[]}`. Quick reads all four `ctrl` GPIOs through U57 (`mcp23017` item) and all four J14 `exp` GPIOs (`gpio_exp`). Full additionally samples all four INA paths (`ina_pd`, `ina_target`, `ina_ext_high`, `ina_ext_low`, each with `mv/ma/mw`) and plays a 20 ms 2700 Hz buzzer chirp (`buzzer`). Any failed GPIO read, measurement or buzzer start/stop marks that item and overall `ok` false; target/ext output state is not changed and the buzzer is left off. `selftest` is advertised in `capabilities`.
- Not implemented in selftest yet: SPI/I²C loopback, eFuse/voltage-select, SWO loopback, key scanning and macro checks from v0.5. Full scope is expected to fail its INA items on the current board until TARGET_POWER/EXT_POWER monitors are placed; quick scope exercises the placed expander/GPIO paths.
- Firmware tests: added `firmware/tests/test_selftest.py` (4 cases) → **160 tests OK** (63 protocol + 4 target-control + 4 buzzer + 4 selftest + 83 driver/board + 2 sanity); C driver/board suite unchanged at 83. Pico SDK 2.3.1 + Arm GNU Toolchain 15.3.Rel2 rebuilt `udb_core.c` and linked `firmware.elf` without warnings. New sizes: ELF 851,996 bytes / 832 KB (text 67204, data 0, bss 11804), UF2 124,416 bytes / 122 KB / 243 blocks.
- `udbctl` aligned: simulator implements `selftest` quick/full with the current measurement model (full advances the clock by 20 ms for the chirp), CLI adds `selftest [--scope {quick,full}]` with human/JSON rendering. Added 5 selftest tests (simulator/CLI/interop) → **234 tests OK** (218 host-only + 16 firmware interop; was 229).
- Full repository `make test` passed: 160 firmware tests, 234 `udbctl` tests, S0 spec validation 0 error / 0 warn / 2 informational empty-module notices. Docs updated: root README, firmware README, udbctl README, hardware README, MCU_PLAN and FILES.
- EasyEDA remains offline because the macOS session is still locked and the connector has no registered window. No schematic changes this round; the TARGET_CTRL/19-page final verification, 7th-DRC identification, and TARGET_POWER/EXT_POWER pages remain first items once the session is unlocked.

## Unreleased — buzzer.beep local UI buzzer (2026-12-31)

- Implemented the v0.5 core command `buzzer.beep` (`ms` required 1..5000, `hz` optional 2000..4000, default 2700). It is non-blocking, returns `{ms,hz}`, and a new beep restarts the timer/tone. `info` now carries `buzzer:{active,hz,remaining_ms}` and the command is advertised in `capabilities`.
- Core timer: the beep deadline is stored in `udb_core_t`; `udb_core_tick()` stops it when due, and blocking commands (`measure.read`, cycles, `reset.pulse`, etc.) also expire it through the telemetry-pumping `core_wait()` loop. HAL start failure returns `E_HW` without committing the timer, and `udb_core_init()` safe-stops the buzzer.
- Added `buzzer_start`/`buzzer_stop` to `udb_hal_t`. On the RP2040, GPIO16 (UI page `BUZZER_CTRL`) is driven by PWM0A with a 256-count wrap and 50 % duty; R146 drives Q21, the low-side switch for BZ1, and D21 is the flyback diode. Stop sets the channel level to 0, disables the slice and returns GPIO16 to SIO low. The Pico target now links `hardware_pwm` and `hardware_clocks`. The host mock gained `buzzer` failure injection and simulated on/hz state. No mute setting yet; tone/volume and the 2700 Hz default have not been measured on hardware.
- Firmware tests: added `firmware/tests/test_buzzer.py` (4 cases) → **156 tests OK** (63 protocol + 4 target-control + 4 buzzer + 83 driver/board + 2 sanity); C driver/board suite unchanged at 83. Pico SDK 2.3.1 + Arm GNU Toolchain 15.3.Rel2 built and linked `firmware.elf` without warnings. New sizes: ELF 846,216 bytes / 826 KB (text 65836, data 0, bss 11804), UF2 121,856 bytes / 119 KB / 238 blocks.
- `udbctl` aligned: simulator implements `buzzer.beep`/`info.buzzer` with fake-clock expiry; CLI adds `buzzer beep --ms N [--hz HZ]`; YAML recipes accept the `buzzer` step; renderers show the beep result and `info` buzzer state. Added 5 buzzer tests (simulator/CLI/interop) plus 1 macro case → **229 tests OK** (215 host-only + 14 firmware interop; was 223).
- Full repository `make test` passed: 156 firmware tests, 229 `udbctl` tests, S0 spec validation 0 error / 0 warn / 2 informational empty-module notices. Docs updated: root README, firmware README, udbctl README, hardware README, MCU_PLAN and FILES.
- EasyEDA remains offline because the macOS session is still locked and the connector has no registered window. No schematic changes this round; the TARGET_CTRL/19-page final verification, 7th-DRC identification, and TARGET_POWER/EXT_POWER pages remain first items once the session is unlocked.

## Unreleased — boot.set and reset.pulse protocol commands (2026-12-31)

- Implemented the v0.5 core commands `boot.set` (`{boot0,boot1}` required, each integer 0/1) and `reset.pulse` (`{ms}` required, 1..5000). `boot.set` returns `{boot0,boot1}`; `reset.pulse` blocks for the pulse width while pumping telemetry and returns `{ms}`. Both reject bad types with `E_ARG`, out-of-range values with `E_RANGE`, and HAL failures with `E_HW`; a failed `boot.set` leaves the reported strap state unchanged. `info` now carries `boot:{boot0,boot1}` and both commands are advertised in `capabilities`.
- Added `boot_set`, `reset_assert` and `reset_release` to `udb_hal_t`. On the RP2040, `boot_set` performs a read-modify-write of U57 port A latch GPA6 (BOOT0)/GPA7 (BOOT1), which drive J12.4/5 through U68 TXU0304. `reset.pulse` drives GPIO7 high then low; GPIO7 is the shared gate for Q52 (SWD) and Q53 (J12), and the host mock/test harness gained `boot` and `reset` failure injection plus `info.boot`.
- Hardware deviations documented: the TARGET_CTRL page has no VTREF_CTRL sense, so these commands do not enforce the spec's missing-VTREF `E_STATE` guard (U68/Q52/Q53 are power-off isolated); BOOT0/BOOT1 default low instead of high-Z because U68 OE is tied to +3V3; the nRESET pulse reaches both J12 and SWD targets because they share `RP_nRESET`; J12 PWR_EN and PWR_GOOD remain unexposed. No board-level validation.
- Firmware tests: added `firmware/tests/test_target_ctrl.py` (4 cases) → **152 firmware tests OK** (63 protocol + 4 target-control + 83 driver/board + 2 sanity); C driver/board suite unchanged at 83. Pico SDK 2.3.1 + Arm GNU Toolchain 15.3.Rel2 rebuilt `hal_pico.c`/`udb_core.c` and linked `firmware.elf` without warnings. New sizes: ELF 829,728 bytes / 810 KB (text 64084, data 0, bss 11788), UF2 118,272 bytes / 116 KB / 231 blocks.
- `udbctl` aligned: simulator implements `boot.set`/`reset.pulse` with persisted BOOT state, info.boot and telemetry-pumping pulse timing; CLI adds `boot set --boot0 --boot1` and `reset pulse --ms`; YAML recipes accept `boot`/`reset` steps; info/renderers and timeout handling updated. Added 7 target-control tests (simulator/CLI/interop) plus 1 macro case → **223 udbctl tests OK** (210 host-only + 13 firmware interop; was 215).
- Full repository `make test` passed: 152 firmware tests, 223 `udbctl` tests, S0 spec validation 0 error / 0 warn / 2 informational empty-module notices. Docs updated: root README, firmware README, udbctl README, hardware README, MCU_PLAN and FILES.
- EasyEDA remains offline because the macOS session is still locked and the connector has no registered window. No schematic changes this round; the TARGET_CTRL/19-page final verification, 7th-DRC identification, and TARGET_POWER/EXT_POWER pages remain first items once the session is unlocked.

## Unreleased — target/external measurement routing (2026-12-31)

- `udb_pins.h` gains provisional TARGET_POWER/EXT_POWER monitor identities from the frozen baseline: target INA226 U11 at 0x40 (10 mΩ, 3000 mA), external high-range INA228 U12 at 0x44 (10 mΩ, 5000 mA) and low-range INA228 U13 at 0x45 (1 Ω, 50 mA). These pages are not placed yet, so the values are explicitly marked provisional and must be kept in sync when the pages are captured.
- `pico_measure()` now routes all three channels directly over I2C0: target reads U11 through `udb_ina226`, external selects U12 or U13 through `udb_ina228` from the core's requested range, and both report the requested range in the HAL sample. Devices are probed lazily on first use, wait 40 ms for one AVG_16 conversion, and are re-probed after a read error. Reverse or over-maximum current is rejected, and a missing/unpowered target or external monitor produces `E_HW` / `null` telemetry as before. `udb_board` remains unwired; `hal_pico.c` now references `udb_ina228.c` as well, leaving only `udb_board.c` unreferenced by the firmware target.
- Verified offline: `make -C firmware test` → **148 tests OK** (unchanged suite; HAL code is not part of the host build); Pico SDK 2.3.1 + Arm GNU Toolchain 15.3.Rel2 rebuilt `hal_pico.c` and linked `firmware.elf` with no warnings. New sizes: ELF 825,456 bytes / 806 KB (text 62924, data 0, bss 11776), UF2 115,712 bytes / 113 KB / 226 blocks. No hardware run; the provisional target/ext routes have not been validated on a board and their parts do not exist yet.
- Full repository `make test` also passed on this tree: 148 firmware tests, 215 `udbctl` host-tool tests, and S0 spec validation (0 error / 0 warn / 2 informational empty-module notices). `arm-none-eabi-nm` confirms `udb_ina226_init`, `udb_ina228_init` and `udb_mcp23017_init` are linked into `firmware.elf`; `udb_board_init` is absent.
- Docs updated: root `README.md`, `firmware/README.md` (table, integration notes, verification, known limitations, binary sizes), `hardware/README.md` and `hardware/MCU_PLAN.md`.
- Hardware/schematic status unchanged in Round 15: EasyEDA is still offline because the macOS session remains locked and the connector has no registered window. The pending TARGET_CTRL/19-page final verification, 7th DRC identification, and TARGET_POWER/EXT_POWER pages remain first items once the session is unlocked.

## Unreleased — U33 INA226 PD/input measurement wired (2026-12-31)

- Wired the placed INPUT_TELEMETRY U33 INA226 (0x41, 10 mΩ shunt, 5000 mA max) into `hal_pico.c` on the existing I2C0 bus. `udb_pins.h` gains `UDB_BOARD_INA_INPUT_ADDR7`, `UDB_BOARD_INA_INPUT_SHUNT_UOHM` and `UDB_BOARD_INA_INPUT_MAX_MA`.
- `pico_measure()` now serves `UDB_CHANNEL_PD`: it initializes U33 with `udb_ina226_default_config` (AVG_16, 1.1 ms conversions), waits 40 ms for the first conversion, and reads bus voltage/current/power. Reverse current and current above 5000 mA are rejected, read errors clear readiness for a lazy re-probe, and PD samples report `range = HIGH`. Target (`UDB_CHANNEL_TARGET`) and external (`UDB_CHANNEL_EXT`) channels still return `E_HW` because target INA226 U11 and external INA228 U12/U13 are not placed yet. `udb_board` remains unwired; `udb_ina228.c` and `udb_board.c` are still dropped by the linker.
- Verified offline: `make -C firmware test` → **148 tests OK** (unchanged suite; no new host tests, since `hal_pico.c` is not part of the host build); Pico SDK 2.3.1 + Arm GNU Toolchain 15.3.Rel2 rebuilt `hal_pico.c` and linked `firmware.elf` with no warnings. New sizes: ELF 802,648 bytes / 784 KB (text 60972, data 0, bss 11684), UF2 112,128 bytes / 110 KB / 219 blocks. No hardware run; neither the U33 PD path nor the MCP23017 ctrl path has been validated on a board.
- Docs updated: root `README.md`, `firmware/README.md` (real-vs-mocked table, integration notes, verification, known limitations, binary sizes), `hardware/README.md` and `hardware/MCU_PLAN.md`.
- Hardware/schematic status unchanged: EasyEDA remained offline for the third consecutive round because the macOS session is locked and the connector has no registered window. The pending TARGET_CTRL/19-page final verification, 7th DRC identification, and TARGET_POWER/EXT_POWER pages remain first items when the session is unlocked.

## Unreleased — RP2040 I2C0 backend and MCP23017 J12 ctrl wiring (2026-12-31)

- Implemented the RP2040 I2C0 bus backend in `firmware/src/hal_pico.c`: `hardware_i2c` at 100 kHz on GPIO4/5, `i2c_write_timeout_us`/`i2c_read_timeout_us` with 5 ms per-transaction timeout and NACK/TIMEOUT/BUS classification. The bus is retried lazily if U57 is unreachable because the target rail is off.
- Wired MCP23017 U57 (0x20, port B) to the firmware: `gpio.config/write/read` on port `ctrl` now use GPB0–3 through `udb_mcp23017` instead of returning `E_HW`, preserving the other IODIR/OLAT bits. Boot setup enables key pull-ups on GPA0–4, configures GPA5 (IN_C1) and GPB4–6 (IN_C2–4) as inputs, and drives GPA6/GPA7/GPB7 (J12 BOOT0/BOOT1/PWR_EN) low. Keys/IN_C are configured but not yet exposed by UDB-CTL; measurement routing remains unwired.
- `firmware/CMakeLists.txt` now links `hardware_i2c`; `hal_pico.c` includes/references `udb_mcp23017.c`, while `udb_ina226.c`/`udb_ina228.c`/`udb_board.c` remain unreferenced. `firmware/README.md` updated to distinguish the now-live MCP23017 ctrl path from the still-unwired INA226/INA228 measurement path and `udb_board`, including integration notes and binary sizes.
- Verified offline: `make -C firmware test` → **148 tests OK**; Pico SDK build with Arm GNU Toolchain 15.3.Rel2 rebuilt `hal_pico.c` and linked `hardware_i2c` + `firmware.elf` with no warnings. New sizes: ELF 765 KB (text 59572, data 0, bss 11656), UF2 107 KB / 213 blocks. No hardware run; the MCP23017 ctrl path has not been validated on a board.
- Hardware/schematic status unchanged this round: EasyEDA remained offline because the macOS session is locked and the connector has no registered window. The pending TARGET_CTRL/19-page validation, 7th DRC identification, and TARGET_POWER/EXT_POWER pages remain first items when the session is unlocked.

## Unreleased — TARGET_CTRL (J12/J14 partial) page (2026-12-31)

- Added `TARGET_CTRL` (28 parts / 118 connections / 40 nets): J12 2×6 target-control header, J14 2×10 expansion header, U68 TXU0304PW + U69/U70 TXU0104PWR, Q53 BSS138 open-drain nRESET, U71–U73 TPD4E1U06 ESD, R248–R259 33Ω, R260 10kΩ, C315–C320 0.1µF. Page-level verification: pin-by-pin netlist 0 mismatch, `sch check` 0 electrical/geometric findings, non-strict `sch gate` PASS, zone `fits=true`, save `saved:true`, `doc reload` 28 parts/118 connections/0 mismatch; 15 unused pins marked NC.
- MCU page updated: MCP23017 U57 spare pins GPB7/GPA6/GPA7 are now `CTRL_PWR_EN/CTRL_BOOT0/CTRL_BOOT1` instead of NC. MCU is now 34 parts / 156 connections / 67 nets / 2 NC (only NC11/NC14); `mcu-connect.json` and docs updated. The MCU save returned `saved:true` and `sch check` passed, but final MCU reload/project-netlist verification could not be run after the EasyEDA connector dropped.
- J12 mapping: pin1 GND, pin2 `VTREF_CTRL`, pin3 `J12_nRESET`, pin4 `J12_BOOT0`, pin5 `J12_BOOT1`, pin6 `J12_PWR_EN`, pin7 NC, pins8–11 `J12_GPIO0–3`, pin12 GND. `RP_nRESET` drives Q53 gate (shared with SWD Q52), Q53 drain via R248 33Ω to J12.3 with R260 10kΩ pull-up to `VTREF_CTRL`. `CTRL_BOOT0/1/PWR_EN` from U57 GPA6/GPA7/GPB7 → U68 TXU0304PW → R249/R250/R251 → J12.4/5/6. `CTRL_GPIO0–3` from U57 GPB0–3 → U69 TXU0104 → R252–R255 → J12.8–11. U68/U69 VCCA=+3V3, VCCB=`VTREF_CTRL`, OE=+3V3; U71/U72 ESD. GPIO is **output-only**.
- J14 mapping: J14.15–18 = `J14_GPIO0–3` from U55 GPIO23–26 → U70 TXU0104 → R256–R259 33Ω; U70 VCCA=+3V3, VCCB=`VIO_EXP` (J14.19), OE=+3V3; U73 ESD; J14 GND=2/4/6/8/10/12/14/20; SPI pins 1/3/5/7/9 and I²C pins 11/13 NC. `VTREF_CTRL` and `VIO_EXP` are independent target references, not tied to +3V3.
- Scope reductions (documented in hardware README): J12 PWR_GOOD not implemented (pin7 NC), J14 SPI/I²C not implemented, J15 TRIG not placed, J12/J14 GPIO are outputs only (no input path), J12 BOOT0/BOOT1/PWR_EN are driven via MCP23017 I²C rather than RP2040 direct (auto-download timing needs EVT validation), and no onboard 1.2/1.8/2.5/3.3/5V VIO selection for J12/J14. These result from the frozen 30/30 RP2040 GPIO budget and one MCP23017.
- DRC: 14→**7 expected `SHOWDANDLING` warnings**. `CTRL_GPIO0–3` and `EXP_GPIO0–3` (8) are closed; the new `CTRL_BOOT0/BOOT1/CTRL_PWR_EN` nets are connected between U57 and U68. Expected remaining 6 are `TARGET_EN/EXT_EN/EXT_RANGE_LOW` 3 and `VTREF_SENSE/SOURCE_INT/SOURCE_EXT` 3; the 7th needs identification after EasyEDA reconnect (possibly U57 label attribution or a residual reserved net). S0 is now 19 pages with 17 completed; only TARGET_POWER and EXT_POWER remain.
- Validation caveat: after TARGET_CTRL was saved, the macOS desktop session locked and the EasyEDA connector window disappeared; attempts to reopen/restart did not restore a window, so project-wide netlist export, 19-page sheet health, second TARGET_CTRL reload and the 7th-DRC identification are pending for the next round. TARGET_CTRL page-level gate PASS, saved:true and page reload 0 mismatch were confirmed before the connector dropped. No firmware code changes this round; prior 148-test host run and RP2040 build remain valid; BOOT/PWR/GPIO and SWD/UART backends still unimplemented; no hardware run.

## Unreleased — TARGET_UART (2×TTL UART TX/RX) page (2026-12-31)

- Added `TARGET_UART` (14 parts / 52 connections / 16 nets): two 2×4 2.54mm TTL UART headers J8/J9, U64/U65 TXU0304PW level translators, U66/U67 TPD4E1U06DBVR ESD arrays, R244–R247 33Ω series resistors and C311–C314 decoupling. Verified pin-by-pin netlist 0 mismatch, `sch check` 0 electrical/geometric findings, non-strict `sch gate` PASS, zone `fits=true`, save `saved:true`, `doc reload` 14 parts/52 connections/0 mismatch; 20 unused pins marked NC.
- Signal path: `RP_UART0_TX`(U55.2) → U64 A1 → B1Y → R244 33Ω → J8.2; J8.3 → R245 33Ω → U64 B4 → A4Y → `RP_UART0_RX`(U55.3). UART1/J9 is identical with U65/R246/R247. U64/U65 VCCA=+3V3, VCCB=`VIO_UART0/1`, OE tied to +3V3; A2/A3 grounded, unused B2Y/B3Y and NC pins left NC. J8/J9 pinout: 1=GND, 2=TX, 3=RX, 4–7 NC, 8=VIO_EXT. U66 protects J8_TX/J8_RX; U67 protects J9_TX/J9_RX.
- VIO: `VIO_UART0`/`VIO_UART1` are supplied only by J8.8/J9.8 target VIO_EXT (1.2–5.5V), decoupled by C311/C313; this implements the baseline EXT/default mode and supports 1.2V targets when the target provides VIO. The onboard 1.2/1.8/2.5/3.3/5V selection switches/LDOs and RTS/CTS/DTR/DSR handshake are **not implemented** (J8/J9 pins 4–7 NC), consistent with the 30/30 GPIO scope freeze. This is a documented scope reduction versus v0.8.
- Cross-page connectivity: `RP_UART0_TX/RX` (U55.2/U55.3+U64) and `RP_UART1_TX/RX` (U55.11/U55.12+U65) are now closed; J8_TX/J8_RX/J9_TX/J9_RX each have 3 pins (connector, ESD, series resistor); VIO_UART0/1 each 3 pins. Project DRC drops from 18 to **14 expected `SHOWDANDLING` warnings**: `TARGET_EN/EXT_EN/EXT_RANGE_LOW` 3, `VTREF_SENSE/SOURCE_INT/SOURCE_EXT` 3, `EXP_GPIO0–3` 4, `CTRL_GPIO0–3` 4 — waiting on TARGET_CTRL/TARGET_POWER.
- S0 is now **18 pages with 16 completed**; remaining pages: TARGET_POWER, EXT_POWER, plus the planned TARGET_CTRL page (S0 will grow to 19). All 18 sheets healthy; 17 titleblocks still blank (non-blocking; CLI `sch titleblock --data` still must not be used).
- Firmware: no code change needed this round (RP_UART0/1 GPIO macros were already in `udb_pins.h`); UART backends are still unimplemented in `hal_pico.c`. The prior 148-test host run and Pico SDK build remain valid; no hardware run. Risks: target VIO_EXT must be present and match target I/O levels before signaling; 1.2V UART rate derating; no hardware handshake/auto-download; ESD only on TX/RX; J8/J9 2×4 keep reserved pins.

## Unreleased — TARGET_IO (JTAG/SWD/AUX) and MCU SWDIO-OE reassignment (2026-12-31)

- Added the first `TARGET_IO` page: **39 parts / 138 connections / 37 nets**, covering JTAG J5 (2×10 2.54mm), SWD J6 (2×5 1.27mm) + J7 (2×2 2.54mm) and AUX UART header J18 (1×3). Verified pin-by-pin netlist 0 mismatch, `sch check` 0 electrical/geometric findings, non-strict `sch gate` PASS, zone `fits=true`, save `saved:true`, `doc reload` 39 parts/138 wires/0 mismatch; 12 unused pins marked NC.
- JTAG chain: FT4232H CH A `JTAG_TCK/TMS/TDI` → TXU0304PW U58 (A1/A2/A3→B1Y/B2Y/B3Y, VCCA=+3V3, VCCB=`VTREF_J`) → 33Ω R224/R225/R226 → J5.9/7/5; J5.13 TDO → R227 33Ω → U58 B4 → A4Y → `JTAG_TDO`; open-drain nTRST/nSRST via BSS138 Q50/Q51, 33Ω R228/R229, 10kΩ pull-ups R234/R235 to `VTREF_J`, 10kΩ gate pulldowns R241/R242; TPD4E1U06 U62 protects TCK/TMS/TDI/TDO. J5 VTREF is a separate `VTREF_J` (1.2–5.5V); J5.19 (5V supply) not driven.
- SWD chain: `RP_SWCLK`(GPIO2) → U59 TXU0304PW → 33Ω R230 → J6.4/J7.3; `RP_SWDIO`(GPIO3) → U60 TXU0101 (forward, 3.3V→VTREF_S) → `SWDIO_TGT` → R231 33Ω → J6.2/J7.2, with U61 TXU0101 (reverse, VTREF_S→3.3V) returning target data to `RP_SWDIO`. OE signals `SWDIO_OE_FWD`(GPIO6) and `SWDIO_OE_REV`(GPIO29) are active-high, pulled down by R239/R240 so both paths are high-Z at reset; firmware must switch direction with dead time. `RP_nRESET`(GPIO7) drives BSS138 Q52 → 33Ω R233 → J6.10 with 10kΩ R236 pull-up to VTREF_S and 10kΩ R243 gate pulldown. Target SWO (J6.6) → R232 33Ω → U59 B4 → A4Y → `CHB_RXD` (U48.27); J7 shares SWDIO/SWCLK/VTREF_S but has no nRESET/SWO; U63 TPD4E1U06 protects SWDIO/SWCLK/SWO/nRESET.
- MCU page updated accordingly: GPIO6 was `RP_SWO` and is now `SWDIO_OE_FWD`; GPIO29 was NC and is now `SWDIO_OE_REV`; `RP_SWO` is removed because SWO follows the v0.8 baseline to FT4232H CH B RXD only. MCU page is now 34 parts / 153 connections / 64 nets / 5 NC pins, 0 mismatch, gate PASS; `mcu-connect.json`, `udb_pins.h`, firmware README and MCU_PLAN were updated. CHB_TXD is brought out on J18 pin1 (3.3V) with GND and +3V3 for auxiliary debug monitoring; CHB_RXD is used for SWO, so J18 is not a full-duplex UART.
- Project connectivity now: `JTAG_*` (6) and `CHB_TXD/RXD` (2) are closed via TARGET_IO; `RP_SWCLK`, `RP_SWDIO`, `RP_nRESET`, `SWDIO_OE_FWD/REV` also closed. Project DRC: MCU stage 30 → MCU GPIO6/29 reassignment 31 → TARGET_IO **18 expected `SHOWDANDLING` warnings**. Remaining 18: `RP_UART0/1_TX/RX` 4, `TARGET_EN/EXT_EN/EXT_RANGE_LOW` 3, `VTREF_SENSE/SOURCE_INT/SOURCE_EXT` 3, `EXP_GPIO0–3` 4, `CTRL_GPIO0–3` 4 — pending TARGET_UART/TARGET_CTRL/TARGET_POWER.
- Scope: this TARGET_IO revision covers **JTAG/SWD/AUX only**. TTL UART0/1 (J8/J9), target control J12, expansion J14 (SPI/I²C/GPIO with TCA39306), and TRIG J15 are not placed yet; they will be split into `TARGET_UART` and `TARGET_CTRL` pages (S0 will grow from 17 to 19 pages). The 1.2V rate derating, SWDIO turnaround, and ESD coverage for nTRST/nSRST (33Ω + 10k pull-up only) remain EVT items; J5/J6/J7 must not connect to different targets simultaneously because VTREF_J/S are separate and J6/J7 share SWD nets.
- S0 is still 17 pages with **15 completed**; remaining pages: TARGET_POWER, EXT_POWER (plus planned TARGET_UART/TARGET_CTRL). All 17 sheets healthy; 16 titleblocks still blank (non-blocking; CLI `sch titleblock --data` still must not be used).
- Firmware: `SWDIO_OE_FWD` (6) and `SWDIO_OE_REV` (29) replace the former `TGT_SWO` placeholder; all 30 GPIOs are allocated. `make -C firmware test` → 148 tests OK; Pico SDK rebuild of `hal_pico.c`/`firmware.elf` passes. No hardware run. Only GPIO/USB-CDC is compiled into the HAL; target SWD level shifters are now placed, but CMSIS-DAP/target SWD, UART, UI, I²C backend and power stages remain unwired.

## Unreleased — MCU page (RP2040 + W25Q16JV + MCP23017) and firmware pin alignment (2026-12-31)

- Added `MCU` (34 parts / 152 connections / 63 nets): bare **RP2040 QFN-56** (U55, C2961140) with **W25Q16JVSSIQ** QSPI flash (U56, C131025), **MCP23017-E/SO** at 0x20 (U57, C47023), **ABM8-272-T3** 12MHz crystal (Y3, C20625731, 15pF+15pF, 1kΩ XOUT series), BOOTSEL (SW6) / RUN (SW7) switches, 3-pin own-SWD header J17, R215/R216 27Ω USB series, and 13×0.1µF + 2×1µF + 1×10µF + 2×15pF decoupling/load caps. This is a documented deviation from v0.8's Solder Party RP2040 Stamp, which is not in the EasyEDA library; no Stamp footprint was available.
- Connectivity: RP2040 USB pins 47/46 → 27Ω → `RP_USB_DP/DM` (GL852G P2); QSPI_SS/SCLK/SD0–SD3 → flash + 10kΩ /CS pull-up + 1kΩ BOOTSEL button; VREG_OUT→DVDD 1.1V (`RP_1V1`) with 1µF+2×0.1µF; IOVDD/USB_VDD/ADC_AVDD/VREG_IN on +3V3; TESTEN/GND/EPAD grounded. RP2040 top power pins are grouped by two horizontal rails (+3V3 pins 1/10/22/33/42/43/44/48/49 and RP_1V1 pins 23/45/50), one net label each, instead of overlapping 10-unit-pitch labels. GPIO: 0/1 UART0, 2/3 target SWD, 4/5 I²C0 (`ISO_I2C_SDA/SCL`), 6 SWO, 7 nRESET, 8/9 UART1, 10–15 LCD, 16 BUZZER_CTRL, 17/18/19 TARGET_EN/EXT_EN/EXT_RANGE_LOW, 20/21/22 VTREF_SENSE/SOURCE_INT/SOURCE_EXT, 23–26 EXP_GPIO0–3, 27/28 MCP_INT_A/B, 29 spare (NC). MCP23017: keys GPA0–4, IN_C1 GPA5, IN_C2–4 GPB4–6, J12 ctrl GPIO0–3 GPB0–3; INTA/INTB with 10kΩ pull-ups; SCL/SDA share the existing isolated I²C bus with its 2.2kΩ pull-ups; GPB7/NC11/NC14/GPA6/GPA7 NC. Six pins total marked NC (U55.41, U57.8/11/14/27/28).
- Verified: pin-by-pin netlist 0 mismatch; `sch check` 0 electrical/geometric findings (`missing-titleblock` only); non-strict `sch gate` PASS; zone plan `fits=true`, 0 conflicts; save `saved:true`; `doc reload` restored 34 parts / 152 wires / 0 mismatch. Project netlist confirms UI LCD×6 + BUZZER_CTRL + KEY×5 + IN_C×4 and `RP_USB_DP/DM` are now connected. Project DRC is **30 expected `SHOWDANDLING` warnings**: 26→30 because MCU closed 18 old nets (UI 12, IN_C 4, RP_USB 2) and introduced 22 reserved single-ended nets (RP UART/SWD/SWO/nRESET, TARGET_EN/EXT_EN/EXT_RANGE_LOW, VTREF/SOURCE, EXP_GPIO0–3, CTRL_GPIO0–3) pending TARGET_IO/power pages; 8 more are the FT4232H JTAG/CHB nets still pending TARGET_IO.
- Firmware aligned to the now-frozen MCU page: `firmware/src/udb_pins.h` changed from placeholder values to `SOURCE_INT 21`, `SOURCE_EXT 22`, `VTREF_SENSE 20`, `TARGET_EN 17`, `EXT_EN 18`, `EXT_RANGE_LOW 19`, `GPIO_EXP_BASE 23`, plus UART/SWD/SWO/I²C/UI/MCP_INT macros; `hal_pico.c` comments and `firmware/README.md` (pin table, MCP23017 U57 0x20 / ctrl port B) updated. `make -C firmware test` → 148 tests OK; Pico SDK build rebuilt `hal_pico.c` and linked `firmware.elf` successfully. Still **no hardware run**; only the GPIO/USB-CDC path is compiled into the HAL, and the I²C backend, UI, target SWD/UART, CMSIS-DAP and power stages remain unwired.
- S0 is now 17 pages with 14 completed; remaining pages: TARGET_POWER, EXT_POWER, TARGET_IO. All 17 sheets healthy; 16 of 17 titleblocks still blank (known non-blocking; CLI `sch titleblock --data` still must not be used).
- Risks/next: confirm U55 is B2 stepping (RP2040-E5 applies to this hub-connected USB device; B0/B1 need the Pico workaround and LCD_RST moved from GPIO15 to GPIO29); QFN-56 EPAD reflow/thermal vias; 29/30 GPIO fully used so v0.8 extras (UART handshake, TXU OEs, J14 SPI, J12 BOOT/GOOD, TRIG) need a scope freeze or more GPIO; TARGET_IO must close 30 single-ended nets; bare RP2040 adds ~15 parts and assembly difficulty vs the Stamp.

## Unreleased — USB hub / DFP and FT4232H bridge schematics (2026-12-31)

- Added `USB_HUB_BRIDGE` (44 parts / 163 connections): GL852G-HHY60 four-port USB 2.0 hub with upstream `USB_ISO_DP/DM`, P1→FT4232H (`FT_USB_DP/DM`), P2→RP2040 (`RP_USB_DP/DM`), P3→J3 and P4→J4; 680Ω RREF, 12MHz crystal with 12pF loads, 24C02 EEPROM on SDA/SCL (pin22/pin14, so PWREN1# is unavailable), 10k/100k straps (self-powered, gang mode, OVCUR2# enabled), 10k RESET# pull-up + 1µF, 10µF+0.1µF on +5V_ISO and 4.7µF + 0.1µF×4 on the internal 3.3V rail. Two isolated USB-C 16P DFP ports J3/J4 with 56kΩ CC Rp to +3V3, TPS2553DBVR power switches (49.9kΩ ILIM → 520mA typ, 475–565mA), 100µF/10V + 0.1µF + 1kΩ bleed per VBUS, shared `DFP_PWR_EN` (100kΩ pull-up to +5V_ISO, default on), wired-OR open-drain fault to `DFP_FAULT_N`/GL852G OVCUR1# (10kΩ to +3V3), and USBLC6-2SC6 ESD on D+/D−/VBUS. Verified: pin-by-pin netlist 0 mismatch, `sch check` 0 electrical/geometric findings (`missing-titleblock` only), non-strict `sch gate` PASS, zone plan `fits=true` and 0 conflicts, save `saved:true`, `doc reload` 44 parts/163 wires/0 mismatch.
- Added `USB_BRIDGE` (28 parts / 109 connections): FT4232HL-TRAY LQFP-64 (C3230836; C56742's library symbol is incomplete at 23 pins) with 12MHz crystal (12pF for the 8pF crystal), 12kΩ REF, 10kΩ+0.1µF reset, 0.1µF/4.7µF VCCIO and VREGIN decoupling, 600Ω beads for VPHY/VPLL, VREGOUT→VCORE 3.3µF+2×0.1µF, 93LC56BT/SN EEPROM (C2061207; C1350786 symbol pinout was wrong) with 2.2kΩ/10kΩ network. Channel maps: CH A ADBUS0–5 → `JTAG_TCK/TDI/TDO/TMS/nTRST/nSRST`; CH B BDBUS0/1 → `CHB_TXD/RXD` (SWO/aux UART); CH C CDBUS0–7 → `CHC_*` 8-wire RS232; CH D DDBUS0–2 → `CHD_TXD/RXD/RTS`; 17 unused pins explicitly NC. FT4232H defaults to four UARTs, so CH A MPSSE requires a programmed EEPROM (blank → 0403:6011 quad UART, no serial). Verified: netlist 0 mismatch, check 0 electrical findings, non-strict gate PASS, zone `fits=true`, save `saved:true`, reload 28 parts/109 wires/0 mismatch.
- Project-level cross-page netlist confirms the old 12 single-ended warnings are closed: `USB_ISO_DP/DM` (U34+U47), `FT_USB_DP/DM` (U47+U48), all 8 `CHC_*` nets and `CHD_TXD/RXD/RTS` (U30/U32/JP10–JP11+U48), with `+5V_ISO` now 14 pins. Project DRC is **26 expected `SHOWDANDLING` warnings**: UI 12, INPUT_GPIO_ISO 4, new `JTAG_*`/`CHB_TXD/RXD` 8 pending TARGET_IO, and `RP_USB_DP/DM` 2 pending MCU. All 16 schematic sheets are healthy; 15 of 16 titleblocks remain blank (known non-blocking; never use CLI `sch titleblock --data`).
- S0 is now 16 pages with 13 completed; remaining pages: TARGET_POWER, EXT_POWER, TARGET_IO, plus a new planned `MCU` page (RP2040 + W25Q16JV + MCP23017). The v0.8 Solder Party RP2040 Stamp is not in the EasyEDA library, so the MCU page will use a bare RP2040; the tentative 29-GPIO map, MCP23017 0x20 port-B allocation, firmware pin changes and scope/RP2040-E5 risks are recorded in [hardware/MCU_PLAN.md](hardware/MCU_PLAN.md) (not yet placed). Hub EEPROM contents (P1/P2 non-removable, P3/P4 removable) and FTDI EEPROM programming remain ATE/first-article tasks; `+5V_ISO` and `+3V3` sources are still pending TARGET_POWER. Dense 0.5mm-pitch FT4232H/GL852G symbols have visually tight net labels but 0 netlist/geometry mismatches.

## Unreleased — POWER_5V (LM5176 5V/8A buck-boost) schematic (2026-12-31)

- Added `POWER_5V` (45 parts / 140 connections): LM5176PWPT four-switch synchronous buck-boost from `VIN_SYS` 5–15V to `+5V`/8A, 300kHz. Power stage: input half-bridge Q43/Q44, output half-bridge Q45/Q46 (four CSD18540Q5B 60V/205A/2.6mΩ), L40 4.7µH/25.4A, R180 8mΩ/3W 2512 with Kelvin CS/CSG (R190/R191 100Ω + C235 47pF). Feedback 105k/20k to 5.0V; UVLO R181 100k/R182 43.2k (~4.25V turn-on, ~0.3V hysteresis); RT 27.4k, MODE 93.1k (CCM + hiccup), SLOPE 220pF, SS 0.1µF (~16ms), COMP 3.32k/82nF/2.2nF (initial values, EVT tune). Bootstrap D41/D42 + 0.1µF; VCC 1µF + 0.1µF; BIAS tied to +5V; ISNS± shorted to GND_HOST (average current limit disabled); PGOOD NC. Input caps 4×10µF/35V + 100µF/25V + 100nF; output caps 4×100µF/10V + 2×220µF/6.3V + 2×100nF (~840µF nominal).
- Verified: pin-by-pin netlist comparison 0 mismatch; `sch check` 0 electrical/geometric findings (only `missing-titleblock`); non-strict `sch gate` PASS; zone plan clean and `fits=true`; save returned `saved:true`; `doc reload` restored 45 parts / 140 wires / 26 nets with 0 mismatches. Exported project netlist confirmed `+5V` (24 pins, including U34/U37/U42 and POWER_5V) and `VIN_SYS` (15 pins, including R148/U33 and POWER_5V) cross-page connectivity. Project DRC stays at 28 expected `SHOWDANDLING` cross-page warnings; all remaining are pending USB_HUB_BRIDGE.
- S0 is now 15 pages with 11 completed; remaining schematic pages: TARGET_POWER, EXT_POWER, USB_HUB_BRIDGE, TARGET_IO. `POWER_5V` sheet reference is healthy; titleblock fields remain blank (no `sch titleblock --data` use). Remaining risks: compensation/RSENSE/UVLO EVT tuning, VSON MOSFET thermal vias/reflow, L40 mechanical/thermal fit on 180×120mm, 5V-only input current/power budget.

## Unreleased — input power pages and sheet-reference repair (2026-12-31)

- Added three schematic pages replacing the original single `POWER_INPUT` scope, and updated S0 to 14 pages:
  - `POWER_INPUT` (14 parts / 66 connections): J1 DATA+PD and J2 PD POWER, each with SMBJ18A TVS and 10µF/35V + 100nF; U40/U44 CH224A request 15V via CFG1–56k 1%–GND. CH224K was rejected because its VBUS absolute maximum is 13.5V; CH224A VHV/VBUS/CC are rated 32V. J1 D+/D− go to `USB_UP_DP/DM` and CH224A DP/DM; J2 DP/DN go to U44.
  - `POWER_ORING` (18 parts / 62 connections): U41+Q40 DATA always-on LTC4359 ideal diode; U45+Q41/Q42 PD back-to-back N-MOS with Q42 as load switch; D40 12V VGS clamp; R157/R158/C212 gate soft-start; R159 100k pull-up to `VBUS_PD`; F1 SC30-400 4A/30V PTC; C208–C211 on `VIN_DIODE`; `VIN_DIODE → F1 → VIN_OR`.
  - `INPUT_PRIORITY` (30 parts / 75 connections): U42 LM339DR thresholds DATA<8.5V (C1), PD>4.3V (C2), DATA>4.5V (C3), PD>8.5V (C4), 0.708V Vref and 2.2M positive feedback (~0.1V hysteresis); U43 SN74LVC1G09 open-drain AND enables U45 via `PD_SHDN` (open-drain/Ioff allows cold start via R159).
- All three pages verified by pin-by-pin netlist comparison (0 mismatches), `sch check` 0 electrical findings, non-strict `sch gate` PASS; project-wide DRC dropped from 34 to 28 expected `SHOWDANDLING` cross-page warnings (remaining: UI 12, SERIAL_RS232 8, SERIAL_RS485 2, INPUT_GPIO_ISO 4, USB_ISOLATION 2; pending USB_HUB_BRIDGE). New pages use 20-unit stubs + native net labels; `bridge-check` label-terminated stub warnings are documented as a tool limitation.
- Identified and repaired the real cause of the recent save failures: CLI `sch titleblock --data` writes had corrupted `Drawing-Symbol_A4` sheet references on 8 pages (`POWER_ORING`, `INPUT_PRIORITY`, UI, SERIAL_RS232, SERIAL_BUS, USB_ISOLATION, INPUT_TELEMETRY, INPUT_GPIO_ISO), producing `$10I1/$13I1/$14I1` property errors and “保存失败”. Deleted each corrupted sheet with `sch prim-delete --allow-sheet` and re-placed `Drawing-Symbol_A4` at (0,0). All 14 sheet references are now healthy; local `.esch2` saving is restored (`POWER_INPUT` save returned `saved:true`; reload verified 66 wires and matching netlist). Titleblock fields are blank on 13 pages (SERIAL_RS485 retains old values) and `missing-titleblock` is a known non-blocking warning; do not use `sch titleblock --data` until the platform write path is fixed.
- Remaining work: LM5176 5V/8A stage (new `POWER_5V` page), TARGET_POWER, EXT_POWER, USB_HUB_BRIDGE, TARGET_IO, PCB netlist import/placement/pours/routing.

## Unreleased — PCB stackup layer types applied (2026-12-31)

- Applied the proposed 6-layer stackup to PCB1: Inner1/Inner2/Inner4 changed from SIGNAL to PLANE, Inner3 remains SIGNAL; verified via `pcb layers` after `doc reload`. Board outline 180×120mm and 4×M3 mounting holes unchanged. No netlist import, copper pours, ground/power split or isolation keep-out yet.
- Updated `hardware/STACKUP.md` to "partially applied"; remaining work is network import, split copper regions, isolation keep-out/slot and fab stackup sign-off.

## Unreleased — USB isolation and input telemetry schematics (2026-12-31)

- Completed `USB_ISOLATION`: ISOUSB211 USB 2.0 HS isolator with host +5V/GND_HOST and target +5V_ISO/GND supplies, V3P3/V1P8/VBUS decoupling, EQ=00, CDP disabled, upstream/downstream USB nets. 13 parts, 50 connections; `sch check` 0, bridge 0, non-strict `sch gate` PASS.
- Split input telemetry into `INPUT_TELEMETRY` (INA226 U33 @0x41 across R148 10mΩ VIN_OR/VIN_SYS, ISO1540 I²C isolation with 2.2k pull-ups both sides, AMS1117-3.3 host LDO from +5V; 13 parts/41 connections) and `INPUT_GPIO_ISO` (ISO7740 4-forward-channel isolator for C1–C4 → IN_C1–C4; 3 parts/19 connections).
- Hardware page count is now 12 (S0 spec updated, 0 error/0 warn); seven pages pass check/bridge/non-strict gate. Project-wide DRC is 34 `SHOWDANDLING` cross-page warnings pending USB_HUB_BRIDGE and POWER_INPUT.
- Verified after reopen: restored valid titleblock structure from d37b798 after an earlier direct-file titleblock edit broke it; CLI titleblock values remain session-only. EasyEDA `sch save` returns saved:false with local SQLITE_CANTOPEN (branches//thumbs) and invalid-reference auto-repair warnings, but page files are written to disk (timestamps and readbacks confirmed). Titleblock re-application and project-metadata cleanup remain.

## Unreleased — Host-testable board composition layer (2026-12-31)

- Added `udb_board.{h,c}` composing the INA226 (target, input/PD), INA228 (external high/low range) and MCP23017 (J12 ctrl GPIO) drivers behind a caller-supplied configuration (bus, addresses, shunts, max currents, ADC ranges, ctrl port); no pins/addresses are hardcoded and nothing is wired into `hal_pico.c`.
- Semantics: full init-status/optional-role policy, HAL-shaped measurement routing by channel/range, no partial samples on error, negative/over-max current rejected as RANGE, target/pd report range HIGH, ext selects the INA228 matched to the requested range; ctrl GPIO shadows IODIR/OLAT, preserves latches, refuses writes to inputs, reads OLAT for outputs and GPIO pin levels for inputs.
- Added 17 board-layer C cases → **83 driver/board cases, 148 firmware tests OK** (63 protocol + 83 + 2 sanity); ASan/UBSan and RP2040 build pass; `hal_pico.c` and `udb_core.c` unchanged. On-device `measure.read`/ctrl GPIO still return `E_HW` until the future I²C backend + board config are wired.
- Hardware remains blocked: desktop session still locked and EasyEDA connector window absent for the third consecutive round; no schematic/PCB work possible this round.

## Unreleased — INA228 driver and titleblock file persistence (2026-12-31)

- Added host-testable **INA228** driver (`udb_ina228.{h,c}`) based on TI SLYS021A: ID check (manufacturer 0x5449, DIEID 0x228x), CONFIG/ADC_CONFIG validation and encoding, SHUNT_CAL calibration (×4 for ADCRANGE=1), 20-bit-aligned VSHUNT/VBUS/CURRENT reads, 24-bit unsigned POWER, 16-bit DIETEMP, 40-bit ENERGY/CHARGE; extends `udb_i2c` with 24/40-bit helpers. 29 new C cases → **66 driver cases, 131 firmware tests OK**; ASan/UBSan and RP2040 build pass. Not wired into `hal_pico.c`; no hardware-run claims.
- INA228 limits documented: whole-µA CURRENT_LSB only (sub-µA and SHUNT_CAL >32767 configs rejected), no soft reset/RSTACC/CONVDLY/TEMPCOMP/alerts/conversion-ready polling; UDB-1 1Ω low-range monitor should use ADCRANGE=0.
- Persisted titleblock `Name`/`Drawed`/`Description` directly in the `.esch2` page files for UI and the three serial pages (12 ATTR records), because CLI titleblock writes were session-only. File diff is limited to those ATTR values; EasyEDA reopen verification is still pending because the connector window is disconnected and the desktop is locked.
- EasyEDA hardware work remains blocked at this point: no connected window after the screen lock; next hardware round must reopen/reload UDB-1, verify the patched titleblocks and page `sch check`, then continue with the remaining schematic pages and PCB stackup/import.

## Unreleased — I2C driver groundwork and one-command checks (2026-12-31)

- Added host-testable firmware I²C groundwork: `udb_i2c` bus abstraction + big-endian register helpers, `udb_ina226` (config, ID check, calibration, bus/shunt voltage, signed current, power), and `udb_mcp23017` (bank-0 init, direction, pull-ups, output latches, GPIO/input reads on both ports).
- Added deterministic fake I²C bus + 37 C driver cases (`tests/driver_tests.c`, `fake_i2c.c`) exposed as Python tests (`test_drivers.py`); `make -C firmware test` now reports 37 driver cases + 102 Python tests. ASan/UBSan run of the driver binary passed; drivers compile into the RP2040 target but are **not wired into `hal_pico.c`** (no pin/address assumptions). On-device `measure.read` and `ctrl` GPIO still return `E_HW`.
- Added root `Makefile` with `make test` (firmware tests + udbctl 215 tests + S0 spec validation) and `make check`; README documents the one-command self-check.
- RP2040 build rebuilt from clean: `[109/109] Linking CXX executable firmware.elf`; ELF/UF2 artifacts unchanged in size because unreferenced drivers are not linked into the HAL path. No hardware validation claims.

## Unreleased — PCB stackup/isolation plan (proposal, 2026-12-31)

- Added [hardware/STACKUP.md](hardware/STACKUP.md): proposed 6-layer split-ground stackup per S0 (`GND_HOST / PWR / SIG / GND_TARGET`), ≥10mm no-copper isolation band goal (v0.9.2 minimum ≥8mm), net naming rules (`GND` = target-side isolated ground; `GND_HOST`/`+3V3_HOST` for host side; no merging), USB HS/30W/8A/5A layout rules, and PCB implementation checklist.
- Status is proposal only: PCB1 inner layers remain SIGNAL, no netlist imported, no pours/slots/keep-outs applied yet. Titleblock persistence and EasyEDA window recovery are tracked in `hardware/README.md`.

## Unreleased — Serial subsystem schematics complete (2026-12-31)

- Split the dense serial page into three A4 pages: `SERIAL_RS232`, `SERIAL_RS485`, `SERIAL_BUS` (S0 spec now 10 pages, still 0 error / 0 warn).
- **SERIAL_RS232**: TRSF3243E + DB9 male DTE full 9-wire on FT4232H CH C; 10 parts, 55 connections, 26 nets; unused outputs ROUT2B/INVALID# parked with 100k (R133/R134). `sch check` 0, bridge 0, `sch gate` PASS.
- **SERIAL_RS485**: THVD1426 half-duplex (auto-direction) + ADM3491 full-duplex on CH D; JP10–JP15 6-position jumper block selects CH D and bus together; DE from CHD_RTS with 100k pull-down; NC pins parked via 100k; 15 parts, 54 connections, 22 nets. `sch check` 0, bridge 0, `sch gate` PASS.
- **SERIAL_BUS**: 5-pin 5.08mm terminal, 2× SM712 TVS, 10Ω pulse resistors, switchable 120Ω termination (JP16/JP17, default OFF), 560Ω fail-safe bias and 10k parking; 15 parts, 35 connections, 14 nets. `sch check` 0, bridge 0, `sch gate` PASS.
- Page rules/notes/titleblock added; clusters clean; connection specs committed under `.easyeda/`.
- Project-wide DRC is 22 `SHOWDANDLING` warnings (UI 12 + CHC_* 8 + CHD_TXD/CHD_RXD 2), all expected cross-page single-pin nets pending USB_HUB_BRIDGE. Strict gate therefore remains FAIL until that page is built; non-strict gate passes on all four completed pages.
- Not yet hardware-validated: full-duplex mode switch is a 6-jumper block (not a ganged switch), power-off switching required; terminal/TVS/pulse resistors are design choices for EVT; USB Hub/Bridge and remaining power/IO pages still open.
- Caveat: EasyEDA's title-block `Name`/`Drawed`/`Description` values were applied in the live session but do not appear in the exported `.esch2` data (already true for the UI page); re-apply via `sch titleblock` after reopening the project. Zone frames, notes, nets and pages persisted. The EasyEDA connector window disconnected while saving at the end of this round, so reopened-page checks are still required.

## Unreleased — Host/firmware protocol reconciliation (2026-12-31)

- Reconciled `software/udbctl/` with the committed firmware core as canonical: malformed requests return `id: 0`, unknown request args are ignored, 1024-byte lines and blank-line handling match, wire channels are `pd` (CLI accepts `input` as an alias), `measure.read` uses `ceil(duration/interval)` samples and nested `avg/min/max/last`, cycle defaults are `off_ms=100`/`settle_ms=0`, GPIO info shapes and telemetry scheduling match firmware.
- Added external-process transport backend (`--device process --process-cmd CMD`) so the same host client/render/CSV path can drive `firmware/build-host/udb_host` without serial hardware.
- Added 12 firmware-interop tests (`tests/test_firmware_interop.py`) covering info, target set/on/off/cycle, measure, PD, ext auto-range, telemetry with `@advance`, GPIO, extension rejection, CLI/CSV, and the `boot_current.yaml` recipe against the firmware harness; they skip cleanly with a build instruction when the harness is absent.
- Host suite now **215 tests OK** (12 interop tests included); compileall and `git diff --check` clean. Simulator retains documented additive features (`sim.set`, `fault.clear`, input-source model, state files) while shared wire behavior follows the firmware.
- Still no hardware run: serial backend and UDB-1 power-stage/INA/MCP23017 drivers remain unvalidated.

## Unreleased — Firmware and host tooling milestone 1 (2026-12-31)

- Added `firmware/` RP2040 Pico SDK project: shared UDB-CTL JSONL core (`src/udb_core.c`), strict zero-heap JSON reader, mock HAL + host harness, RP2040 HAL/USB-CDC skeleton, and 63 `unittest` cases. Commands: `info`, `power.target.set/on/off/cycle`, `power.ext.on/off/cycle`, `power.ext.range.set`, `measure.read`, `gpio.config/write/read`, `telemetry.start/stop`. Builds `firmware.elf` (713 KB) and `firmware.uf2` (102 KB) with Pico SDK 2.3.1 + Arm GNU Toolchain 15.3 (Homebrew GCC lacks newlib).
- Added `software/udbctl/` Python host CLI/library, JSONL server + serial transport, deterministic device simulator with state persistence, CSV/telemetry capture, YAML recipe runner, examples, and 180 `unittest` cases. `python3 -m udbctl demo` completes 15 steps.
- Both milestones pass from a clean re-run: `make -C firmware test` (63 tests OK), `make -C firmware firmware` (up-to-date, ELF/UF2 verified), `python3 -m unittest discover -s tests` (180 tests OK).
- Deliberately limited: no hardware run, no real INA/MCP23017/power-stage drivers, no CMSIS-DAP/UI, no SPI/I2C/boot/trigger/buzzer/macros. Firmware and simulator were built independently and differ in a few protocol details (`measure.read` sample-count formula, `input` vs `pd` telemetry field, cycle defaults, error-frame `id`, simulator-only `sim.set`/`fault.clear`); reconcile before serial/hardware integration.
- Build outputs (`firmware/build*`, `__pycache__`) are ignored and not committed.

## Unreleased — Hardware development started (2026-12-31)

- Created EasyEDA Pro project `hardware/UDB-1/UDB-1.eprj3` (eprj3, Git-friendly); 8 A4 schematic pages: POWER_INPUT, TARGET_POWER, EXT_POWER, USB_ISOLATION, USB_HUB_BRIDGE, SERIAL, TARGET_IO, UI.
- S0 design spec: `.easyeda/s0-UDB-1.json`; `easyeda spec validate` 0 errors.
- **UI page complete**: 13 parts (J16 1×8 TFT header, SW1–SW5, BZ1, Q21/D21, R146/R147, C160/C161), 33 nets; `sch check` 0 findings, bridge-check 0; `sch gate` PASS (non-strict). Strict gate has 12 expected cross-page single-pin DRC warnings (KEY_*, LCD_*, BUZZER_CTRL), to clear when other pages are wired.
- UI design choices: 5 keys use MCP23017 internal pull-ups; no 10k external pull-ups; no SPI series resistors on this page (EVT/SI decision); 2.0″ TFT backlight BLK is treated as logic input (module must have onboard backlight driver).
- PCB foundation: board outline 180×120mm (7086.6×4724.4 mil), 6 copper layers, 4×M3 mounting holes (310mil inset ≈7.87mm; 8mm target rounded to 10mil grid). No schematic netlist imported yet.
- Remaining pages and PCB routing are under development.

## v0.9.2 — 2026-12-31

**机械接口：4×M3 孔位优先 + 5×香蕉 3+2 + 2.0″ TFT 螺柱加高。**

- 4×M3 定位孔保留：中心距边 8mm，坐标 (8,8)/(172,8)/(8,112)/(172,112)mm，孔距 164×104mm；Ø3.2 成品孔 / Ø7 禁布（暂定 NPTH）。
- 右侧 5×4mm 香蕉由单排改 3+2 两排：上行 IN+/IN−/GND，下行 OUT+/OUT−；右缘连接器总高 82mm，孔间净空 97mm；下边间隙收紧至 6mm。
- 2.0″ TFT 用 4×M2.5 铜柱加高：H=10mm 默认（8–15mm 可调）；屏下器件 ≤8mm；5 键在屏外；4×M3 与显示铜柱独立；外壳顶面仍目标 <32mm。
- BOM 33 → 34 行，新增“显示安装件”（4×M2.5 铜柱/螺钉）。
- 文件：[机械接口 v0.9.2](out/UDB-1_机械接口_v0.9.2.pdf)、[BOM v0.9.2](out/UDB-1_关键BOM_v0.9.2.xlsx)、[CSV](out/UDB-1_关键BOM_v0.9.2.csv)、[侧视图](out/figures/fig9c_display_standoff_side.png)。

## v0.9.1 — 2026-12-31

**机械接口：孔位优先初版。** 4×M3、5×香蕉 3+2、右缘 82mm/孔间 97mm；后被 v0.9.2 的显示螺柱加高取代。文件：[机械接口 v0.9.1](out/UDB-1_机械接口_v0.9.1.pdf)、[BOM v0.9.1](out/UDB-1_关键BOM_v0.9.1.xlsx)。

## v0.9 — 2026-12-31

**显示/UI 升级。**

- 1.3″ 128×64 OLED → **2.0″ 240×320 IPS TFT**（ST7789V，SPI，3.3V，无触摸）；像素约 9.4×，5 按键/蜂鸣器/本地宏保留；UI 仪表盘、页面、趋势/日志。
- 4×M3 定位孔保留与外壳接口；180×120mm 不变；成本约 US$240–370/套（较 v0.8 +US$5–10）。
- 文件：[升级基线 v0.9](out/UDB-1_升级基线_v0.9.pdf)、[BOM v0.9](out/UDB-1_关键BOM_v0.9.xlsx)、[UI 概念](out/figures/fig9a_ui_dashboard.png)。

## v0.8 — 2026-12-30

**电源、外供与 1.2V/全双工升级。**

- 目标供电 2A 连续 / 3A 限流：30W 5V/6A 隔离、LM5176 5V/8A、eFuse 3A、TPS22975 6A、PTC 4A hold、1.8V/3.3V 3A 级稳压。
- 外供 0–30V / 5A：5A 高边/保险/香蕉、10mΩ 高量程、1Ω/50mA 低量程、自动量程 30/20mA。
- 1.2V 全目标接口：JTAG/SWD、2×TTL、目标控制、扩展口；约 15 颗 TXU、TCA39306×2 低/高 I²C 路径 + SW10。
- 全双工 RS485/RS422：共用 CH D 与 5-pin 端子；THVD1426 半双工 12Mbps / ADM3491 全双工 10Mbps，硬件二选一；SWO 仍在 CH B。
- 180×120mm；整板隔离；成本约 US$235–360/套（较 v0.7 +US$40–70）。
- 文件：[升级基线 v0.8](out/UDB-1_升级基线_v0.8.pdf)、[BOM v0.8](out/UDB-1_关键BOM_v0.8.xlsx)、[全双工/1.2V图](out/figures/fig7a_input_power_isolated.png)。

## v0.7 — 2026-12-30

**输入优先/隔离遥测修正。**

- LTC4417 → LTC4359×2 + LM339 比较器 + 背靠背 N-MOS；消除 256ms 掉电窗口。
- ISO1540 + ISO7741 + 主机侧 3.3V LDO；主机侧输入遥测保留并隔离；ISOUSB211 上游改 5V 母线。
- 自动量程先高量程、旁路方向；DFP 泄放；5V-only 降载。
- 文件：[修正基线 v0.7](out/UDB-1_修正基线_v0.7.pdf)、[BOM v0.7](out/UDB-1_关键BOM_v0.7.xlsx)、[输入优先/隔离图](out/figures/fig7a_input_power_isolated.png)。

## v0.6 — 2026-12-30

**双 USB-C PD 优先、手焊友好、160×110mm。**

- J1 DATA+PD 优先、J2 PD POWER 备用；LTC4417 三输入优先；LM5176 5V/4A；RP2040 Stamp；GL852G-60 SSOP-28；FT4232H LQFP-64；160×110mm；BOM 27 行。
- 文件：[修订基线 v0.6](out/UDB-1_修订基线_v0.6.pdf)、[BOM v0.6](out/UDB-1_关键BOM_v0.6.xlsx)、[架构图](out/figures/fig6a_host_power.png)、[160×110布局](out/figures/fig6b_floorplan_160x110.png)。

## v0.5 — 2026-12-30

**详细设计基线。**

- 固定 4×USB-C、4 口 Hub、FT4232H 通道分配、RP2040 控制通道、150×100mm、目标 1A/2A、PD 15V/3A、自动量程。
- 给出连接器/USB-C/JTAG/SWD/TTL/RS232/RS485/目标控制/扩展/TRIG/电源引脚；UDB-CTL JSONL 协议、CLI/YAML、关键 BOM。
- 文件：[详细设计基线 v0.5](out/UDB-1_详细设计基线_v0.5.pdf)、[BOM v0.5](out/UDB-1_关键BOM_v0.5.xlsx)、[150×100布局](out/figures/fig5a_floorplan.png)。

## v0.4 — 2026-12-30

**架构冻结版。** 全 USB-C、4 口 Hub、取消 FT232RNL、SWO 改 FT4232H CH B、SPI/I²C/GPIO 改 RP2040、150×100mm。文件：[方案 v0.4](out/UDB-1_通用调试板方案_v0.4.pdf)。

## v0.3 / v0.2 / v0.1 — 2026-12-30

- v0.3：双 USB-C、PD、1A 目标、自动量程、蜂鸣器、160×105mm；[方案 v0.3](out/UDB-1_通用调试板方案_v0.3.pdf)。
- v0.2：单板全集成、目标控制、OLED、自动化；[方案 v0.2](out/UDB-1_通用调试板方案_v0.2.pdf)。
- v0.1：首版方案建议书；[方案 v0.1](out/UDB-1_通用调试板方案_v0.1.pdf)。
