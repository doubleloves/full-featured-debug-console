"""In-process UDB-CTL device simulator.

The simulator is a faithful, deterministic model of the documented core
commands. It is used in three ways:

* directly as a Python object (unit tests, library use);
* behind :mod:`udbctl.server` to speak JSONL on stdin/stdout;
* through the CLI as the default ``--device sim`` backend.

It intentionally models only the documented behaviour (plus a small, clearly
marked simulator-only ``sim.set`` control command used to vary the simulated
electrical environment and to inject faults). It does not touch hardware.

Shared protocol behavior follows the committed firmware core
(``firmware/src/udb_core.c`` and ``firmware/README.md``), which is canonical:

* request ids 1..4294967295; malformed requests/invalid ids get id 0; unknown
  request args are ignored; max line length 1024 bytes;
* target: 1800/3300/5000 mV, ``ilim_ma`` 500-3000 mA, default 2000 mA;
* cycle defaults: off_ms 100, settle_ms 0 (actual elapsed timings reported);
* external supply: 0-30 V / 5 A; auto range 30/20 mA hysteresis, adapts only
  while ext is ON, starts HIGH, switches after the sample (no dwell); the
  simulated LOW range clamps at 50 mA and HIGH at 5000 mA;
* ``measure.read`` sampling: ceil(duration/interval) samples; nested
  avg/min/max/last result; ext adds range/range_mode/range_switches;
* telemetry data keys are target/ext/pd (no input key); channels are
  target/ext/pd; this host also accepts "input" as a local alias for "pd";
* SOURCE: OFF / INT / EXT mechanical switch (default OFF); outputs forced off
  when not selected; SOURCE itself is changed only through simulator controls.

Shared firmware behavior: target/ext software overcurrent faults and
``fault.clear`` (the simulator trips from its load model; firmware samples the
INA channels). Simulator-only additions: external VTREF injection, the
input-source model (``info.input``), persistent state files, and the
``sim.set`` command. They are additive and do not change the canonical shared
responses for normal operation.
"""

from __future__ import annotations

import json
import os
import sys
import time
from collections import deque
from typing import Any, Callable, Mapping

from .protocol import (
    E_ARG,
    E_HW,
    E_RANGE,
    E_SAFETY,
    E_STATE,
    E_UNKNOWN,
    PROTOCOL_NAME,
    ProtocolError,
    error_response,
    event_message,
    mean_int,
    milliwatts,
    normalize_channel,
    normalize_channels,
    ok_response,
    reject_unknown_keys,
    require_enum,
    require_int,
    validate_request,
)

# ---------------------------------------------------------------------------
# Documented limits / defaults
# ---------------------------------------------------------------------------

FW_VERSION = "0.1.0-sim"  # firmware baseline 0.1.0, simulator suffix
HW_NAME = "UDB-1-sim"
DEFAULT_SERIAL = "UDB1-SIM-0001"

SOURCE_CHOICES = ("off", "int", "ext")
SOURCE_DEFAULT = "off"  # v0.5: SOURCE is a mechanical switch, default OFF
TARGET_MV_CHOICES = (1800, 3300, 5000)
TARGET_MV_DEFAULT = 3300
TARGET_ILIM_MIN = 500
TARGET_ILIM_MAX = 3000
TARGET_ILIM_DEFAULT = 2000

CYCLE_OFF_MIN, CYCLE_OFF_MAX, CYCLE_OFF_DEFAULT = 50, 5000, 100
CYCLE_SETTLE_MIN, CYCLE_SETTLE_MAX, CYCLE_SETTLE_DEFAULT = 0, 2000, 0

EXT_SUPPLY_MAX_MV = 30000
EXT_CURRENT_MAX_MA = 5000  # high-range full scale / overcurrent threshold
EXT_SUPPLY_DEFAULT_MV = 5000
EXT_RANGE_LOW_LIMIT_MA = 50  # simulated LOW-range shunt clamp
EXT_RANGE_HIGH_LIMIT_MA = EXT_CURRENT_MAX_MA  # HIGH-range clamp
EXT_LOAD_SIM_MAX_MA = 8000  # simulator-only load knob (allows faults to be injected)
TARGET_LOAD_SIM_MAX_MA = 5000
EXTERNAL_VTREF_MAX_MV = 5500

# Firmware auto-range: adapts only while ext is ON; LOW->HIGH above 30 mA,
# HIGH->LOW below 20 mA. There is no dwell timer: the switch happens after the
# sample that observed the current (the sample itself reports the old range).
AUTO_RANGE_HIGH_MA = 30  # low -> high when sample current > 30 mA
AUTO_RANGE_LOW_MA = 20  # high -> low when sample current < 20 mA

MEASURE_DURATION_MIN, MEASURE_DURATION_MAX = 10, 60000
MEASURE_INTERVAL_MIN, MEASURE_INTERVAL_MAX = 10, 1000
MEASURE_INTERVAL_DEFAULT = 100

TELEMETRY_INTERVAL_MIN, TELEMETRY_INTERVAL_MAX = 50, 1000
RESET_PULSE_MIN, RESET_PULSE_MAX = 1, 5000
BUZZER_MS_MAX = 5000
BUZZER_HZ_MIN, BUZZER_HZ_MAX = 2000, 4000
BUZZER_HZ_DEFAULT = 2700

GPIO_PORTS = ("ctrl", "exp")
GPIO_CHANNELS = 4
GPIO_DIRS = ("in", "out")

INPUT_ACTIVES = ("data_hv", "pd_power", "data_5v", "none")
INPUT_DEFAULTS = {
    # data_hv/pd_power defaults match the firmware mock PD source (15 V / 500 mA);
    # the input-source model itself (data_hv/pd_power/data_5v/none) is a
    # simulator-only extension used by info.input and sim.set.
    "data_hv": (15000, 500),
    "pd_power": (15000, 500),
    "data_5v": (5000, 900),
    "none": (0, 0),
}
INPUT_VALID = {
    "data_hv": ["data_hv", "pd_power", "data_5v"],
    "pd_power": ["pd_power", "data_5v"],
    "data_5v": ["data_5v"],
    "none": [],
}
INPUT_MV_MAX = 30000
INPUT_MA_MAX = 5000

SIM_DEFAULTS = {
    # Electrical environment defaults mirror firmware's mock HAL defaults
    # (target 120 mA; ext 100 mA / 5000 mV; pd 15000 mV / 500 mA).
    "target_load_ma": 120,
    "ext_load_ma": 100,
    "ext_supply_mv": EXT_SUPPLY_DEFAULT_MV,
    "external_vtref_mv": 0,
    "input_active": "data_hv",
}

SIM_SET_KEYS = (
    "source",
    "target_load_ma",
    "ext_load_ma",
    "ext_supply_mv",
    "external_vtref_mv",
    "input",
    "gpio_input",
)

CAPABILITIES = [
    "info",
    "power.target.set",
    "power.target.on",
    "power.target.off",
    "power.target.cycle",
    "power.ext.on",
    "power.ext.off",
    "power.ext.cycle",
    "power.ext.range.set",
    "measure.read",
    "gpio.config",
    "gpio.write",
    "gpio.read",
    "telemetry.start",
    "telemetry.stop",
    "boot.set",
    "reset.pulse",
    "buzzer.beep",
    "selftest",
    # Simulator-only extensions appended after the canonical firmware list:
    "fault.clear",
    "sim.set",
]


class SimulatorStateError(Exception):
    """Raised when a persisted simulator state file cannot be used."""


def _valid_clock_pair(clock_ms, sleep_ms) -> None:
    if (clock_ms is None) != (sleep_ms is None):
        raise ValueError("clock_ms and sleep_ms must be provided together")


def _default_sleep(ms: float) -> None:
    time.sleep(ms / 1000.0)


class Simulator:
    """Deterministic UDB-CTL core simulator.

    Parameters with electrical meaning (``source``, simulated loads, input
    state, external VTREF) model the environment. ``clock_ms`` and ``sleep_ms``
    can be injected for deterministic tests; by default real monotonic time and
    real sleeping are used.
    """

    def __init__(
        self,
        *,
        source: str = SOURCE_DEFAULT,
        serial: str = DEFAULT_SERIAL,
        target_load_ma: int = SIM_DEFAULTS["target_load_ma"],
        ext_load_ma: int = SIM_DEFAULTS["ext_load_ma"],
        ext_supply_mv: int = SIM_DEFAULTS["ext_supply_mv"],
        input_active: str = SIM_DEFAULTS["input_active"],
        input_mv: int | None = None,
        input_ma: int | None = None,
        external_vtref_mv: int = SIM_DEFAULTS["external_vtref_mv"],
        target_mv: int = TARGET_MV_DEFAULT,
        target_ilim_ma: int = TARGET_ILIM_DEFAULT,
        clock_ms: Callable[[], float] | None = None,
        sleep_ms: Callable[[float], None] | None = None,
        state_file: str | os.PathLike[str] | None = None,
        fresh: bool = False,
    ) -> None:
        if source not in SOURCE_CHOICES:
            raise ValueError(f"source must be one of {SOURCE_CHOICES}")
        if input_active not in INPUT_ACTIVES:
            raise ValueError(f"input_active must be one of {INPUT_ACTIVES}")
        if not isinstance(serial, str) or not serial:
            raise ValueError("serial must be a non-empty string")
        if target_mv not in TARGET_MV_CHOICES:
            raise ValueError(f"target_mv must be one of {TARGET_MV_CHOICES}")
        if not (TARGET_ILIM_MIN <= target_ilim_ma <= TARGET_ILIM_MAX):
            raise ValueError(
                f"target_ilim_ma must be in {TARGET_ILIM_MIN}..{TARGET_ILIM_MAX}"
            )
        _check_range("target_load_ma", target_load_ma, 0, TARGET_LOAD_SIM_MAX_MA)
        _check_range("ext_load_ma", ext_load_ma, 0, EXT_LOAD_SIM_MAX_MA)
        _check_range("ext_supply_mv", ext_supply_mv, 0, EXT_SUPPLY_MAX_MV)
        _check_range(
            "external_vtref_mv", external_vtref_mv, 0, EXTERNAL_VTREF_MAX_MV
        )

        _valid_clock_pair(clock_ms, sleep_ms)
        if clock_ms is None:
            self._clock_ms = lambda: time.monotonic() * 1000.0
            self._sleep = _default_sleep
        else:
            self._clock_ms = clock_ms
            self._sleep = sleep_ms  # type: ignore[assignment]

        # --- environment (simulator-only configuration) -------------------
        self.serial = serial
        self.source = source
        self.target_load_ma = int(target_load_ma)
        self.ext_load_ma = int(ext_load_ma)
        self.ext_supply_mv = int(ext_supply_mv)
        self.external_vtref_mv = int(external_vtref_mv)
        self.input_active = input_active
        base_mv, base_ma = INPUT_DEFAULTS[input_active]
        if input_mv is not None:
            base_mv = int(input_mv)
        if input_ma is not None:
            base_ma = int(input_ma)
        _check_range("input_mv", base_mv, 0, INPUT_MV_MAX)
        _check_range("input_ma", base_ma, 0, INPUT_MA_MAX)
        if input_active == "none":
            base_mv = 0
            base_ma = 0
        self.input_mv = base_mv
        self.input_ma = base_ma

        # --- target supply -------------------------------------------------
        self.target_mv = int(target_mv)
        self.target_ilim_ma = int(target_ilim_ma)
        self.target_on = False
        self.target_fault: str | None = None
        # Last applied target-control straps (BOOT0/BOOT1).
        self.boot0 = False
        self.boot1 = False
        # Local buzzer beep deadline (transient; not persisted).
        self.buzzer_active = False
        self.buzzer_hz = 0
        self.buzzer_off_ms = 0.0

        # --- external supply path -----------------------------------------
        self.ext_on = False
        self.ext_range = "high"
        self.ext_range_mode = "auto"
        self.ext_fault: str | None = None

        # --- GPIO ----------------------------------------------------------
        self._gpio: dict[str, dict[str, list[Any]]] = {
            port: {
                "dirs": ["in"] * GPIO_CHANNELS,
                "out": [0] * GPIO_CHANNELS,
                "in": [0] * GPIO_CHANNELS,
            }
            for port in GPIO_PORTS
        }

        # --- telemetry -----------------------------------------------------
        self._telemetry: dict[str, Any] = {
            "active": False,
            "channels": [],
            "interval_ms": 0,
            "next_due_ms": None,
        }
        self._events: deque[dict[str, Any]] = deque()

        self._state_file = os.fspath(state_file) if state_file else None
        self._handlers: dict[str, Callable[[Mapping[str, Any]], Any]] = {
            "info": self._cmd_info,
            "power.target.set": self._cmd_power_target_set,
            "power.target.on": self._cmd_power_target_on,
            "power.target.off": self._cmd_power_target_off,
            "power.target.cycle": self._cmd_power_target_cycle,
            "power.ext.on": self._cmd_power_ext_on,
            "power.ext.off": self._cmd_power_ext_off,
            "power.ext.cycle": self._cmd_power_ext_cycle,
            "power.ext.range.set": self._cmd_power_ext_range_set,
            "measure.read": self._cmd_measure_read,
            "gpio.config": self._cmd_gpio_config,
            "gpio.write": self._cmd_gpio_write,
            "gpio.read": self._cmd_gpio_read,
            "telemetry.start": self._cmd_telemetry_start,
            "telemetry.stop": self._cmd_telemetry_stop,
            "boot.set": self._cmd_boot_set,
            "reset.pulse": self._cmd_reset_pulse,
            "buzzer.beep": self._cmd_buzzer_beep,
            "selftest": self._cmd_selftest,
            "fault.clear": self._cmd_fault_clear,
            "sim.set": self._cmd_sim_set,
        }

        if self._state_file and not fresh and os.path.exists(self._state_file):
            self._load_state()

    # ------------------------------------------------------------------
    # Time / events
    # ------------------------------------------------------------------

    def now_ms(self) -> float:
        return self._clock_ms()

    def next_deadline_ms(self) -> float | None:
        """Monotonic ms of the next telemetry sample, or None if inactive."""

        if self._telemetry["active"]:
            return self._telemetry["next_due_ms"]
        return None

    def _queue_power_state(self, ts_ms: int | None = None) -> None:
        self._events.append(
            event_message(
                "power.state",
                int(self._clock_ms()) if ts_ms is None else ts_ms,
                {
                    "source": self.source,
                    "target_on": self.target_on,
                    "target_mv": self.target_mv,
                    "target_ilim_ma": self.target_ilim_ma,
                    "ext_on": self.ext_on,
                    "ext_range": self.ext_range,
                    "ext_range_mode": self.ext_range_mode,
                },
            )
        )

    def _queue_fault(self, channel: str) -> None:
        self._events.append(
            event_message(
                "fault",
                int(self._clock_ms()),
                {
                    "code": "E_OVERCURRENT",
                    "channel": channel,
                    "latched": True,
                },
            )
        )

    def _queue_input_state(self) -> None:
        now = int(self._clock_ms())
        self._events.append(
            event_message(
                "input.state",
                now,
                {
                    "active": self.input_active,
                    "valid": list(INPUT_VALID[self.input_active]),
                    "ts_ms": now,
                },
            )
        )

    def _power_snapshot(self) -> tuple[Any, ...]:
        return (
            self.source,
            self.target_on,
            self.target_mv,
            self.target_ilim_ma,
            self.ext_on,
            self.ext_range,
            self.ext_range_mode,
        )

    # ------------------------------------------------------------------
    # Samples
    # ------------------------------------------------------------------

    def _sample_target(self) -> dict[str, int]:
        if not self.target_on:
            return {"mv": 0, "ma": 0, "mw": 0}
        return {
            "mv": self.target_mv,
            "ma": self.target_load_ma,
            "mw": milliwatts(self.target_mv, self.target_load_ma),
        }

    def _sample_pd(self) -> dict[str, int]:
        return {
            "mv": self.input_mv,
            "ma": self.input_ma,
            "mw": milliwatts(self.input_mv, self.input_ma),
        }

    def _sample_ext(self) -> dict[str, Any]:
        """Ext sample on the currently selected range (firmware mock model).

        The LOW range clamps at 50 mA and the HIGH range at 5000 mA. Switching
        is decided *after* the sample by :meth:`_auto_range_step`.
        """

        if not self.ext_on:
            return {"mv": 0, "ma": 0, "mw": 0, "range": self.ext_range}
        limit = (
            EXT_RANGE_LOW_LIMIT_MA
            if self.ext_range == "low"
            else EXT_RANGE_HIGH_LIMIT_MA
        )
        ma = min(self.ext_load_ma, limit)
        return {
            "mv": self.ext_supply_mv,
            "ma": ma,
            "mw": milliwatts(self.ext_supply_mv, ma),
            "range": self.ext_range,
        }

    def _ext_range_sample(self, range_name: str) -> dict[str, int]:
        """Ext sample on an explicitly named range without changing state."""

        if not self.ext_on:
            return {"mv": 0, "ma": 0, "mw": 0}
        limit = (
            EXT_RANGE_LOW_LIMIT_MA
            if range_name == "low"
            else EXT_RANGE_HIGH_LIMIT_MA
        )
        ma = min(self.ext_load_ma, limit)
        return {
            "mv": self.ext_supply_mv,
            "ma": ma,
            "mw": milliwatts(self.ext_supply_mv, ma),
        }

    def _auto_range_step(self, sample: Mapping[str, Any]) -> bool:
        """Apply firmware auto-range hysteresis after one ext sample.

        Only adapts while auto mode is active and the ext output is ON. The
        sample is on the old range; a switch takes effect for the next sample
        and queues a ``power.state`` event (after the sample event, if any).
        Returns True when the range changed.
        """

        if self.ext_range_mode != "auto" or not self.ext_on:
            return False
        wanted = self.ext_range
        if self.ext_range == "high" and sample["ma"] < AUTO_RANGE_LOW_MA:
            wanted = "low"
        elif self.ext_range == "low" and sample["ma"] > AUTO_RANGE_HIGH_MA:
            wanted = "high"
        if wanted == self.ext_range:
            return False
        self.ext_range = wanted
        self._queue_power_state()
        return True

    def _sample_channel(self, channel: str) -> dict[str, Any]:
        if channel == "target":
            return self._sample_target()
        if channel == "ext":
            return self._sample_ext()
        return self._sample_pd()

    def _input_result(self) -> dict[str, Any]:
        return {
            "active": self.input_active,
            "mv": self.input_mv,
            "ma": self.input_ma,
            "mw": milliwatts(self.input_mv, self.input_ma),
            "valid": list(INPUT_VALID[self.input_active]),
        }

    def _fault_view(self, fault: str | None) -> dict[str, Any] | None:
        if fault is None:
            return None
        return {"code": fault, "latched": True}

    # ------------------------------------------------------------------
    # Event draining / telemetry
    # ------------------------------------------------------------------

    def _telemetry_sample(self) -> tuple[dict[str, Any], dict[str, Any] | None]:
        """Build one firmware-shaped sample: data keys target/ext/pd only."""

        channels = self._telemetry["channels"]
        data: dict[str, Any] = {"target": None, "ext": None, "pd": None}
        ext_sample: dict[str, Any] | None = None
        if "target" in channels:
            data["target"] = self._sample_target()
        if "ext" in channels:
            ext_sample = self._sample_ext()
            data["ext"] = ext_sample
        if "pd" in channels:
            data["pd"] = self._sample_pd()
        return data, ext_sample

    def _generate_due_telemetry(self, now_ms: float) -> None:
        """Emit at most one due telemetry sample at the current tick time.

        Mirrors ``udb_core_tick``: a sample is taken when ``now >= next_due``
        and the next due time is ``now + interval``; missed slots are skipped,
        never burst-replayed. The ``telemetry.sample`` event is queued first,
        then an ext auto-range switch (if any) queues ``power.state``, matching
        firmware ordering. ``ts_ms`` is the tick time, not the stale due time.
        """

        telemetry = self._telemetry
        if not telemetry["active"] or telemetry["next_due_ms"] is None:
            return
        if telemetry["next_due_ms"] > now_ms + 1e-9:
            return
        data, ext_sample = self._telemetry_sample()
        self._events.append(
            event_message("telemetry.sample", int(now_ms), data)
        )
        if ext_sample is not None:
            self._auto_range_step(ext_sample)
        telemetry["next_due_ms"] = now_ms + telemetry["interval_ms"]

    def _sleep_and_pump(self, ms: float) -> None:
        """Wait in <=10 ms slices, ticking telemetry/SOURCE like firmware."""

        remaining = float(ms)
        while remaining > 0:
            chunk = min(remaining, 10.0)
            self._sleep(chunk)
            remaining -= chunk
            self._generate_due_telemetry(self._clock_ms())

    def drain_events(self) -> list[dict[str, Any]]:
        """Tick once and return all queued events.

        The JSONL server calls this on every loop iteration and wakes up at
        :meth:`next_deadline_ms`, so due telemetry is emitted close to its
        scheduled time while idle. A late call emits only one sample and skips
        missed slots, mirroring firmware.
        """

        self._generate_due_telemetry(self._clock_ms())
        events = list(self._events)
        self._events.clear()
        return events

    # ------------------------------------------------------------------
    # Request handling
    # ------------------------------------------------------------------

    def handle_request(self, request: Mapping[str, Any]) -> dict[str, Any]:
        """Validate, execute and envelope one request.

        Protocol-level failures are returned as error envelopes rather than
        raised, so the server loop never dies on a bad request.
        """

        try:
            req = validate_request(request)
        except ProtocolError as exc:
            return error_response(exc.request_id, exc.code, exc.message)

        try:
            handler = self._handlers.get(req["cmd"])
            if handler is None:
                raise ProtocolError(E_UNKNOWN, f"unknown command '{req['cmd']}'")
            result = handler(req["args"])
            response = ok_response(req["id"], result)
        except ProtocolError as exc:
            response = error_response(req["id"], exc.code, exc.message)
        except Exception as exc:  # defensive: never leak a traceback as a frame
            response = error_response(req["id"], E_HW, f"internal error: {exc}")

        if self._state_file:
            self._save_state()
        return response

    # ------------------------------------------------------------------
    # info
    # ------------------------------------------------------------------

    def _cmd_info(self, args: Mapping[str, Any]) -> dict[str, Any]:
        # Unknown args are ignored (firmware semantics).
        target: dict[str, Any] = {
            "mv": self.target_mv,
            "ilim_ma": self.target_ilim_ma,
            "on": self.target_on,
        }
        target_fault = self._fault_view(self.target_fault)
        if target_fault is not None:
            target["fault"] = target_fault  # simulator-only extension field
        ext: dict[str, Any] = {
            "on": self.ext_on,
            "range_mode": self.ext_range_mode,
            "range": self.ext_range,
        }
        ext_fault = self._fault_view(self.ext_fault)
        if ext_fault is not None:
            ext["fault"] = ext_fault  # simulator-only extension field
        return {
            # Canonical firmware-shaped fields:
            "fw": FW_VERSION,
            "protocol": PROTOCOL_NAME,
            "hw": HW_NAME,
            "serial": self.serial,
            "source": self.source,
            "target": target,
            "boot": {"boot0": self.boot0, "boot1": self.boot1},
            "buzzer": self._buzzer_view(),
            "ext": ext,
            "telemetry": {
                "active": self._telemetry["active"],
                "interval_ms": self._telemetry["interval_ms"] or 0,
                "channels": list(self._telemetry["channels"]),
            },
            "capabilities": list(CAPABILITIES),
            # Simulator-only additive fields (firmware-shaped hosts ignore them):
            "simulated": True,
            "input": self._input_result(),
            "vtref_mv": self.target_mv if self.target_on else self.external_vtref_mv,
        }

    # ------------------------------------------------------------------
    # Target supply
    # ------------------------------------------------------------------

    def _cmd_power_target_set(
        self, args: Mapping[str, Any]
    ) -> dict[str, Any]:
        # Unknown args are ignored (firmware semantics).
        if "mv" not in args:
            raise ProtocolError(E_ARG, "missing required argument 'mv'")
        mv = require_int(args, "mv")
        if mv not in TARGET_MV_CHOICES:
            raise ProtocolError(
                E_RANGE, "argument 'mv' must be one of: 1800, 3300, 5000"
            )
        ilim_ma = require_int(
            args,
            "ilim_ma",
            minimum=TARGET_ILIM_MIN,
            maximum=TARGET_ILIM_MAX,
            default=TARGET_ILIM_DEFAULT,
        )
        if self.target_on:
            raise ProtocolError(
                E_STATE,
                "target output is ON; turn it off before changing settings",
            )
        changed = mv != self.target_mv or ilim_ma != self.target_ilim_ma
        self.target_mv = mv
        self.target_ilim_ma = ilim_ma
        if changed:
            self._queue_power_state()
        return {"mv": mv, "ilim_ma": ilim_ma, "on": False}

    def _require_target_on_preconditions(self) -> None:
        if self.source != "int":
            raise ProtocolError(
                E_STATE,
                "target output requires SOURCE=INT "
                f"(current SOURCE={self.source.upper()})",
            )
        if self.target_fault:
            raise ProtocolError(
                E_STATE,
                "target fault is latched; remove the fault condition and run "
                "fault.clear",
            )
        if self.external_vtref_mv > 0:
            raise ProtocolError(
                E_SAFETY,
                f"external VTREF detected ({self.external_vtref_mv} mV); "
                "refusing to drive target",
            )
        if self.target_load_ma > self.target_ilim_ma:
            self.target_fault = "E_OVERCURRENT"
            self._queue_fault("target")
            raise ProtocolError(
                E_SAFETY,
                f"target overcurrent: simulated load {self.target_load_ma} mA "
                f"exceeds ilim {self.target_ilim_ma} mA; output latched OFF",
            )

    def _target_state_result(self, *, on: bool) -> dict[str, Any]:
        return {"mv": self.target_mv, "ilim_ma": self.target_ilim_ma, "on": on}

    def _cmd_power_target_on(self, args: Mapping[str, Any]) -> dict[str, Any]:
        if self.target_on:
            return self._target_state_result(on=True)
        self._require_target_on_preconditions()
        self.target_on = True
        self._queue_power_state()
        return self._target_state_result(on=True)

    def _cmd_power_target_off(self, args: Mapping[str, Any]) -> dict[str, Any]:
        if self.target_on:
            self.target_on = False
            self._queue_power_state()
        return self._target_state_result(on=False)

    def _cmd_power_target_cycle(
        self, args: Mapping[str, Any]
    ) -> dict[str, Any]:
        # Defaults follow firmware: off_ms 100, settle_ms 0.
        off_ms = require_int(
            args,
            "off_ms",
            minimum=CYCLE_OFF_MIN,
            maximum=CYCLE_OFF_MAX,
            default=CYCLE_OFF_DEFAULT,
        )
        settle_ms = require_int(
            args,
            "settle_ms",
            minimum=CYCLE_SETTLE_MIN,
            maximum=CYCLE_SETTLE_MAX,
            default=CYCLE_SETTLE_DEFAULT,
        )
        self._require_target_on_preconditions()
        if self.target_on:
            self.target_on = False
            self._queue_power_state()
        self._sleep_and_pump(off_ms)
        # Firmware checks VTREF again after the off window, before re-enabling.
        if self.external_vtref_mv > 0:
            raise ProtocolError(
                E_SAFETY,
                "external VTREF present; refusing to drive target",
            )
        self.target_on = True
        self._queue_power_state()
        if settle_ms:
            self._sleep_and_pump(settle_ms)
        result = self._target_state_result(on=True)
        # Like the firmware mock, report the requested cycle timings. Real
        # firmware hardware reports measured actuals, which can be slightly
        # larger due to tick/sleep granularity.
        result.update({"off_ms": off_ms, "settle_ms": settle_ms})
        return result

    # ------------------------------------------------------------------
    # External supply path
    # ------------------------------------------------------------------

    def _require_ext_on_preconditions(self) -> None:
        if self.source != "ext":
            raise ProtocolError(
                E_STATE,
                "external supply path requires SOURCE=EXT "
                f"(current SOURCE={self.source.upper()})",
            )
        if self.ext_fault:
            raise ProtocolError(
                E_STATE,
                "external supply fault is latched; remove the fault condition "
                "and run fault.clear",
            )
        if self.ext_load_ma > EXT_CURRENT_MAX_MA:
            self.ext_fault = "E_OVERCURRENT"
            self._queue_fault("ext")
            raise ProtocolError(
                E_SAFETY,
                f"external supply overcurrent: simulated load "
                f"{self.ext_load_ma} mA exceeds {EXT_CURRENT_MAX_MA} mA; "
                "output latched OFF",
            )

    def _ext_state_result(self) -> dict[str, Any]:
        return {
            "on": self.ext_on,
            "range": self.ext_range,
            "range_mode": self.ext_range_mode,
        }

    def _ext_enable(self) -> None:
        """Enable ext and always start on HIGH (firmware ext_enable)."""

        self.ext_on = True
        self.ext_range = "high"

    def _cmd_power_ext_on(self, args: Mapping[str, Any]) -> dict[str, Any]:
        if self.ext_on:
            return self._ext_state_result()
        self._require_ext_on_preconditions()
        self._ext_enable()
        self._queue_power_state()
        return self._ext_state_result()

    def _cmd_power_ext_off(self, args: Mapping[str, Any]) -> dict[str, Any]:
        if self.ext_on:
            self.ext_on = False
            self._queue_power_state()
        return self._ext_state_result()

    def _cmd_power_ext_cycle(self, args: Mapping[str, Any]) -> dict[str, Any]:
        off_ms = require_int(
            args,
            "off_ms",
            minimum=CYCLE_OFF_MIN,
            maximum=CYCLE_OFF_MAX,
            default=CYCLE_OFF_DEFAULT,
        )
        self._require_ext_on_preconditions()
        if self.ext_on:
            self.ext_on = False
            self._queue_power_state()
        self._sleep_and_pump(off_ms)
        self._ext_enable()
        self._queue_power_state()
        result = self._ext_state_result()
        result.update({"off_ms": off_ms})
        return result

    def _cmd_power_ext_range_set(
        self, args: Mapping[str, Any]
    ) -> dict[str, Any]:
        mode = require_enum(args, "mode", ("auto", "high"))
        before = (self.ext_range_mode, self.ext_range)
        # Both modes start/remain on HIGH; LOW can never be forced.
        self.ext_range_mode = mode
        self.ext_range = "high"
        if before != (self.ext_range_mode, self.ext_range):
            self._queue_power_state()
        return {"mode": mode, "range": "high"}

    # ------------------------------------------------------------------
    # Measurement
    # ------------------------------------------------------------------

    def _cmd_measure_read(self, args: Mapping[str, Any]) -> dict[str, Any]:
        # Unknown args are ignored (firmware semantics).
        if "channel" not in args:
            raise ProtocolError(E_ARG, "channel must be target, ext or pd")
        channel = normalize_channel(args["channel"])
        duration_ms = require_int(
            args,
            "duration_ms",
            minimum=MEASURE_DURATION_MIN,
            maximum=MEASURE_DURATION_MAX,
        )
        interval_ms = require_int(
            args,
            "interval_ms",
            minimum=MEASURE_INTERVAL_MIN,
            maximum=MEASURE_INTERVAL_MAX,
            default=MEASURE_INTERVAL_DEFAULT,
        )

        # Firmware sampling rule: samples at start + k*interval for
        # k = 0..ceil(duration/interval)-1, then wait out the remainder so
        # end - start == duration. No sample is taken at start + duration.
        # The sample count is fixed by the rule. Like the firmware mock, the
        # reported start/end are scheduled timestamps; real host sleeps may
        # overshoot, in which case the remaining samples are taken immediately
        # and the response still reports end_ms = start_ms + duration_ms.
        sample_count = (duration_ms + interval_ms - 1) // interval_ms
        start_ms = self._clock_ms()
        accumulated: list[dict[str, Any]] = []
        range_switches = 0
        for index in range(sample_count):
            sample = self._sample_channel(channel)
            accumulated.append(sample)
            if channel == "ext" and self._auto_range_step(sample):
                range_switches += 1
            elapsed = self._clock_ms() - start_ms
            if index + 1 < sample_count:
                target_next = (index + 1) * interval_ms
                if elapsed < target_next:
                    self._sleep_and_pump(target_next - elapsed)
            else:
                if elapsed < duration_ms:
                    self._sleep_and_pump(duration_ms - elapsed)
        end_ms = start_ms + duration_ms

        result: dict[str, Any] = {
            "channel": channel,
            "samples": len(accumulated),
            "start_ms": int(start_ms),
            "end_ms": int(start_ms) + duration_ms,
            "duration_ms": duration_ms,
            "interval_ms": interval_ms,
        }
        for group in ("avg", "min", "max", "last"):
            result[group] = {}
        for quantity in ("mv", "ma", "mw"):
            values = [int(sample[quantity]) for sample in accumulated]
            result["avg"][quantity] = mean_int(values)
            result["min"][quantity] = min(values)
            result["max"][quantity] = max(values)
            result["last"][quantity] = values[-1]
        if channel == "ext":
            result["range"] = self.ext_range
            result["range_mode"] = self.ext_range_mode
            result["range_switches"] = range_switches
        return result

    # ------------------------------------------------------------------
    # GPIO
    # ------------------------------------------------------------------

    def _cmd_gpio_config(self, args: Mapping[str, Any]) -> dict[str, Any]:
        port = require_enum(args, "port", GPIO_PORTS)
        channel = require_int(args, "channel", minimum=0, maximum=GPIO_CHANNELS - 1)
        direction = require_enum(args, "dir", GPIO_DIRS)
        state = self._gpio[port]
        was_output = state["dirs"][channel] == "out"
        if direction == "out":
            if not was_output:
                # Firmware drives the latch low before enabling the driver.
                state["out"][channel] = 0
            state["dirs"][channel] = "out"
        else:
            state["dirs"][channel] = "in"
            state["out"][channel] = 0  # firmware clears the latch on config in
        return {"port": port, "channel": channel, "dir": direction}

    def _cmd_gpio_write(self, args: Mapping[str, Any]) -> dict[str, Any]:
        port = require_enum(args, "port", GPIO_PORTS)
        channel = require_int(args, "channel", minimum=0, maximum=GPIO_CHANNELS - 1)
        value = require_int(args, "value", minimum=0, maximum=1)
        if self._gpio[port]["dirs"][channel] != "out":
            raise ProtocolError(
                E_STATE,
                f"GPIO {port}:{channel} is configured as input; use gpio.config "
                "with dir='out' before writing",
            )
        self._gpio[port]["out"][channel] = value
        return {"port": port, "channel": channel, "value": value}

    def _gpio_port_levels(self, port: str) -> list[int]:
        levels: list[int] = []
        state = self._gpio[port]
        for channel in range(GPIO_CHANNELS):
            if state["dirs"][channel] == "out":
                levels.append(int(state["out"][channel]))
            else:
                levels.append(int(state["in"][channel]))
        return levels

    def _cmd_gpio_read(self, args: Mapping[str, Any]) -> dict[str, Any]:
        port = require_enum(args, "port", GPIO_PORTS, default=None)
        if port is not None:
            return {"port": port, "values": self._gpio_port_levels(port)}
        # Canonical firmware shape: {"ports":{"ctrl":[...],"exp":[...]}}.
        return {
            "ports": {
                name: self._gpio_port_levels(name) for name in GPIO_PORTS
            }
        }

    # ------------------------------------------------------------------
    # Target control: boot straps and nRESET pulse
    # ------------------------------------------------------------------

    def _cmd_boot_set(self, args: Mapping[str, Any]) -> dict[str, Any]:
        boot0 = require_int(args, "boot0", minimum=0, maximum=1)
        boot1 = require_int(args, "boot1", minimum=0, maximum=1)
        self.boot0 = bool(boot0)
        self.boot1 = bool(boot1)
        return {"boot0": boot0, "boot1": boot1}

    def _cmd_reset_pulse(self, args: Mapping[str, Any]) -> dict[str, Any]:
        ms = require_int(
            args,
            "ms",
            minimum=RESET_PULSE_MIN,
            maximum=RESET_PULSE_MAX,
        )
        # Pulse is simulated as a blocking window; telemetry scheduled inside
        # the window is emitted, matching the firmware core_wait() behavior.
        self._sleep_and_pump(ms)
        return {"ms": ms}

    # ------------------------------------------------------------------
    # Local UI buzzer
    # ------------------------------------------------------------------

    def _buzzer_update(self) -> None:
        if self.buzzer_active and self._clock_ms() >= self.buzzer_off_ms:
            self.buzzer_active = False
            self.buzzer_hz = 0
            self.buzzer_off_ms = 0.0

    def _buzzer_view(self) -> dict[str, Any]:
        self._buzzer_update()
        if not self.buzzer_active:
            return {"active": False, "hz": 0, "remaining_ms": 0}
        remaining = int(self.buzzer_off_ms - self._clock_ms())
        return {
            "active": True,
            "hz": self.buzzer_hz,
            "remaining_ms": max(0, remaining),
        }

    def _cmd_buzzer_beep(self, args: Mapping[str, Any]) -> dict[str, Any]:
        ms = require_int(args, "ms", minimum=1, maximum=BUZZER_MS_MAX)
        hz = require_int(
            args,
            "hz",
            minimum=BUZZER_HZ_MIN,
            maximum=BUZZER_HZ_MAX,
            default=BUZZER_HZ_DEFAULT,
        )
        self.buzzer_active = True
        self.buzzer_hz = hz
        self.buzzer_off_ms = self._clock_ms() + ms
        return {"ms": ms, "hz": hz}

    # ------------------------------------------------------------------
    # Partial self-test (mirrors firmware selftest)
    # ------------------------------------------------------------------

    def _cmd_selftest(self, args: Mapping[str, Any]) -> dict[str, Any]:
        scope = require_enum(args, "scope", ("quick", "full"), default="quick")
        items: list[dict[str, Any]] = [
            {"name": "mcp23017", "ok": True},
            {"name": "gpio_exp", "ok": True},
            {"name": "keys", "ok": True, "pressed_mask": 0, "in_c_mask": 0},
        ]
        if scope == "full":
            items.append({"name": "ina_pd", "ok": True, **self._sample_pd()})
            items.append({"name": "ina_target", "ok": True, **self._sample_target()})
            items.append(
                {
                    "name": "ina_ext_high",
                    "ok": True,
                    **self._ext_range_sample("high"),
                }
            )
            items.append(
                {
                    "name": "ina_ext_low",
                    "ok": True,
                    **self._ext_range_sample("low"),
                }
            )
            # Firmware's full selftest plays a 20 ms diagnostic chirp.
            self._sleep_and_pump(20)
            items.append({"name": "buzzer", "ok": True})
        return {
            "scope": scope,
            "ok": True,
            "source": self.source,
            "vtref": self.external_vtref_mv > 0,
            "items": items,
        }

    # ------------------------------------------------------------------
    # Telemetry
    # ------------------------------------------------------------------

    def _cmd_telemetry_start(self, args: Mapping[str, Any]) -> dict[str, Any]:
        # Validate everything before committing (firmware has no partial commit).
        if "channels" not in args:
            raise ProtocolError(E_ARG, "channels must be an array of channel names")
        channels = normalize_channels(args["channels"])
        interval_ms = require_int(
            args,
            "interval_ms",
            minimum=TELEMETRY_INTERVAL_MIN,
            maximum=TELEMETRY_INTERVAL_MAX,
        )
        now_ms = self._clock_ms()
        self._telemetry.update(
            {
                "active": True,
                "channels": list(channels),
                "interval_ms": interval_ms,
                "next_due_ms": now_ms + interval_ms,
            }
        )
        return {
            "active": True,
            "channels": list(channels),
            "interval_ms": interval_ms,
        }

    def _cmd_telemetry_stop(self, args: Mapping[str, Any]) -> dict[str, Any]:
        self._telemetry.update(
            {
                "active": False,
                "channels": [],
                "interval_ms": 0,
                "next_due_ms": None,
            }
        )
        return {"active": False}

    # ------------------------------------------------------------------
    # Faults
    # ------------------------------------------------------------------

    def _cmd_fault_clear(self, args: Mapping[str, Any]) -> dict[str, Any]:
        # Simulator-only extension; unknown args are ignored like other no-arg
        # firmware commands.
        reasons: list[str] = []
        if self.target_fault and self.target_load_ma > self.target_ilim_ma:
            reasons.append(
                f"target load {self.target_load_ma} mA > ilim "
                f"{self.target_ilim_ma} mA"
            )
        if self.ext_fault and self.ext_load_ma > EXT_CURRENT_MAX_MA:
            reasons.append(
                f"ext load {self.ext_load_ma} mA > {EXT_CURRENT_MAX_MA} mA"
            )
        if reasons:
            raise ProtocolError(
                E_STATE, "fault condition still present: " + "; ".join(reasons)
            )
        cleared = bool(self.target_fault or self.ext_fault)
        self.target_fault = None
        self.ext_fault = None
        return {"cleared": cleared, "faults": []}

    # ------------------------------------------------------------------
    # Simulator-only control: sim.set
    # ------------------------------------------------------------------

    def _config_result(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "target_load_ma": self.target_load_ma,
            "ext_load_ma": self.ext_load_ma,
            "ext_supply_mv": self.ext_supply_mv,
            "external_vtref_mv": self.external_vtref_mv,
            "input": {
                "active": self.input_active,
                "mv": self.input_mv,
                "ma": self.input_ma,
            },
            "faults": {
                "target": self.target_fault,
                "ext": self.ext_fault,
            },
            "gpio_input": {
                port: list(self._gpio[port]["in"]) for port in GPIO_PORTS
            },
        }

    def _cmd_sim_set(self, args: Mapping[str, Any]) -> dict[str, Any]:
        """Simulator-only extension: change the simulated environment.

        Not part of the UDB-CTL protocol; real firmware returns E_UNKNOWN.
        All validation happens before any state is mutated.
        """

        reject_unknown_keys(args, SIM_SET_KEYS)
        old_power = self._power_snapshot()

        new_source = self.source
        if "source" in args:
            new_source = require_enum(args, "source", SOURCE_CHOICES)
        new_target_load = self.target_load_ma
        if "target_load_ma" in args:
            new_target_load = require_int(
                args, "target_load_ma", minimum=0, maximum=TARGET_LOAD_SIM_MAX_MA
            )
        new_ext_load = self.ext_load_ma
        if "ext_load_ma" in args:
            new_ext_load = require_int(
                args, "ext_load_ma", minimum=0, maximum=EXT_LOAD_SIM_MAX_MA
            )
        new_ext_supply = self.ext_supply_mv
        if "ext_supply_mv" in args:
            new_ext_supply = require_int(
                args, "ext_supply_mv", minimum=0, maximum=EXT_SUPPLY_MAX_MV
            )
        new_vtref = self.external_vtref_mv
        if "external_vtref_mv" in args:
            new_vtref = require_int(
                args,
                "external_vtref_mv",
                minimum=0,
                maximum=EXTERNAL_VTREF_MAX_MV,
            )
        if self.target_on and new_source == "int" and new_vtref > 0:
            raise ProtocolError(
                E_STATE,
                "target output is ON; turn it off before applying an external "
                "VTREF",
            )

        # --- input source simulation --------------------------------------
        new_active, new_input_mv, new_input_ma = (
            self.input_active,
            self.input_mv,
            self.input_ma,
        )
        if "input" in args:
            input_args = args["input"]
            if not isinstance(input_args, dict):
                raise ProtocolError(E_ARG, "argument 'input' must be an object")
            reject_unknown_keys(input_args, ("active", "mv", "ma"))
            if "active" in input_args:
                new_active = require_enum(input_args, "active", INPUT_ACTIVES)
            active_changed = new_active != self.input_active
            if new_active == "none":
                if "mv" in input_args:
                    mv_value = require_int(
                        input_args, "mv", minimum=0, maximum=INPUT_MV_MAX
                    )
                    if mv_value != 0:
                        raise ProtocolError(
                            E_ARG, "argument 'input.mv' must be 0 when active is 'none'"
                        )
                if "ma" in input_args:
                    ma_value = require_int(
                        input_args, "ma", minimum=0, maximum=INPUT_MA_MAX
                    )
                    if ma_value != 0:
                        raise ProtocolError(
                            E_ARG, "argument 'input.ma' must be 0 when active is 'none'"
                        )
                new_input_mv, new_input_ma = 0, 0
            else:
                if active_changed:
                    new_input_mv, new_input_ma = INPUT_DEFAULTS[new_active]
                if "mv" in input_args:
                    new_input_mv = require_int(
                        input_args, "mv", minimum=0, maximum=INPUT_MV_MAX
                    )
                if "ma" in input_args:
                    new_input_ma = require_int(
                        input_args, "ma", minimum=0, maximum=INPUT_MA_MAX
                    )

        # --- simulated external GPIO levels --------------------------------
        new_gpio_in: dict[str, list[int]] | None = None
        if "gpio_input" in args:
            gpio_args = args["gpio_input"]
            if not isinstance(gpio_args, dict):
                raise ProtocolError(E_ARG, "argument 'gpio_input' must be an object")
            for port, levels in gpio_args.items():
                if port not in GPIO_PORTS:
                    raise ProtocolError(
                        E_ARG, f"argument 'gpio_input' has unknown port '{port}'"
                    )
                if not isinstance(levels, list) or len(levels) != GPIO_CHANNELS:
                    raise ProtocolError(
                        E_ARG,
                        f"argument 'gpio_input.{port}' must be a list of "
                        f"{GPIO_CHANNELS} integers (0/1)",
                    )
                for level in levels:
                    if not isinstance(level, int) or isinstance(level, bool) or level not in (0, 1):
                        raise ProtocolError(
                            E_ARG,
                            f"argument 'gpio_input.{port}' values must be 0 or 1",
                        )
            new_gpio_in = {
                port: [int(v) for v in levels]
                for port, levels in gpio_args.items()
            }

        # --- apply ---------------------------------------------------------
        input_active_changed = new_active != self.input_active
        self.source = new_source
        self.target_load_ma = new_target_load
        self.ext_load_ma = new_ext_load
        self.ext_supply_mv = new_ext_supply
        self.external_vtref_mv = new_vtref
        self.input_active = new_active
        self.input_mv = new_input_mv
        self.input_ma = new_input_ma
        if new_gpio_in is not None:
            for port, levels in new_gpio_in.items():
                self._gpio[port]["in"] = list(levels)

        # SOURCE is a mechanical switch and the final authority: outputs that
        # are no longer selected are forced off.
        if self.source != "int" and self.target_on:
            self.target_on = False
        if self.source != "ext" and self.ext_on:
            self.ext_on = False

        # If the new load exceeds the active protection threshold while an
        # output is enabled, trip it exactly like the hardware would.
        if self.target_on and self.target_load_ma > self.target_ilim_ma:
            self.target_on = False
            self.target_fault = "E_OVERCURRENT"
            self._queue_fault("target")
        if self.ext_on and self.ext_load_ma > EXT_CURRENT_MAX_MA:
            self.ext_on = False
            self.ext_fault = "E_OVERCURRENT"
            self._queue_fault("ext")

        if self._power_snapshot() != old_power:
            self._queue_power_state()
        if input_active_changed:
            self._queue_input_state()

        return self._config_result()

    # ------------------------------------------------------------------
    # Persistence (optional state file, simulator only)
    # ------------------------------------------------------------------

    def _state_payload(self) -> dict[str, Any]:
        return {
            "version": 1,
            "serial": self.serial,
            "source": self.source,
            "target": {
                "mv": self.target_mv,
                "ilim_ma": self.target_ilim_ma,
                "on": self.target_on,
                "fault": self.target_fault,
            },
            "boot": {"boot0": self.boot0, "boot1": self.boot1},
            "ext": {
                "on": self.ext_on,
                "range": self.ext_range,
                "range_mode": self.ext_range_mode,
                "fault": self.ext_fault,
            },
            "gpio": {
                port: {
                    "dirs": list(self._gpio[port]["dirs"]),
                    "out": list(self._gpio[port]["out"]),
                    "in": list(self._gpio[port]["in"]),
                }
                for port in GPIO_PORTS
            },
            "sim": {
                "target_load_ma": self.target_load_ma,
                "ext_load_ma": self.ext_load_ma,
                "ext_supply_mv": self.ext_supply_mv,
                "external_vtref_mv": self.external_vtref_mv,
                "input": {
                    "active": self.input_active,
                    "mv": self.input_mv,
                    "ma": self.input_ma,
                },
            },
        }

    def _save_state(self) -> None:
        path = self._state_file
        if not path:
            return
        tmp_path = f"{path}.tmp.{os.getpid()}"
        try:
            parent = os.path.dirname(os.path.abspath(path))
            os.makedirs(parent, exist_ok=True)
            with open(tmp_path, "w", encoding="utf-8") as handle:
                json.dump(self._state_payload(), handle, ensure_ascii=False, indent=2)
                handle.write("\n")
            os.replace(tmp_path, path)
        except OSError as exc:
            print(
                f"udbctl simulator: warning: could not save state to {path}: {exc}",
                file=sys.stderr,
            )
            try:
                if os.path.exists(tmp_path):
                    os.unlink(tmp_path)
            except OSError:
                pass

    def _load_state(self) -> None:
        path = self._state_file
        assert path is not None

        def bad(message: str) -> SimulatorStateError:
            return SimulatorStateError(
                f"cannot use simulator state file {path}: {message}"
            )

        try:
            with open(path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError) as exc:
            raise bad(f"{exc}") from None
        if not isinstance(data, dict):
            raise bad("top level must be a JSON object")
        if data.get("version", 1) != 1:
            raise bad(f"unsupported version {data.get('version')!r}")

        def get_int(mapping: Any, key: str, default: int, lo: int, hi: int, where: str) -> int:
            if not isinstance(mapping, dict):
                raise bad(f"{where} must be an object")
            value = mapping.get(key, default)
            if not isinstance(value, int) or isinstance(value, bool) or not (lo <= value <= hi):
                raise bad(f"{where}.{key} must be an integer in {lo}..{hi}")
            return value

        def get_bool(mapping: Any, key: str, default: bool, where: str) -> bool:
            if not isinstance(mapping, dict):
                raise bad(f"{where} must be an object")
            value = mapping.get(key, default)
            if not isinstance(value, bool):
                raise bad(f"{where}.{key} must be a boolean")
            return value

        serial = data.get("serial", self.serial)
        if not isinstance(serial, str) or not serial:
            raise bad("serial must be a non-empty string")
        source = data.get("source", self.source)
        if source not in SOURCE_CHOICES:
            raise bad(f"source must be one of {SOURCE_CHOICES}")

        target_data = data.get("target", {})
        if not isinstance(target_data, dict):
            raise bad("target must be an object")
        target_mv = target_data.get("mv", self.target_mv)
        if target_mv not in TARGET_MV_CHOICES:
            raise bad(f"target.mv must be one of {TARGET_MV_CHOICES}")
        target_ilim = get_int(
            target_data, "ilim_ma", self.target_ilim_ma,
            TARGET_ILIM_MIN, TARGET_ILIM_MAX, "target",
        )
        target_on = get_bool(target_data, "on", self.target_on, "target")
        target_fault = target_data.get("fault")
        if target_fault not in (None, "E_OVERCURRENT"):
            raise bad("target.fault must be null or 'E_OVERCURRENT'")

        boot_data = data.get("boot", {})
        if not isinstance(boot_data, dict):
            raise bad("boot must be an object")
        boot0 = get_bool(boot_data, "boot0", self.boot0, "boot")
        boot1 = get_bool(boot_data, "boot1", self.boot1, "boot")

        ext_data = data.get("ext", {})
        if not isinstance(ext_data, dict):
            raise bad("ext must be an object")
        ext_on = get_bool(ext_data, "on", self.ext_on, "ext")
        ext_range = ext_data.get("range", self.ext_range)
        if ext_range not in ("low", "high"):
            raise bad("ext.range must be 'low' or 'high'")
        ext_range_mode = ext_data.get("range_mode", self.ext_range_mode)
        if ext_range_mode not in ("auto", "high"):
            raise bad("ext.range_mode must be 'auto' or 'high'")
        ext_fault = ext_data.get("fault")
        if ext_fault not in (None, "E_OVERCURRENT"):
            raise bad("ext.fault must be null or 'E_OVERCURRENT'")

        gpio_data = data.get("gpio", {})
        if not isinstance(gpio_data, dict):
            raise bad("gpio must be an object")
        gpio_new: dict[str, dict[str, list[Any]]] = {}
        for port in GPIO_PORTS:
            section = gpio_data.get(port, {})
            if not isinstance(section, dict):
                raise bad(f"gpio.{port} must be an object")
            dirs = section.get("dirs", ["in"] * GPIO_CHANNELS)
            out = section.get("out", [0] * GPIO_CHANNELS)
            inp = section.get("in", [0] * GPIO_CHANNELS)
            for label, values in (("dirs", dirs), ("out", out), ("in", inp)):
                if not isinstance(values, list) or len(values) != GPIO_CHANNELS:
                    raise bad(
                        f"gpio.{port}.{label} must be a list of {GPIO_CHANNELS} values"
                    )
            if any(value not in ("in", "out") for value in dirs):
                raise bad(f"gpio.{port}.dirs values must be 'in' or 'out'")
            for label, values in (("out", out), ("in", inp)):
                if any(
                    not isinstance(value, int)
                    or isinstance(value, bool)
                    or value not in (0, 1)
                    for value in values
                ):
                    raise bad(f"gpio.{port}.{label} values must be 0 or 1")
            gpio_new[port] = {
                "dirs": list(dirs),
                "out": [int(v) for v in out],
                "in": [int(v) for v in inp],
            }

        sim_data = data.get("sim", {})
        if not isinstance(sim_data, dict):
            raise bad("sim must be an object")
        target_load = get_int(
            sim_data, "target_load_ma", self.target_load_ma,
            0, TARGET_LOAD_SIM_MAX_MA, "sim",
        )
        ext_load = get_int(
            sim_data, "ext_load_ma", self.ext_load_ma,
            0, EXT_LOAD_SIM_MAX_MA, "sim",
        )
        ext_supply = get_int(
            sim_data, "ext_supply_mv", self.ext_supply_mv,
            0, EXT_SUPPLY_MAX_MV, "sim",
        )
        vtref = get_int(
            sim_data, "external_vtref_mv", self.external_vtref_mv,
            0, EXTERNAL_VTREF_MAX_MV, "sim",
        )
        input_data = sim_data.get("input", {})
        if not isinstance(input_data, dict):
            raise bad("sim.input must be an object")
        input_active = input_data.get("active", self.input_active)
        if input_active not in INPUT_ACTIVES:
            raise bad(f"sim.input.active must be one of {INPUT_ACTIVES}")
        input_mv = get_int(
            input_data, "mv", self.input_mv, 0, INPUT_MV_MAX, "sim.input"
        )
        input_ma = get_int(
            input_data, "ma", self.input_ma, 0, INPUT_MA_MAX, "sim.input"
        )
        if input_active == "none":
            input_mv, input_ma = 0, 0

        # --- commit (only after full validation) ---------------------------
        self.serial = serial
        self.source = source
        self.target_mv = target_mv
        self.target_ilim_ma = target_ilim
        self.target_on = target_on
        self.target_fault = target_fault
        self.boot0 = boot0
        self.boot1 = boot1
        self.ext_on = ext_on
        self.ext_range = ext_range
        self.ext_range_mode = ext_range_mode
        self.ext_fault = ext_fault
        self._gpio = gpio_new
        self.target_load_ma = target_load
        self.ext_load_ma = ext_load
        self.ext_supply_mv = ext_supply
        self.external_vtref_mv = vtref
        self.input_active = input_active
        self.input_mv = input_mv
        self.input_ma = input_ma

        # Enforce mechanical SOURCE interlock and safety invariants for state
        # that may have been written by an older simulator version.
        if self.source != "int":
            self.target_on = False
        if self.source != "ext":
            self.ext_on = False
        if self.target_on and self.external_vtref_mv > 0:
            self.target_on = False
        if self.ext_range_mode == "high":
            self.ext_range = "high"


def _check_range(name: str, value: Any, minimum: int, maximum: int) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError(f"{name} must be an integer")
    if not (minimum <= value <= maximum):
        raise ValueError(f"{name} must be in {minimum}..{maximum} (got {value})")
    return value
