"""Tests for the UDB-CTL core simulator (firmware-canonical shared behavior)."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from udbctl.simulator import (
    EXT_CURRENT_MAX_MA,
    FW_VERSION,
    Simulator,
    SimulatorStateError,
    TARGET_ILIM_DEFAULT,
    TARGET_ILIM_MAX,
    TARGET_ILIM_MIN,
)
from tests.helpers import call, drain, err, make_sim, ok, tick_events


class InfoAndDefaultsTests(unittest.TestCase):
    def test_factory_source_default_is_off(self) -> None:
        # v0.5/firmware: SOURCE is a mechanical switch and defaults to OFF.
        sim = Simulator()  # factory defaults; real clock is fine for info
        info = ok(sim, "info")
        self.assertEqual(info["source"], "off")
        self.assertFalse(info["target"]["on"])
        self.assertFalse(info["ext"]["on"])
        response = call(sim, "power.target.on")
        self.assertFalse(response["ok"])
        self.assertEqual(response["error"]["code"], "E_STATE")
        response = call(sim, "power.ext.on")
        self.assertFalse(response["ok"])
        self.assertEqual(response["error"]["code"], "E_STATE")

    def test_default_info_is_firmware_shaped(self) -> None:
        sim, _ = make_sim()  # helper selects SOURCE=INT for target tests
        info = ok(sim, "info")
        self.assertEqual(info["fw"], "0.1.0-sim")
        self.assertEqual(info["protocol"], "UDB-CTL/1")
        self.assertEqual(info["hw"], "UDB-1-sim")
        self.assertEqual(info["serial"], "UDB1-SIM-0001")
        self.assertTrue(info["simulated"])
        self.assertEqual(info["source"], "int")
        # Canonical firmware fields; fault is only present once latched.
        self.assertEqual(info["target"], {"mv": 3300, "ilim_ma": 2000, "on": False})
        self.assertEqual(
            info["ext"], {"on": False, "range_mode": "auto", "range": "high"}
        )
        self.assertEqual(
            info["telemetry"], {"active": False, "interval_ms": 0, "channels": []}
        )
        self.assertEqual(
            info["input"],
            {
                "active": "data_hv",
                "mv": 15000,
                "ma": 500,
                "mw": 7500,
                "valid": ["data_hv", "pd_power", "data_5v"],
            },
        )
        self.assertEqual(info["vtref_mv"], 0)

    def test_info_capabilities_cover_core_and_extensions(self) -> None:
        sim, _ = make_sim()
        capabilities = ok(sim, "info")["capabilities"]
        canonical = {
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
            "fault.clear",
        }
        self.assertTrue(canonical.issubset(set(capabilities)))
        self.assertIn("fault.clear", capabilities)
        self.assertIn("sim.set", capabilities)
        self.assertEqual(len(capabilities), len(set(capabilities)))

    def test_info_ignores_unknown_args(self) -> None:
        sim, _ = make_sim()
        result = ok(sim, "info", {"future": {"nested": [1, True, None, 1.25]}})
        self.assertEqual(result["source"], "int")

    def test_custom_serial_and_source(self) -> None:
        sim, _ = make_sim(serial="UDB1-0042", source="ext")
        info = ok(sim, "info")
        self.assertEqual(info["serial"], "UDB1-0042")
        self.assertEqual(info["source"], "ext")

    def test_input_config_variants(self) -> None:
        cases = {
            "data_hv": (15000, 500, ["data_hv", "pd_power", "data_5v"]),
            "pd_power": (15000, 500, ["pd_power", "data_5v"]),
            "data_5v": (5000, 900, ["data_5v"]),
            "none": (0, 0, []),
        }
        for active, (mv, ma, valid) in cases.items():
            with self.subTest(active=active):
                sim, _ = make_sim(input_active=active)
                input_data = ok(sim, "info")["input"]
                self.assertEqual(input_data["active"], active)
                self.assertEqual(input_data["mv"], mv)
                self.assertEqual(input_data["ma"], ma)
                self.assertEqual(input_data["mw"], (mv * ma + 500) // 1000)
                self.assertEqual(input_data["valid"], valid)


class TargetTests(unittest.TestCase):
    def test_set_voltage_and_limit(self) -> None:
        sim, _ = make_sim()
        for mv in (1800, 3300, 5000):
            with self.subTest(mv=mv):
                result = ok(sim, "power.target.set", {"mv": mv, "ilim_ma": 2500})
                self.assertEqual(result, {"mv": mv, "ilim_ma": 2500, "on": False})
                self.assertEqual(ok(sim, "info")["target"]["mv"], mv)

    def test_set_limit_range_and_default(self) -> None:
        sim, _ = make_sim()
        self.assertEqual(
            ok(sim, "power.target.set", {"mv": 3300})["ilim_ma"],
            TARGET_ILIM_DEFAULT,
        )
        for ilim in (TARGET_ILIM_MIN, 1000, TARGET_ILIM_MAX):
            with self.subTest(ilim=ilim):
                ok(sim, "power.target.set", {"mv": 3300, "ilim_ma": ilim})
                self.assertEqual(ok(sim, "info")["target"]["ilim_ma"], ilim)
        # Omitting ilim_ma applies the documented default 2000 mA.
        ok(sim, "power.target.set", {"mv": 3300, "ilim_ma": 3000})
        self.assertEqual(
            ok(sim, "power.target.set", {"mv": 3300})["ilim_ma"], 2000
        )

    def test_set_rejects_invalid_values(self) -> None:
        sim, _ = make_sim()
        self.assertEqual(err(sim, "power.target.set", {})["error"]["code"], "E_ARG")
        self.assertEqual(
            err(sim, "power.target.set", {"mv": "3300"})["error"]["code"], "E_ARG"
        )
        for mv in (1200, 2500, 5500):
            with self.subTest(mv=mv):
                self.assertEqual(
                    err(sim, "power.target.set", {"mv": mv})["error"]["code"],
                    "E_RANGE",
                )
        for ilim in (499, 3001, -1):
            with self.subTest(ilim=ilim):
                self.assertEqual(
                    err(sim, "power.target.set", {"mv": 3300, "ilim_ma": ilim})[
                        "error"
                    ]["code"],
                    "E_RANGE",
                )
        self.assertEqual(
            err(sim, "power.target.set", {"mv": 3300, "ilim_ma": True})["error"]["code"],
            "E_ARG",
        )

    def test_set_ignores_unknown_args(self) -> None:
        sim, _ = make_sim()
        result = ok(sim, "power.target.set", {"mv": 1800, "future": {"x": 1}})
        self.assertEqual(result, {"mv": 1800, "ilim_ma": 2000, "on": False})

    def test_set_only_while_off(self) -> None:
        sim, _ = make_sim()
        ok(sim, "power.target.on")
        drain(sim)
        response = err(sim, "power.target.set", {"mv": 5000})
        self.assertEqual(response["error"]["code"], "E_STATE")
        target = ok(sim, "info")["target"]
        self.assertEqual(target["mv"], 3300)
        self.assertTrue(target["on"])
        self.assertEqual(drain(sim), [])

    def test_set_allowed_when_source_not_int_as_long_as_off(self) -> None:
        sim, _ = make_sim()
        ok(sim, "sim.set", {"source": "off"})
        self.assertEqual(
            ok(sim, "power.target.set", {"mv": 5000, "ilim_ma": 1500})["mv"], 5000
        )
        ok(sim, "sim.set", {"source": "ext"})
        self.assertEqual(
            ok(sim, "power.target.set", {"mv": 1800, "ilim_ma": 600})["mv"], 1800
        )

    def test_power_state_event_on_set_and_on_and_off(self) -> None:
        sim, _ = make_sim()
        ok(sim, "power.target.set", {"mv": 5000, "ilim_ma": 2500})
        events = drain(sim)
        self.assertEqual([e["event"] for e in events], ["power.state"])
        self.assertEqual(events[0]["data"]["target_mv"], 5000)
        self.assertEqual(events[0]["data"]["target_ilim_ma"], 2500)
        self.assertFalse(events[0]["data"]["target_on"])

        ok(sim, "power.target.set", {"mv": 5000, "ilim_ma": 2500})
        self.assertEqual(drain(sim), [])

        ok(sim, "power.target.on")
        events = drain(sim)
        self.assertEqual(len(events), 1)
        self.assertTrue(events[0]["data"]["target_on"])
        self.assertEqual(events[0]["data"]["source"], "int")

        ok(sim, "power.target.on")
        self.assertEqual(drain(sim), [])

        ok(sim, "power.target.off")
        events = drain(sim)
        self.assertEqual(len(events), 1)
        self.assertFalse(events[0]["data"]["target_on"])
        ok(sim, "power.target.off")
        self.assertEqual(drain(sim), [])

    def test_power_state_event_exact_shape(self) -> None:
        sim, _ = make_sim()
        ok(sim, "power.target.on")
        event = drain(sim)[0]
        self.assertEqual(set(event), {"event", "ts_ms", "data"})
        self.assertEqual(
            set(event["data"]),
            {
                "source",
                "target_on",
                "target_mv",
                "target_ilim_ma",
                "ext_on",
                "ext_range_mode",
                "ext_range",
            },
        )
        self.assertIs(event["data"]["target_on"], True)

    def test_on_requires_source_int(self) -> None:
        for source in ("off", "ext"):
            with self.subTest(source=source):
                sim, _ = make_sim()
                ok(sim, "sim.set", {"source": source})
                drain(sim)
                response = err(sim, "power.target.on")
                self.assertEqual(response["error"]["code"], "E_STATE")
                self.assertIn("SOURCE", response["error"]["message"])
                self.assertFalse(ok(sim, "info")["target"]["on"])
                self.assertEqual(drain(sim), [])

    def test_on_ignores_unknown_args(self) -> None:
        sim, _ = make_sim()
        reply = ok(sim, "power.target.on", {"future": {"nested": [1, 2, 3]}})
        self.assertTrue(reply["on"])

    def test_off_is_idempotent_and_allowed_in_any_source(self) -> None:
        for source in ("off", "int", "ext"):
            with self.subTest(source=source):
                sim, _ = make_sim(source=source)
                if source == "int":
                    ok(sim, "power.target.on")
                drain(sim)
                result = ok(sim, "power.target.off")
                self.assertFalse(result["on"])
                self.assertEqual(result["mv"], 3300)

    def test_cycle_defaults_and_timing_events(self) -> None:
        # Firmware defaults: off_ms=100, settle_ms=0.
        sim, clock = make_sim()
        ok(sim, "power.target.on")
        drain(sim)
        result = ok(sim, "power.target.cycle")
        self.assertEqual(
            result,
            {
                "mv": 3300,
                "ilim_ma": 2000,
                "on": True,
                "off_ms": 100,
                "settle_ms": 0,
            },
        )
        self.assertEqual(clock.now_ms, 100)
        events = drain(sim)
        self.assertEqual(len(events), 2)
        self.assertFalse(events[0]["data"]["target_on"])
        self.assertTrue(events[1]["data"]["target_on"])
        self.assertEqual(events[0]["ts_ms"], 0)
        self.assertEqual(events[1]["ts_ms"], 100)
        self.assertTrue(ok(sim, "info")["target"]["on"])

    def test_cycle_explicit_timings_and_from_off(self) -> None:
        sim, clock = make_sim()
        result = ok(sim, "power.target.cycle", {"off_ms": 200, "settle_ms": 50})
        self.assertEqual(result["off_ms"], 200)
        self.assertEqual(result["settle_ms"], 50)
        self.assertEqual(clock.now_ms, 250)
        events = drain(sim)
        self.assertEqual(len(events), 1)  # target started OFF: only ON transition
        self.assertTrue(events[0]["data"]["target_on"])
        self.assertEqual(events[0]["ts_ms"], 200)

    def test_cycle_validation_and_source_gating(self) -> None:
        sim, clock = make_sim()
        self.assertEqual(
            err(sim, "power.target.cycle", {"off_ms": 49})["error"]["code"], "E_RANGE"
        )
        self.assertEqual(
            err(sim, "power.target.cycle", {"off_ms": 5001})["error"]["code"], "E_RANGE"
        )
        self.assertEqual(
            err(sim, "power.target.cycle", {"settle_ms": -1})["error"]["code"], "E_RANGE"
        )
        self.assertEqual(
            err(sim, "power.target.cycle", {"settle_ms": 2001})["error"]["code"], "E_RANGE"
        )
        ok(sim, "sim.set", {"source": "ext"})
        drain(sim)
        self.assertEqual(err(sim, "power.target.cycle")["error"]["code"], "E_STATE")
        self.assertEqual(clock.now_ms, 0)
        self.assertEqual(drain(sim), [])
        # Unknown args are ignored when otherwise valid.
        ok(sim, "sim.set", {"source": "int"})
        drain(sim)
        result = ok(sim, "power.target.cycle", {"off_ms": 50, "future": 1})
        self.assertTrue(result["on"])

    def test_cycle_preconditions_are_checked_before_switching(self) -> None:
        sim, clock = make_sim()
        ok(sim, "power.target.on")
        ok(sim, "power.target.off")
        ok(sim, "sim.set", {"external_vtref_mv": 1800})
        drain(sim)
        response = err(sim, "power.target.cycle", {"off_ms": 50})
        self.assertEqual(response["error"]["code"], "E_SAFETY")
        self.assertEqual(clock.now_ms, 0)
        self.assertFalse(ok(sim, "info")["target"]["on"])
        self.assertEqual(drain(sim), [])


class ExternalSupplyTests(unittest.TestCase):
    def test_enable_requires_source_ext(self) -> None:
        for source in ("off", "int"):
            with self.subTest(source=source):
                sim, _ = make_sim(source=source)
                response = err(sim, "power.ext.on")
                self.assertEqual(response["error"]["code"], "E_STATE")
                self.assertFalse(ok(sim, "info")["ext"]["on"])

    def test_on_off_and_idempotency(self) -> None:
        sim, _ = make_sim()
        ok(sim, "sim.set", {"source": "ext"})
        drain(sim)
        result = ok(sim, "power.ext.on")
        self.assertEqual(result, {"on": True, "range": "high", "range_mode": "auto"})
        events = drain(sim)
        self.assertEqual(len(events), 1)
        self.assertTrue(events[0]["data"]["ext_on"])
        ok(sim, "power.ext.on")
        self.assertEqual(drain(sim), [])
        result = ok(sim, "power.ext.off")
        self.assertFalse(result["on"])
        events = drain(sim)
        self.assertEqual(len(events), 1)
        self.assertFalse(events[0]["data"]["ext_on"])
        ok(sim, "power.ext.off")
        self.assertEqual(drain(sim), [])

    def test_off_allowed_when_source_is_not_ext(self) -> None:
        sim, _ = make_sim()
        ok(sim, "sim.set", {"source": "ext"})
        ok(sim, "power.ext.on")
        ok(sim, "sim.set", {"source": "int"})
        drain(sim)
        self.assertFalse(ok(sim, "info")["ext"]["on"])
        result = ok(sim, "power.ext.off")
        self.assertFalse(result["on"])
        self.assertEqual(drain(sim), [])

    def test_cycle_defaults_and_timings(self) -> None:
        # Firmware default ext cycle off_ms=100.
        sim, clock = make_sim()
        ok(sim, "sim.set", {"source": "ext"})
        ok(sim, "power.ext.on")
        drain(sim)
        result = ok(sim, "power.ext.cycle")
        self.assertEqual(
            result,
            {"on": True, "range": "high", "range_mode": "auto", "off_ms": 100},
        )
        self.assertEqual(clock.now_ms, 100)
        events = drain(sim)
        self.assertEqual([e["data"]["ext_on"] for e in events], [False, True])
        self.assertEqual([e["ts_ms"] for e in events], [0, 100])
        self.assertTrue(ok(sim, "info")["ext"]["on"])
        clock_before = clock.now_ms
        result = ok(sim, "power.ext.cycle", {"off_ms": 120})
        self.assertEqual(result["off_ms"], 120)
        self.assertEqual(clock.now_ms - clock_before, 120)

    def test_cycle_validation_and_source_gating(self) -> None:
        sim, clock = make_sim()
        for args in ({"off_ms": 49}, {"off_ms": 5001}):
            with self.subTest(args=args):
                self.assertEqual(
                    err(sim, "power.ext.cycle", args)["error"]["code"], "E_RANGE"
                )
        ok(sim, "sim.set", {"source": "int"})
        drain(sim)
        self.assertEqual(err(sim, "power.ext.cycle")["error"]["code"], "E_STATE")
        self.assertEqual(clock.now_ms, 0)
        # Unknown args are ignored.
        ok(sim, "sim.set", {"source": "ext"})
        drain(sim)
        result = ok(sim, "power.ext.cycle", {"off_ms": 50, "future": 1})
        self.assertTrue(result["on"])

    def test_ext_range_mode_switch_events(self) -> None:
        sim, _ = make_sim()
        ok(sim, "sim.set", {"source": "ext"})
        ok(sim, "power.ext.on")
        drain(sim)
        result = ok(sim, "power.ext.range.set", {"mode": "high"})
        self.assertEqual(result, {"mode": "high", "range": "high"})
        events = drain(sim)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["data"]["ext_range_mode"], "high")
        ok(sim, "power.ext.range.set", {"mode": "high"})
        self.assertEqual(drain(sim), [])
        result = ok(sim, "power.ext.range.set", {"mode": "auto"})
        self.assertEqual(result, {"mode": "auto", "range": "high"})
        events = drain(sim)
        self.assertEqual(events[0]["data"]["ext_range_mode"], "auto")
        for bad in ("low", "AUTO", 1):
            with self.subTest(bad=bad):
                self.assertEqual(
                    err(sim, "power.ext.range.set", {"mode": bad})["error"]["code"],
                    "E_ARG",
                )
        self.assertEqual(err(sim, "power.ext.range.set", {})["error"]["code"], "E_ARG")
        # Unknown args are ignored.
        self.assertEqual(
            ok(sim, "power.ext.range.set", {"mode": "high", "future": 1})["mode"],
            "high",
        )

    def test_range_set_allowed_regardless_of_source(self) -> None:
        sim, _ = make_sim()
        for source in ("off", "int"):
            with self.subTest(source=source):
                ok(sim, "sim.set", {"source": source})
                self.assertEqual(
                    ok(sim, "power.ext.range.set", {"mode": "high"})["mode"], "high"
                )
                self.assertEqual(
                    ok(sim, "power.ext.range.set", {"mode": "auto"})["mode"], "auto"
                )


class AutoRangeTests(unittest.TestCase):
    """Firmware semantics: adapts only while ext is ON, no dwell time."""

    def _ext_sim(self, load_ma: int):
        sim, clock = make_sim()
        ok(sim, "sim.set", {"source": "ext", "ext_load_ma": load_ma})
        ok(sim, "power.ext.on")
        drain(sim)
        return sim, clock

    def test_low_load_switches_after_first_sample_on_old_range(self) -> None:
        sim, clock = self._ext_sim(15)
        result = ok(
            sim, "measure.read", {"channel": "ext", "duration_ms": 40, "interval_ms": 10}
        )
        self.assertEqual(result["samples"], 4)
        self.assertEqual(result["range"], "low")
        self.assertEqual(result["range_switches"], 1)
        self.assertEqual(result["range_mode"], "auto")
        self.assertEqual(result["avg"], {"mv": 5000, "ma": 15, "mw": 75})
        self.assertEqual(clock.now_ms, 40)
        events = drain(sim)
        state_events = [e for e in events if e["event"] == "power.state"]
        self.assertEqual(len(state_events), 1)
        self.assertEqual(state_events[0]["data"]["ext_range"], "low")
        self.assertEqual(state_events[0]["ts_ms"], 0)

    def test_thresholds_and_hysteresis(self) -> None:
        sim, _ = self._ext_sim(20)
        # Exactly 20 mA on HIGH does not switch.
        result = ok(
            sim, "measure.read", {"channel": "ext", "duration_ms": 30, "interval_ms": 10}
        )
        self.assertEqual(result["range"], "high")
        self.assertEqual(result["range_switches"], 0)
        self.assertEqual(result["avg"], {"mv": 5000, "ma": 20, "mw": 100})

        # 19 mA: first sample on HIGH, then LOW.
        ok(sim, "sim.set", {"ext_load_ma": 19})
        result = ok(
            sim, "measure.read", {"channel": "ext", "duration_ms": 40, "interval_ms": 10}
        )
        self.assertEqual(result["samples"], 4)
        self.assertEqual(result["range"], "low")
        self.assertEqual(result["range_switches"], 1)
        self.assertEqual(result["avg"], {"mv": 5000, "ma": 19, "mw": 95})
        events = [e for e in drain(sim) if e["event"] == "power.state"]
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["data"]["ext_range"], "low")

        # 30 mA in LOW stays LOW (switch only above 30).
        ok(sim, "sim.set", {"ext_load_ma": 30})
        result = ok(
            sim, "measure.read", {"channel": "ext", "duration_ms": 30, "interval_ms": 10}
        )
        self.assertEqual(result["range"], "low")
        self.assertEqual(result["range_switches"], 0)
        self.assertEqual(result["avg"], {"mv": 5000, "ma": 30, "mw": 150})

        # 31 mA in LOW: first sample LOW, then HIGH.
        ok(sim, "sim.set", {"ext_load_ma": 31})
        result = ok(
            sim, "measure.read", {"channel": "ext", "duration_ms": 40, "interval_ms": 10}
        )
        self.assertEqual(result["samples"], 4)
        self.assertEqual(result["range"], "high")
        self.assertEqual(result["range_switches"], 1)
        self.assertEqual(result["last"], {"mv": 5000, "ma": 31, "mw": 155})
        events = [e for e in drain(sim) if e["event"] == "power.state"]
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["data"]["ext_range"], "high")

    def test_low_range_clamps_current_like_firmware_mock(self) -> None:
        sim, _ = self._ext_sim(10)
        result = ok(
            sim, "measure.read", {"channel": "ext", "duration_ms": 20, "interval_ms": 10}
        )
        self.assertEqual(result["range"], "low")
        # 100 mA on the LOW shunt reads clamped at 50 mA; the sample after the
        # switch to HIGH reads 100 mA.
        ok(sim, "sim.set", {"ext_load_ma": 100})
        result = ok(
            sim, "measure.read", {"channel": "ext", "duration_ms": 20, "interval_ms": 10}
        )
        self.assertEqual(result["samples"], 2)
        self.assertEqual(result["min"]["ma"], 50)
        self.assertEqual(result["max"]["ma"], 100)
        self.assertEqual(result["last"]["ma"], 100)
        self.assertEqual(result["range"], "high")
        self.assertEqual(result["range_switches"], 1)
        self.assertEqual(result["avg"]["ma"], 75)
        self.assertEqual(result["avg"]["mw"], 375)

    def test_unpowered_ext_does_not_auto_range_and_on_starts_high(self) -> None:
        sim, clock = make_sim()
        ok(sim, "sim.set", {"source": "ext", "ext_load_ma": 10})
        sim.drain_events()
        result = ok(
            sim, "measure.read", {"channel": "ext", "duration_ms": 20, "interval_ms": 10}
        )
        self.assertEqual(result["samples"], 2)
        self.assertEqual(result["avg"], {"mv": 0, "ma": 0, "mw": 0})
        self.assertEqual(result["range"], "high")
        self.assertEqual(result["range_switches"], 0)
        self.assertEqual(drain(sim), [])

        ok(sim, "power.ext.on")
        drain(sim)
        result = ok(
            sim, "measure.read", {"channel": "ext", "duration_ms": 40, "interval_ms": 10}
        )
        self.assertEqual(result["range"], "low")
        self.assertEqual(result["range_switches"], 1)
        self.assertEqual(result["avg"], {"mv": 5000, "ma": 10, "mw": 50})

    def test_forced_high_and_back_to_auto(self) -> None:
        sim, _ = self._ext_sim(10)
        result = ok(
            sim, "measure.read", {"channel": "ext", "duration_ms": 20, "interval_ms": 10}
        )
        self.assertEqual(result["range"], "low")
        ok(sim, "power.ext.range.set", {"mode": "high"})
        drain(sim)
        result = ok(
            sim, "measure.read", {"channel": "ext", "duration_ms": 40, "interval_ms": 10}
        )
        self.assertEqual(result["range"], "high")
        self.assertEqual(result["range_mode"], "high")
        self.assertEqual(result["range_switches"], 0)
        # Forced HIGH has a 5000 mA clamp, so 10 mA is not clamped.
        self.assertEqual(result["avg"], {"mv": 5000, "ma": 10, "mw": 50})
        events = drain(sim)
        self.assertEqual(events, [])

        ok(sim, "power.ext.range.set", {"mode": "auto"})
        drain(sim)
        result = ok(
            sim, "measure.read", {"channel": "ext", "duration_ms": 40, "interval_ms": 10}
        )
        self.assertEqual(result["range"], "low")
        self.assertEqual(result["range_switches"], 1)

    def test_auto_range_restarts_high_on_ext_cycle(self) -> None:
        sim, _ = self._ext_sim(10)
        ok(sim, "measure.read", {"channel": "ext", "duration_ms": 20, "interval_ms": 10})
        self.assertEqual(ok(sim, "info")["ext"]["range"], "low")
        drain(sim)
        ok(sim, "power.ext.cycle", {"off_ms": 50})
        self.assertEqual(ok(sim, "info")["ext"]["range"], "high")
        events = [e for e in drain(sim) if e["event"] == "power.state"]
        self.assertEqual(events[-1]["data"]["ext_range"], "high")
        self.assertTrue(events[-1]["data"]["ext_on"])

    def test_telemetry_sample_old_range_then_state_event(self) -> None:
        sim, clock = self._ext_sim(100)
        ok(sim, "telemetry.start", {"channels": ["ext"], "interval_ms": 50})
        events = tick_events(sim, clock, 50)
        self.assertEqual([e["event"] for e in events], ["telemetry.sample"])
        self.assertEqual(
            events[0]["data"]["ext"],
            {"mv": 5000, "ma": 100, "mw": 500, "range": "high"},
        )
        ok(sim, "sim.set", {"ext_load_ma": 10})
        self.assertEqual(drain(sim), [])
        events = tick_events(sim, clock, 100)
        self.assertEqual(
            [e["event"] for e in events],
            ["telemetry.sample", "power.state", "telemetry.sample"],
        )
        first, state, second = events
        self.assertEqual(first["ts_ms"], 100)
        self.assertEqual(
            first["data"]["ext"],
            {"mv": 5000, "ma": 10, "mw": 50, "range": "high"},
        )
        self.assertEqual(state["ts_ms"], 100)
        self.assertEqual(state["data"]["ext_range"], "low")
        self.assertEqual(second["ts_ms"], 150)
        self.assertEqual(
            second["data"]["ext"],
            {"mv": 5000, "ma": 10, "mw": 50, "range": "low"},
        )


class MeasureTests(unittest.TestCase):
    def test_target_sampling_firmware_rule(self) -> None:
        sim, clock = make_sim()
        # duration 40 / interval 10 -> 4 samples at 0, 10, 20, 30; end at 40.
        result = ok(
            sim,
            "measure.read",
            {"channel": "target", "duration_ms": 40, "interval_ms": 10},
        )
        self.assertEqual(result["channel"], "target")
        self.assertEqual(result["samples"], 4)
        self.assertEqual(result["start_ms"], 0)
        self.assertEqual(result["end_ms"], 40)
        self.assertEqual(result["duration_ms"], 40)
        self.assertEqual(result["interval_ms"], 10)
        zeros = {"mv": 0, "ma": 0, "mw": 0}
        for group in ("avg", "min", "max", "last"):
            self.assertEqual(result[group], zeros, group)
        self.assertEqual(clock.now_ms, 40)
        for key in ("range", "range_mode", "range_switches", "active", "range_switched"):
            self.assertNotIn(key, result)
        for key in ("start_ts_ms", "end_ts_ms", "avg_mv", "range_switched"):
            self.assertNotIn(key, result)

        # 25 / 10 -> 3 samples at 0/10/20, ending at 25; starts at t=40.
        result = ok(
            sim,
            "measure.read",
            {"channel": "target", "duration_ms": 25, "interval_ms": 10},
        )
        self.assertEqual(result["samples"], 3)
        self.assertEqual(result["start_ms"], 40)
        self.assertEqual(result["end_ms"], 65)
        self.assertEqual(clock.now_ms, 65)

        # 100 / 50 -> 2 samples (no sample at t=+duration).
        result = ok(
            sim,
            "measure.read",
            {"channel": "target", "duration_ms": 100, "interval_ms": 50},
        )
        self.assertEqual(result["samples"], 2)

    def test_default_interval_100_and_min_duration(self) -> None:
        sim, clock = make_sim()
        result = ok(sim, "measure.read", {"channel": "target", "duration_ms": 250})
        self.assertEqual(result["interval_ms"], 100)
        self.assertEqual(result["samples"], 3)  # 0, 100, 200
        self.assertEqual(result["end_ms"], 250)
        self.assertEqual(clock.now_ms, 250)
        result = ok(
            sim,
            "measure.read",
            {"channel": "target", "duration_ms": 10, "interval_ms": 1000},
        )
        self.assertEqual(result["samples"], 1)
        self.assertEqual(result["end_ms"] - result["start_ms"], 10)

    def test_target_on_samples(self) -> None:
        sim, _ = make_sim()
        ok(sim, "power.target.set", {"mv": 5000, "ilim_ma": 2500})
        ok(sim, "power.target.on")
        result = ok(
            sim,
            "measure.read",
            {"channel": "target", "duration_ms": 40, "interval_ms": 10},
        )
        expected = {"mv": 5000, "ma": 120, "mw": 600}
        self.assertEqual(result["samples"], 4)
        for group in ("avg", "min", "max", "last"):
            self.assertEqual(result[group], expected, group)

    def test_ext_high_range_and_auto_range_result(self) -> None:
        sim, _ = make_sim()
        ok(sim, "sim.set", {"source": "ext"})
        ok(sim, "power.ext.on")
        # Default simulated ext load is 100 mA at 5000 mV: stays HIGH.
        result = ok(
            sim, "measure.read", {"channel": "ext", "duration_ms": 40, "interval_ms": 10}
        )
        self.assertEqual(result["channel"], "ext")
        self.assertEqual(result["samples"], 4)
        self.assertEqual(result["avg"], {"mv": 5000, "ma": 100, "mw": 500})
        self.assertEqual(result["range"], "high")
        self.assertEqual(result["range_mode"], "auto")
        self.assertEqual(result["range_switches"], 0)
        for key in ("active", "active_changed", "range_switched", "first"):
            self.assertNotIn(key, result)

        # 10 mA load: first sample HIGH then LOW, switches=1.
        ok(sim, "sim.set", {"ext_load_ma": 10})
        result = ok(
            sim, "measure.read", {"channel": "ext", "duration_ms": 40, "interval_ms": 10}
        )
        self.assertEqual(result["range"], "low")
        self.assertEqual(result["range_switches"], 1)
        self.assertEqual(result["avg"], {"mv": 5000, "ma": 10, "mw": 50})

    def test_pd_channel_and_input_alias(self) -> None:
        sim, _ = make_sim()
        result = ok(
            sim,
            "measure.read",
            {"channel": "pd", "duration_ms": 10, "interval_ms": 10},
        )
        self.assertEqual(result["channel"], "pd")
        self.assertEqual(result["avg"], {"mv": 15000, "ma": 500, "mw": 7500})
        self.assertEqual(result["samples"], 1)
        self.assertNotIn("active", result)
        # Host extension: "input" is accepted as a local alias for pd on the
        # simulator (the CLI maps it before sending; firmware only knows pd).
        alias = ok(
            sim,
            "measure.read",
            {"channel": "input", "duration_ms": 10, "interval_ms": 10},
        )
        self.assertEqual(alias["channel"], "pd")
        self.assertEqual(alias["avg"], {"mv": 15000, "ma": 500, "mw": 7500})

        ok(sim, "sim.set", {"input": {"active": "data_5v"}})
        result = ok(
            sim,
            "measure.read",
            {"channel": "pd", "duration_ms": 10, "interval_ms": 10},
        )
        self.assertEqual(result["avg"], {"mv": 5000, "ma": 900, "mw": 4500})

        ok(sim, "sim.set", {"input": {"active": "none"}})
        result = ok(
            sim,
            "measure.read",
            {"channel": "pd", "duration_ms": 10, "interval_ms": 10},
        )
        self.assertEqual(result["avg"], {"mv": 0, "ma": 0, "mw": 0})

    def test_measure_validation_and_unknown_args(self) -> None:
        sim, clock = make_sim()
        self.assertEqual(
            err(sim, "measure.read", {"duration_ms": 100})["error"]["code"], "E_ARG"
        )
        self.assertEqual(
            err(sim, "measure.read", {"channel": "bogus", "duration_ms": 100})["error"][
                "code"
            ],
            "E_ARG",
        )
        self.assertEqual(
            err(sim, "measure.read", {"channel": "target"})["error"]["code"], "E_ARG"
        )
        for duration in (9, 60001):
            with self.subTest(duration=duration):
                self.assertEqual(
                    err(
                        sim,
                        "measure.read",
                        {"channel": "target", "duration_ms": duration},
                    )["error"]["code"],
                    "E_RANGE",
                )
        for interval in (9, 1001):
            with self.subTest(interval=interval):
                self.assertEqual(
                    err(
                        sim,
                        "measure.read",
                        {
                            "channel": "target",
                            "duration_ms": 100,
                            "interval_ms": interval,
                        },
                    )["error"]["code"],
                    "E_RANGE",
                )
        self.assertEqual(clock.now_ms, 0)
        # Unknown args are ignored (firmware behavior).
        result = ok(
            sim,
            "measure.read",
            {"channel": "target", "duration_ms": 10, "future": {"x": 1}},
        )
        self.assertEqual(result["samples"], 1)
        self.assertEqual(result["start_ms"], 0)

    def test_measure_while_telemetry_active_pumps_samples(self) -> None:
        sim, clock = make_sim()
        ok(sim, "telemetry.start", {"channels": ["target", "pd"], "interval_ms": 50})
        drain(sim)
        result = ok(
            sim,
            "measure.read",
            {"channel": "target", "duration_ms": 120, "interval_ms": 30},
        )
        self.assertEqual(result["samples"], 4)  # 0, 30, 60, 90; end 120
        self.assertEqual(result["start_ms"], 0)
        self.assertEqual(result["end_ms"], 120)
        events = drain(sim)
        telemetry = [e for e in events if e["event"] == "telemetry.sample"]
        self.assertEqual([e["ts_ms"] for e in telemetry], [50, 100])
        for event in telemetry:
            self.assertEqual(event["data"]["target"], {"mv": 0, "ma": 0, "mw": 0})
            self.assertEqual(
                event["data"]["pd"], {"mv": 15000, "ma": 500, "mw": 7500}
            )
            self.assertNotIn("input", event["data"])
        self.assertEqual(clock.now_ms, 120)
        self.assertTrue(ok(sim, "info")["telemetry"]["active"])

        # Blocking target cycle also pumps telemetry (t=120 -> 300).
        ok(sim, "sim.set", {"source": "int"})
        drain(sim)
        ok(sim, "power.target.cycle", {"off_ms": 100, "settle_ms": 80})
        events = drain(sim)
        telemetry = [e for e in events if e["event"] == "telemetry.sample"]
        self.assertEqual([e["ts_ms"] for e in telemetry], [150, 200, 250, 300])
        # Target is ON from t=220, so the t=250/300 samples show target power.
        self.assertEqual(
            telemetry[-1]["data"]["target"], {"mv": 3300, "ma": 120, "mw": 396}
        )

    def test_measure_unknown_args_do_not_change_state(self) -> None:
        sim, _ = make_sim()
        ok(sim, "power.target.set", {"mv": 3300, "ilim_ma": 2000})
        ok(
            sim,
            "measure.read",
            {"channel": "target", "duration_ms": 10, "future": 123},
        )
        self.assertEqual(
            ok(sim, "info")["target"],
            {"mv": 3300, "ilim_ma": 2000, "on": False},
        )


class TelemetryTests(unittest.TestCase):
    def test_start_validation_and_inactive_info(self) -> None:
        sim, _ = make_sim()
        cases = [
            {},
            {"interval_ms": 50},
            {"channels": [], "interval_ms": 50},
            {"channels": "target", "interval_ms": 50},
            {"channels": [1], "interval_ms": 50},
            {"channels": ["bogus"], "interval_ms": 50},
            {"channels": ["target", "target"], "interval_ms": 50},
            {"channels": ["target", "ext", "pd", "target"], "interval_ms": 50},
            {"channels": ["pd", "input"], "interval_ms": 50},
            {"channels": ["target"]},
            {"channels": ["target"], "interval_ms": 49},
            {"channels": ["target"], "interval_ms": 1001},
            {"channels": ["target"], "interval_ms": "50"},
            {"channels": ["target"], "interval_ms": True},
        ]
        for args in cases:
            with self.subTest(args=args):
                code = err(sim, "telemetry.start", args)["error"]["code"]
                self.assertIn(code, ("E_ARG", "E_RANGE"))
        self.assertEqual(
            ok(sim, "info")["telemetry"],
            {"active": False, "interval_ms": 0, "channels": []},
        )

    def test_invalid_restart_keeps_running_configuration(self) -> None:
        sim, clock = make_sim()
        reply = ok(
            sim, "telemetry.start", {"channels": ["target"], "interval_ms": 50}
        )
        self.assertEqual(
            reply, {"active": True, "channels": ["target"], "interval_ms": 50}
        )
        for args in (
            {"channels": [], "interval_ms": 100},
            {"channels": ["target"], "interval_ms": 10},
            {"channels": ["nope"], "interval_ms": 100},
            {"channels": ["target", "target"], "interval_ms": 100},
        ):
            with self.subTest(args=args):
                self.assertFalse(call(sim, "telemetry.start", args)["ok"])
                self.assertEqual(drain(sim), [])
        info = ok(sim, "info")["telemetry"]
        self.assertEqual(
            info, {"active": True, "interval_ms": 50, "channels": ["target"]}
        )
        events = tick_events(sim, clock, 50)
        self.assertEqual([e["ts_ms"] for e in events], [50])

    def test_start_normalizes_requested_order_and_stop_shape(self) -> None:
        sim, _ = make_sim()
        result = ok(
            sim,
            "telemetry.start",
            {"channels": ["target", "pd", "ext"], "interval_ms": 100, "future": 1},
        )
        self.assertEqual(
            result,
            {
                "active": True,
                "channels": ["target", "pd", "ext"],
                "interval_ms": 100,
            },
        )
        self.assertEqual(
            ok(sim, "info")["telemetry"],
            {"active": True, "interval_ms": 100, "channels": ["target", "pd", "ext"]},
        )
        # Host extension: input is accepted as an alias and echoed as pd.
        result = ok(
            sim, "telemetry.start", {"channels": ["input"], "interval_ms": 50}
        )
        self.assertEqual(result["channels"], ["pd"])
        stop = ok(sim, "telemetry.stop", {"future": 1})
        self.assertEqual(stop, {"active": False})
        self.assertEqual(
            ok(sim, "info")["telemetry"],
            {"active": False, "interval_ms": 0, "channels": []},
        )
        self.assertEqual(ok(sim, "telemetry.stop"), {"active": False})

    def test_scheduling_tick_semantics_and_samples(self) -> None:
        sim, clock = make_sim()
        ok(
            sim,
            "telemetry.start",
            {"channels": ["target", "ext", "pd"], "interval_ms": 100},
        )
        self.assertEqual(clock.now_ms, 0)
        self.assertEqual(drain(sim), [])
        events = tick_events(sim, clock, 250)
        telemetry = [e for e in events if e["event"] == "telemetry.sample"]
        self.assertEqual([e["ts_ms"] for e in telemetry], [100, 200])
        for event in telemetry:
            self.assertEqual(set(event), {"event", "ts_ms", "data"})
            data = event["data"]
            self.assertEqual(set(data), {"target", "ext", "pd"})
            self.assertEqual(data["target"], {"mv": 0, "ma": 0, "mw": 0})
            self.assertEqual(
                data["ext"], {"mv": 0, "ma": 0, "mw": 0, "range": "high"}
            )
            self.assertEqual(data["pd"], {"mv": 15000, "ma": 500, "mw": 7500})
        events = tick_events(sim, clock, 100)
        self.assertEqual([e["ts_ms"] for e in events], [300])

    def test_missed_slots_are_skipped_not_burst_replayed(self) -> None:
        sim, clock = make_sim()
        ok(sim, "telemetry.start", {"channels": ["target"], "interval_ms": 100})
        clock.advance(350)
        telemetry = drain(sim)
        # One tick at t=350 sees the overdue schedule and emits one sample at
        # the tick time; missed slots (100/200/300) are skipped.
        self.assertEqual([e["ts_ms"] for e in telemetry], [350])
        self.assertEqual([e["ts_ms"] for e in drain(sim)], [])
        clock.advance(50)  # t=400: next_due is 350+100=450
        self.assertEqual(drain(sim), [])
        clock.advance(50)  # t=450
        self.assertEqual([e["ts_ms"] for e in drain(sim)], [450])

    def test_subset_and_null_channels(self) -> None:
        sim, clock = make_sim()
        result = ok(
            sim, "telemetry.start", {"channels": ["pd", "ext"], "interval_ms": 50}
        )
        self.assertEqual(result["channels"], ["pd", "ext"])
        self.assertEqual(ok(sim, "info")["telemetry"]["channels"], ["pd", "ext"])
        events = tick_events(sim, clock, 100)
        telemetry = [e for e in events if e["event"] == "telemetry.sample"]
        self.assertEqual([e["ts_ms"] for e in telemetry], [50, 100])
        for event in telemetry:
            data = event["data"]
            self.assertIsNone(data["target"])
            self.assertEqual(set(data["ext"]), {"mv", "ma", "mw", "range"})
            self.assertEqual(set(data["pd"]), {"mv", "ma", "mw"})

    def test_stop_stops_events_and_clears_config(self) -> None:
        sim, clock = make_sim()
        ok(sim, "telemetry.start", {"channels": ["target"], "interval_ms": 50})
        events = tick_events(sim, clock, 100)
        self.assertEqual(len(events), 2)
        ok(sim, "telemetry.stop")
        events = tick_events(sim, clock, 200)
        self.assertEqual(events, [])
        self.assertEqual(
            ok(sim, "info")["telemetry"],
            {"active": False, "interval_ms": 0, "channels": []},
        )

    def test_restart_resets_schedule(self) -> None:
        sim, clock = make_sim()
        ok(sim, "telemetry.start", {"channels": ["target"], "interval_ms": 100})
        events = tick_events(sim, clock, 100)
        self.assertEqual([e["ts_ms"] for e in events], [100])
        ok(sim, "telemetry.start", {"channels": ["target"], "interval_ms": 200})
        events = tick_events(sim, clock, 250)
        self.assertEqual([e["ts_ms"] for e in events], [300])
        events = tick_events(sim, clock, 150)
        self.assertEqual([e["ts_ms"] for e in events], [500])

    def test_target_samples_follow_output_state(self) -> None:
        sim, clock = make_sim()
        ok(sim, "power.target.set", {"mv": 3300, "ilim_ma": 2000})
        ok(sim, "power.target.on")
        ok(sim, "sim.set", {"target_load_ma": 200})
        drain(sim)
        ok(sim, "telemetry.start", {"channels": ["target"], "interval_ms": 50})
        events = tick_events(sim, clock, 100)
        telemetry = [e for e in events if e["event"] == "telemetry.sample"]
        self.assertEqual([e["ts_ms"] for e in telemetry], [50, 100])
        for event in telemetry:
            self.assertEqual(
                event["data"]["target"], {"mv": 3300, "ma": 200, "mw": 660}
            )
            self.assertIsNone(event["data"]["ext"])
            self.assertIsNone(event["data"]["pd"])
        ok(sim, "sim.set", {"source": "off"})
        drain(sim)
        events = tick_events(sim, clock, 50)
        telemetry = [e for e in events if e["event"] == "telemetry.sample"]
        self.assertEqual([e["ts_ms"] for e in telemetry], [150])
        self.assertEqual(
            telemetry[0]["data"]["target"], {"mv": 0, "ma": 0, "mw": 0}
        )


class GpioTests(unittest.TestCase):
    def test_defaults_and_read_shapes(self) -> None:
        sim, _ = make_sim()
        self.assertEqual(
            ok(sim, "gpio.read"),
            {"ports": {"ctrl": [0, 0, 0, 0], "exp": [0, 0, 0, 0]}},
        )
        self.assertEqual(
            ok(sim, "gpio.read", {"port": "ctrl"}),
            {"port": "ctrl", "values": [0, 0, 0, 0]},
        )
        self.assertEqual(
            ok(sim, "gpio.read", {"port": "exp"}),
            {"port": "exp", "values": [0, 0, 0, 0]},
        )

    def test_config_write_read_and_input_levels(self) -> None:
        sim, _ = make_sim()
        ok(sim, "sim.set", {"gpio_input": {"exp": [0, 1, 1, 0]}})
        self.assertEqual(
            ok(sim, "gpio.read", {"port": "exp"})["values"], [0, 1, 1, 0]
        )
        self.assertEqual(
            ok(sim, "gpio.config", {"port": "exp", "channel": 0, "dir": "out"}),
            {"port": "exp", "channel": 0, "dir": "out"},
        )
        # in -> out drives the latch low before enabling the driver.
        self.assertEqual(
            ok(sim, "gpio.read", {"port": "exp"})["values"], [0, 1, 1, 0]
        )
        ok(sim, "gpio.write", {"port": "exp", "channel": 0, "value": 1})
        self.assertEqual(
            ok(sim, "gpio.read", {"port": "exp"})["values"], [1, 1, 1, 0]
        )
        # out -> out keeps the latch.
        ok(sim, "gpio.config", {"port": "exp", "channel": 0, "dir": "out"})
        self.assertEqual(
            ok(sim, "gpio.read", {"port": "exp"})["values"], [1, 1, 1, 0]
        )
        # out -> in returns to high-Z and clears the latch; external level shows.
        ok(sim, "gpio.config", {"port": "exp", "channel": 0, "dir": "in"})
        self.assertEqual(
            ok(sim, "gpio.read", {"port": "exp"})["values"], [0, 1, 1, 0]
        )
        err_response = err(
            sim, "gpio.write", {"port": "exp", "channel": 0, "value": 1}
        )
        self.assertEqual(err_response["error"]["code"], "E_STATE")

    def test_in_to_out_clears_previous_latch(self) -> None:
        sim, _ = make_sim()
        ok(sim, "gpio.config", {"port": "exp", "channel": 0, "dir": "out"})
        ok(sim, "gpio.write", {"port": "exp", "channel": 0, "value": 1})
        ok(sim, "gpio.config", {"port": "exp", "channel": 0, "dir": "in"})
        ok(sim, "gpio.config", {"port": "exp", "channel": 0, "dir": "out"})
        self.assertEqual(
            ok(sim, "gpio.read", {"port": "exp"})["values"], [0, 0, 0, 0]
        )

    def test_ctrl_and_exp_ports_are_independent(self) -> None:
        sim, _ = make_sim()
        ok(sim, "gpio.config", {"port": "ctrl", "channel": 3, "dir": "out"})
        ok(sim, "gpio.write", {"port": "ctrl", "channel": 3, "value": 1})
        self.assertEqual(
            ok(sim, "gpio.read"),
            {"ports": {"ctrl": [0, 0, 0, 1], "exp": [0, 0, 0, 0]}},
        )
        self.assertEqual(
            ok(sim, "gpio.read", {"port": "exp"})["values"], [0, 0, 0, 0]
        )

    def test_write_requires_output_direction(self) -> None:
        sim, _ = make_sim()
        response = err(
            sim, "gpio.write", {"port": "exp", "channel": 0, "value": 1}
        )
        self.assertEqual(response["error"]["code"], "E_STATE")
        ok(sim, "gpio.config", {"port": "exp", "channel": 0, "dir": "out"})
        response = err(sim, "gpio.write", {"port": "ctrl", "channel": 0, "value": 1})
        self.assertEqual(response["error"]["code"], "E_STATE")

    def test_gpio_validation_and_unknown_args(self) -> None:
        sim, _ = make_sim()
        self.assertEqual(
            err(sim, "gpio.config", {"port": "exp", "channel": 0})["error"]["code"],
            "E_ARG",
        )
        self.assertEqual(
            err(sim, "gpio.config", {"port": "exp", "channel": 4, "dir": "out"})[
                "error"
            ]["code"],
            "E_RANGE",
        )
        self.assertEqual(
            err(sim, "gpio.config", {"port": "exp", "channel": 0, "dir": "sideways"})[
                "error"
            ]["code"],
            "E_ARG",
        )
        self.assertEqual(
            err(sim, "gpio.config", {"port": "bad", "channel": 0, "dir": "out"})[
                "error"
            ]["code"],
            "E_ARG",
        )
        self.assertEqual(
            err(sim, "gpio.config", {"port": "exp", "channel": True, "dir": "out"})[
                "error"
            ]["code"],
            "E_ARG",
        )
        self.assertEqual(
            err(sim, "gpio.read", {"port": "bad"})["error"]["code"], "E_ARG"
        )
        ok(sim, "gpio.config", {"port": "exp", "channel": 0, "dir": "out"})
        self.assertEqual(
            err(sim, "gpio.write", {"port": "exp", "channel": 0, "value": 2})[
                "error"
            ]["code"],
            "E_RANGE",
        )
        self.assertEqual(
            err(sim, "gpio.write", {"port": "exp", "channel": 0, "value": True})[
                "error"
            ]["code"],
            "E_ARG",
        )
        self.assertEqual(
            err(sim, "gpio.write", {"port": "exp", "channel": 5, "value": 1})[
                "error"
            ]["code"],
            "E_RANGE",
        )
        # Unknown args ignored (firmware behavior).
        self.assertEqual(
            ok(sim, "gpio.read", {"port": "exp", "future": 1}),
            {"port": "exp", "values": [0, 0, 0, 0]},
        )


class FaultAndVtrefTests(unittest.TestCase):
    def test_target_overcurrent_latch_and_clear(self) -> None:
        sim, _ = make_sim()
        ok(sim, "sim.set", {"target_load_ma": 2500})
        drain(sim)
        response = err(sim, "power.target.on")
        self.assertEqual(response["error"]["code"], "E_SAFETY")
        info = ok(sim, "info")
        self.assertFalse(info["target"]["on"])
        self.assertEqual(
            info["target"]["fault"], {"code": "E_OVERCURRENT", "latched": True}
        )
        events = drain(sim)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["event"], "fault")
        self.assertEqual(
            events[0]["data"],
            {"code": "E_OVERCURRENT", "channel": "target", "latched": True},
        )
        self.assertEqual(err(sim, "power.target.on")["error"]["code"], "E_STATE")
        ok(sim, "sim.set", {"target_load_ma": 1000})
        self.assertEqual(err(sim, "power.target.on")["error"]["code"], "E_STATE")
        ok(sim, "sim.set", {"target_load_ma": 2500})
        self.assertEqual(err(sim, "fault.clear")["error"]["code"], "E_STATE")
        self.assertEqual(
            ok(sim, "info")["target"]["fault"],
            {"code": "E_OVERCURRENT", "latched": True},
        )
        ok(sim, "sim.set", {"target_load_ma": 1000})
        result = ok(sim, "fault.clear")
        self.assertEqual(result, {"cleared": True, "faults": []})
        self.assertIsNone(ok(sim, "info")["target"].get("fault"))
        self.assertTrue(ok(sim, "power.target.on")["on"])
        self.assertEqual(ok(sim, "fault.clear"), {"cleared": False, "faults": []})

    def test_load_increase_while_target_on_trips_immediately(self) -> None:
        sim, _ = make_sim()
        ok(sim, "power.target.on")
        drain(sim)
        ok(sim, "sim.set", {"target_load_ma": 2500})
        events = drain(sim)
        self.assertEqual([e["event"] for e in events], ["fault", "power.state"])
        self.assertFalse(events[1]["data"]["target_on"])
        info = ok(sim, "info")
        self.assertFalse(info["target"]["on"])
        self.assertEqual(info["target"]["fault"]["code"], "E_OVERCURRENT")
        ok(sim, "sim.set", {"target_load_ma": 1500})
        ok(sim, "fault.clear")
        ok(sim, "power.target.set", {"mv": 3300, "ilim_ma": 1500})
        self.assertTrue(ok(sim, "power.target.on")["on"])

    def test_ext_overcurrent_latch(self) -> None:
        sim, _ = make_sim()
        ok(sim, "sim.set", {"source": "ext", "ext_load_ma": 6000})
        drain(sim)
        response = err(sim, "power.ext.on")
        self.assertEqual(response["error"]["code"], "E_SAFETY")
        info = ok(sim, "info")
        self.assertFalse(info["ext"]["on"])
        self.assertEqual(
            info["ext"]["fault"], {"code": "E_OVERCURRENT", "latched": True}
        )
        events = drain(sim)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["event"], "fault")
        self.assertEqual(events[0]["data"]["channel"], "ext")
        self.assertEqual(err(sim, "power.ext.on")["error"]["code"], "E_STATE")
        self.assertEqual(err(sim, "fault.clear")["error"]["code"], "E_STATE")
        ok(sim, "sim.set", {"ext_load_ma": 4000})
        self.assertEqual(ok(sim, "fault.clear"), {"cleared": True, "faults": []})
        self.assertTrue(ok(sim, "power.ext.on")["on"])
        result = ok(
            sim, "measure.read", {"channel": "ext", "duration_ms": 20, "interval_ms": 10}
        )
        self.assertEqual(result["avg"]["ma"], 4000)
        self.assertEqual(result["range"], "high")

    def test_ext_at_full_scale_is_allowed(self) -> None:
        sim, _ = make_sim()
        ok(sim, "sim.set", {"source": "ext", "ext_load_ma": EXT_CURRENT_MAX_MA})
        self.assertTrue(ok(sim, "power.ext.on")["on"])
        result = ok(
            sim, "measure.read", {"channel": "ext", "duration_ms": 10, "interval_ms": 10}
        )
        self.assertEqual(result["avg"]["ma"], EXT_CURRENT_MAX_MA)
        self.assertIsNone(ok(sim, "info")["ext"].get("fault"))

    def test_load_increase_while_ext_on_trips(self) -> None:
        sim, _ = make_sim()
        ok(sim, "sim.set", {"source": "ext", "ext_load_ma": 1000})
        ok(sim, "power.ext.on")
        drain(sim)
        ok(sim, "sim.set", {"ext_load_ma": 5500})
        events = drain(sim)
        self.assertEqual([e["event"] for e in events], ["fault", "power.state"])
        info = ok(sim, "info")
        self.assertFalse(info["ext"]["on"])
        self.assertEqual(info["ext"]["fault"]["code"], "E_OVERCURRENT")

    def test_external_vtref_blocks_target_on(self) -> None:
        sim, _ = make_sim()
        ok(sim, "sim.set", {"external_vtref_mv": 1800})
        drain(sim)
        response = err(sim, "power.target.on")
        self.assertEqual(response["error"]["code"], "E_SAFETY")
        self.assertIn("VTREF", response["error"]["message"])
        info = ok(sim, "info")
        self.assertFalse(info["target"]["on"])
        self.assertNotIn("fault", info["target"])
        self.assertEqual(info["vtref_mv"], 1800)
        self.assertEqual(drain(sim), [])
        ok(sim, "sim.set", {"external_vtref_mv": 0})
        self.assertTrue(ok(sim, "power.target.on")["on"])
        self.assertEqual(ok(sim, "info")["vtref_mv"], 3300)

    def test_external_vtref_cannot_be_applied_while_target_on(self) -> None:
        sim, _ = make_sim()
        ok(sim, "power.target.on")
        drain(sim)
        response = err(sim, "sim.set", {"external_vtref_mv": 1800})
        self.assertEqual(response["error"]["code"], "E_STATE")
        info = ok(sim, "info")
        self.assertTrue(info["target"]["on"])
        self.assertEqual(info["vtref_mv"], 3300)
        self.assertEqual(drain(sim), [])

class SimSetTests(unittest.TestCase):
    def test_source_switch_forces_unselected_outputs_off(self) -> None:
        sim, _ = make_sim()
        ok(sim, "power.target.on")
        drain(sim)
        result = ok(sim, "sim.set", {"source": "ext"})
        self.assertEqual(result["source"], "ext")
        info = ok(sim, "info")
        self.assertFalse(info["target"]["on"])
        self.assertEqual(info["source"], "ext")
        events = drain(sim)
        self.assertEqual([e["event"] for e in events], ["power.state"])
        self.assertFalse(events[0]["data"]["target_on"])
        self.assertEqual(events[0]["data"]["source"], "ext")
        ok(sim, "power.ext.on")
        drain(sim)
        ok(sim, "sim.set", {"source": "int"})
        info = ok(sim, "info")
        self.assertFalse(info["ext"]["on"])
        events = drain(sim)
        self.assertEqual(len(events), 1)
        self.assertFalse(events[0]["data"]["ext_on"])

    def test_source_off_forces_both_off(self) -> None:
        sim, _ = make_sim()
        ok(sim, "power.target.on")
        ok(sim, "sim.set", {"source": "ext"})
        ok(sim, "power.ext.on")
        drain(sim)
        ok(sim, "sim.set", {"source": "off"})
        info = ok(sim, "info")
        self.assertFalse(info["target"]["on"])
        self.assertFalse(info["ext"]["on"])
        events = drain(sim)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["event"], "power.state")

    def test_sim_set_validation_and_default_config(self) -> None:
        sim, _ = make_sim()
        self.assertEqual(err(sim, "sim.set", {"source": "bogus"})["error"]["code"], "E_ARG")
        self.assertEqual(err(sim, "sim.set", {"target_load_ma": -1})["error"]["code"], "E_RANGE")
        self.assertEqual(err(sim, "sim.set", {"target_load_ma": 5001})["error"]["code"], "E_RANGE")
        self.assertEqual(err(sim, "sim.set", {"ext_load_ma": 8001})["error"]["code"], "E_RANGE")
        self.assertEqual(err(sim, "sim.set", {"ext_supply_mv": 30001})["error"]["code"], "E_RANGE")
        self.assertEqual(
            err(sim, "sim.set", {"external_vtref_mv": 5501})["error"]["code"], "E_RANGE"
        )
        self.assertEqual(err(sim, "sim.set", {"unknown": 1})["error"]["code"], "E_ARG")
        self.assertEqual(err(sim, "sim.set", {"input": "data_5v"})["error"]["code"], "E_ARG")
        self.assertEqual(err(sim, "sim.set", {"input": {"bogus": 1}})["error"]["code"], "E_ARG")
        self.assertEqual(
            err(sim, "sim.set", {"input": {"active": "bogus"}})["error"]["code"], "E_ARG"
        )
        self.assertEqual(
            err(sim, "sim.set", {"input": {"active": "none", "mv": 5000}})["error"]["code"],
            "E_ARG",
        )
        self.assertEqual(
            err(sim, "sim.set", {"gpio_input": {"bad": [0, 0, 0, 0]}})["error"]["code"],
            "E_ARG",
        )
        self.assertEqual(
            err(sim, "sim.set", {"gpio_input": {"exp": [0, 0, 0]}})["error"]["code"], "E_ARG"
        )
        self.assertEqual(
            err(sim, "sim.set", {"gpio_input": {"exp": [0, 0, 2, 0]}})["error"]["code"], "E_ARG"
        )
        # Empty sim.set returns the firmware-aligned default environment.
        self.assertEqual(
            ok(sim, "sim.set", {}),
            {
                "source": "int",
                "target_load_ma": 120,
                "ext_load_ma": 100,
                "ext_supply_mv": 5000,
                "external_vtref_mv": 0,
                "input": {"active": "data_hv", "mv": 15000, "ma": 500},
                "faults": {"target": None, "ext": None},
                "gpio_input": {"ctrl": [0, 0, 0, 0], "exp": [0, 0, 0, 0]},
            },
        )

    def test_input_source_changes_and_events(self) -> None:
        sim, _ = make_sim()
        result = ok(sim, "sim.set", {"input": {"active": "pd_power"}})
        self.assertEqual(result["input"], {"active": "pd_power", "mv": 15000, "ma": 500})
        events = drain(sim)
        self.assertEqual([e["event"] for e in events], ["input.state"])
        self.assertEqual(events[0]["data"]["active"], "pd_power")
        self.assertEqual(events[0]["data"]["valid"], ["pd_power", "data_5v"])
        self.assertIn("ts_ms", events[0]["data"])
        info = ok(sim, "info")
        self.assertEqual(info["input"]["mw"], 7500)
        self.assertEqual(info["input"]["valid"], ["pd_power", "data_5v"])

        ok(sim, "sim.set", {"input": {"active": "data_5v"}})
        events = drain(sim)
        self.assertEqual(events[0]["data"]["valid"], ["data_5v"])
        self.assertEqual(ok(sim, "info")["input"]["mv"], 5000)

        ok(sim, "sim.set", {"input": {"mv": 4800}})
        self.assertEqual(drain(sim), [])
        input_data = ok(sim, "info")["input"]
        self.assertEqual(
            (input_data["active"], input_data["mv"], input_data["ma"]),
            ("data_5v", 4800, 900),
        )

        ok(sim, "sim.set", {"input": {"active": "none"}})
        input_data = ok(sim, "info")["input"]
        self.assertEqual(
            input_data, {"active": "none", "mv": 0, "ma": 0, "mw": 0, "valid": []}
        )
        events = drain(sim)
        self.assertEqual(events[0]["data"]["active"], "none")
        self.assertEqual(events[0]["data"]["valid"], [])

        ok(sim, "sim.set", {"input": {"active": "data_hv"}})
        input_data = ok(sim, "info")["input"]
        self.assertEqual((input_data["mv"], input_data["ma"]), (15000, 500))

    def test_gpio_input_is_read_only_for_input_pins(self) -> None:
        sim, _ = make_sim()
        result = ok(sim, "sim.set", {"gpio_input": {"ctrl": [1, 0, 1, 0]}})
        self.assertEqual(
            result["gpio_input"], {"ctrl": [1, 0, 1, 0], "exp": [0, 0, 0, 0]}
        )
        self.assertEqual(
            ok(sim, "gpio.read", {"port": "ctrl"})["values"], [1, 0, 1, 0]
        )

    def test_load_boundaries_accepted_while_off(self) -> None:
        sim, _ = make_sim()
        result = ok(sim, "sim.set", {"target_load_ma": 5000, "ext_load_ma": 8000})
        self.assertEqual(result["target_load_ma"], 5000)
        self.assertEqual(result["ext_load_ma"], 8000)
        self.assertNotIn("fault", ok(sim, "info")["target"])
        self.assertNotIn("fault", ok(sim, "info")["ext"])


class RequestEnvelopeTests(unittest.TestCase):
    def test_unknown_command(self) -> None:
        sim, _ = make_sim()
        response = call(sim, "nope")
        self.assertEqual(response["id"], 1)
        self.assertFalse(response["ok"])
        self.assertEqual(response["error"]["code"], "E_UNKNOWN")
        self.assertNotIn("result", response)

    def test_invalid_envelopes_get_id_zero(self) -> None:
        sim, _ = make_sim()
        cases = [
            {"cmd": "info"},
            {"id": 0, "cmd": "info"},
            {"id": True, "cmd": "info"},
            {"id": "1", "cmd": "info"},
            {"id": None, "cmd": "info"},
        ]
        for payload in cases:
            with self.subTest(payload=payload):
                response = sim.handle_request(payload)
                self.assertEqual(response["id"], 0)
                self.assertFalse(response["ok"])
                self.assertEqual(response["error"]["code"], "E_ARG")

    def test_args_null_and_bad_args_echo_valid_id(self) -> None:
        sim, _ = make_sim()
        response = sim.handle_request({"id": 7, "cmd": "info", "args": None})
        self.assertEqual(response["id"], 7)
        self.assertEqual(response["error"]["code"], "E_ARG")
        response = sim.handle_request({"id": 8, "cmd": "info", "args": []})
        self.assertEqual(response["id"], 8)
        self.assertEqual(response["error"]["code"], "E_ARG")

    def test_whitespace_command_is_unknown(self) -> None:
        sim, _ = make_sim()
        response = sim.handle_request({"id": 9, "cmd": "   "})
        self.assertEqual(response["id"], 9)
        self.assertEqual(response["error"]["code"], "E_UNKNOWN")

    def test_unknown_top_level_and_argument_fields_ignored(self) -> None:
        sim, _ = make_sim()
        response = sim.handle_request(
            {"id": 10, "cmd": "info", "args": {"future": [1, 2, 3]}, "future": 1}
        )
        self.assertEqual(response["id"], 10)
        self.assertTrue(response["ok"])

    def test_command_error_echoes_request_id(self) -> None:
        sim, _ = make_sim()
        response = call(sim, "power.target.set", {}, rid=77)
        self.assertEqual(response["id"], 77)
        self.assertFalse(response["ok"])
        self.assertNotIn("result", response)

    def test_errors_do_not_change_state(self) -> None:
        sim, _ = make_sim(source="off")
        err(sim, "power.target.on")
        err(sim, "power.target.set", {"mv": 9999})
        err(sim, "power.ext.on")
        info = ok(sim, "info")
        self.assertEqual(info["target"], {"mv": 3300, "ilim_ma": 2000, "on": False})
        self.assertFalse(info["ext"]["on"])


class PersistenceTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.state_path = os.path.join(self._tmp.name, "state.json")

    def test_state_round_trip(self) -> None:
        sim, clock = make_sim(state_file=self.state_path)
        ok(
            sim,
            "sim.set",
            {
                "source": "ext",
                "ext_load_ma": 15,
                "target_load_ma": 220,
                "input": {"active": "data_5v"},
                "gpio_input": {"exp": [1, 0, 1, 0]},
            },
        )
        ok(sim, "gpio.config", {"port": "exp", "channel": 0, "dir": "out"})
        ok(sim, "gpio.write", {"port": "exp", "channel": 0, "value": 1})
        ok(sim, "power.ext.range.set", {"mode": "high"})
        ok(sim, "power.ext.on")
        ok(sim, "telemetry.start", {"channels": ["ext"], "interval_ms": 100})
        self.assertTrue(os.path.exists(self.state_path))

        restored, restored_clock = make_sim(state_file=self.state_path)
        self.assertEqual(restored_clock.now_ms, 0)
        info = ok(restored, "info")
        self.assertEqual(info["source"], "ext")
        self.assertTrue(info["ext"]["on"])
        self.assertEqual(info["ext"]["range_mode"], "high")
        self.assertEqual(info["ext"]["range"], "high")
        self.assertEqual(info["input"]["active"], "data_5v")
        self.assertEqual(info["input"]["mv"], 5000)
        self.assertEqual(info["input"]["ma"], 900)
        self.assertFalse(info["telemetry"]["active"])
        self.assertEqual(
            info["telemetry"], {"active": False, "interval_ms": 0, "channels": []}
        )
        self.assertEqual(
            ok(restored, "gpio.read", {"port": "exp"})["values"], [1, 0, 1, 0]
        )
        self.assertEqual(ok(restored, "sim.set", {})["target_load_ma"], 220)
        result = ok(
            restored,
            "measure.read",
            {"channel": "ext", "duration_ms": 20, "interval_ms": 10},
        )
        self.assertEqual(result["avg"]["ma"], 15)
        self.assertEqual(result["range"], "high")

    def test_target_state_and_fault_persist(self) -> None:
        sim, _ = make_sim(state_file=self.state_path)
        ok(sim, "power.target.set", {"mv": 5000, "ilim_ma": 2500})
        ok(sim, "power.target.on")
        restored, _ = make_sim(state_file=self.state_path)
        info = ok(restored, "info")
        self.assertTrue(info["target"]["on"])
        self.assertEqual(info["target"]["mv"], 5000)
        self.assertEqual(info["target"]["ilim_ma"], 2500)

        ok(restored, "sim.set", {"target_load_ma": 2600})
        events = drain(restored)
        self.assertEqual([e["event"] for e in events], ["fault", "power.state"])
        again, _ = make_sim(state_file=self.state_path)
        info = ok(again, "info")
        self.assertFalse(info["target"]["on"])
        self.assertEqual(info["target"]["fault"]["code"], "E_OVERCURRENT")
        self.assertEqual(err(again, "power.target.on")["error"]["code"], "E_STATE")

    def test_auto_range_state_persists(self) -> None:
        sim, _ = make_sim(state_file=self.state_path)
        ok(sim, "sim.set", {"source": "ext", "ext_load_ma": 15})
        ok(sim, "power.ext.on")
        ok(
            sim,
            "measure.read",
            {"channel": "ext", "duration_ms": 20, "interval_ms": 10},
        )
        self.assertEqual(ok(sim, "info")["ext"]["range"], "low")
        restored, _ = make_sim(state_file=self.state_path)
        info = ok(restored, "info")
        self.assertTrue(info["ext"]["on"])
        self.assertEqual(info["ext"]["range"], "low")
        self.assertEqual(info["ext"]["range_mode"], "auto")

    def test_fresh_ignores_existing_state(self) -> None:
        sim, _ = make_sim(state_file=self.state_path)
        ok(sim, "power.target.set", {"mv": 5000})
        ok(sim, "power.target.on")
        fresh, _ = make_sim(state_file=self.state_path, fresh=True)
        info = ok(fresh, "info")
        self.assertFalse(info["target"]["on"])
        self.assertEqual(info["target"]["mv"], 3300)
        again, _ = make_sim(state_file=self.state_path)
        self.assertFalse(ok(again, "info")["target"]["on"])

    def test_corrupt_or_unsupported_state_rejected(self) -> None:
        Path(self.state_path).write_text("{not json", encoding="utf-8")
        with self.assertRaises(SimulatorStateError):
            make_sim(state_file=self.state_path)
        Path(self.state_path).write_text(json.dumps({"version": 2}), encoding="utf-8")
        with self.assertRaises(SimulatorStateError):
            make_sim(state_file=self.state_path)
        Path(self.state_path).write_text(
            json.dumps(
                {
                    "version": 1,
                    "source": "int",
                    "target": {"mv": 1200, "ilim_ma": 2000, "on": False},
                }
            ),
            encoding="utf-8",
        )
        with self.assertRaises(SimulatorStateError):
            make_sim(state_file=self.state_path)

    def test_state_file_missing_is_built_from_arguments(self) -> None:
        sim, _ = make_sim(state_file=self.state_path, source="ext")
        self.assertFalse(os.path.exists(self.state_path))
        self.assertEqual(ok(sim, "info")["source"], "ext")
        self.assertTrue(os.path.exists(self.state_path))
        restored, _ = make_sim(state_file=self.state_path)
        self.assertEqual(ok(restored, "info")["source"], "ext")

    def test_load_invariants_force_outputs_off(self) -> None:
        Path(self.state_path).write_text(
            json.dumps(
                {
                    "version": 1,
                    "source": "ext",
                    "target": {"mv": 3300, "ilim_ma": 2000, "on": True, "fault": None},
                    "ext": {"on": True, "range": "low", "range_mode": "auto", "fault": None},
                }
            ),
            encoding="utf-8",
        )
        sim, _ = make_sim(state_file=self.state_path)
        info = ok(sim, "info")
        self.assertFalse(info["target"]["on"])
        self.assertTrue(info["ext"]["on"])


if __name__ == "__main__":
    unittest.main()
