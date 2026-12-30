"""Tests for the UDB-CTL core simulator (state, limits, events, persistence)."""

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

from tests.helpers import call, drain, err, make_sim, ok, samples


class InfoAndDefaultsTests(unittest.TestCase):
    def test_factory_source_default_is_off(self) -> None:
        # v0.5: SOURCE is a mechanical switch and defaults to OFF. Target/ext
        # outputs are gated until the switch selects INT/EXT.
        sim = Simulator()  # factory defaults, real clock is fine for info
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

    def test_default_info(self) -> None:
        sim, _ = make_sim()  # helper selects SOURCE=INT for target tests
        info = ok(sim, "info")
        self.assertEqual(info["fw"], FW_VERSION)
        self.assertEqual(info["serial"], "UDB1-SIM-0001")
        self.assertTrue(info["simulated"])
        self.assertEqual(info["protocol"], "udbctl-jsonl/1")
        self.assertEqual(info["source"], "int")
        self.assertEqual(
            info["target"],
            {"mv": 3300, "ilim_ma": 2000, "on": False, "fault": None},
        )
        self.assertEqual(
            info["ext"],
            {"on": False, "range": "high", "range_mode": "auto", "fault": None},
        )
        self.assertEqual(
            info["input"],
            {
                "active": "data_hv",
                "mv": 15000,
                "ma": 600,
                "mw": 9000,
                "valid": ["data_hv", "pd_power", "data_5v"],
            },
        )
        self.assertEqual(info["vtref_mv"], 0)
        self.assertEqual(
            info["telemetry"], {"active": False, "channels": [], "interval_ms": None}
        )

    def test_info_capabilities_cover_core_commands(self) -> None:
        sim, _ = make_sim()
        capabilities = ok(sim, "info")["capabilities"]
        required = {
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
            "fault.clear",
            "sim.set",
        }
        self.assertTrue(required.issubset(set(capabilities)))

    def test_info_rejects_unknown_args(self) -> None:
        sim, _ = make_sim()
        self.assertEqual(err(sim, "info", {"unexpected": 1})["error"]["code"], "E_ARG")

    def test_custom_serial_and_source(self) -> None:
        sim, _ = make_sim(serial="UDB1-0042", source="ext")
        info = ok(sim, "info")
        self.assertEqual(info["serial"], "UDB1-0042")
        self.assertEqual(info["source"], "ext")

    def test_input_config_variants(self) -> None:
        cases = {
            "data_hv": (15000, 600, ["data_hv", "pd_power", "data_5v"]),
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
        # Omitting ilim_ma applies the documented default of 2000 mA.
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
        self.assertEqual(
            err(sim, "power.target.set", {"mv": 3300, "bogus": 1})["error"]["code"],
            "E_ARG",
        )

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

        # No event for an identical setpoint.
        ok(sim, "power.target.set", {"mv": 5000, "ilim_ma": 2500})
        self.assertEqual(drain(sim), [])

        ok(sim, "power.target.on")
        events = drain(sim)
        self.assertEqual(len(events), 1)
        self.assertTrue(events[0]["data"]["target_on"])
        self.assertEqual(events[0]["data"]["source"], "int")

        # Idempotent on does not emit another state change.
        ok(sim, "power.target.on")
        self.assertEqual(drain(sim), [])

        ok(sim, "power.target.off")
        events = drain(sim)
        self.assertEqual(len(events), 1)
        self.assertFalse(events[0]["data"]["target_on"])
        ok(sim, "power.target.off")
        self.assertEqual(drain(sim), [])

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

    def test_off_is_idempotent_and_allowed_in_any_source(self) -> None:
        for source in ("off", "int", "ext"):
            with self.subTest(source=source):
                sim, _ = make_sim(source="int" if source == "int" else source)
                if source == "int":
                    ok(sim, "power.target.on")
                drain(sim)
                result = ok(sim, "power.target.off")
                self.assertFalse(result["on"])
                self.assertEqual(result["mv"], 3300)

    def test_cycle_timing_events_and_result(self) -> None:
        sim, clock = make_sim()
        ok(sim, "power.target.on")
        drain(sim)
        result = ok(sim, "power.target.cycle", {"off_ms": 200, "settle_ms": 50})
        self.assertEqual(
            result,
            {
                "mv": 3300,
                "ilim_ma": 2000,
                "on": True,
                "off_ms": 200,
                "settle_ms": 50,
            },
        )
        self.assertEqual(clock.now_ms, 250)
        events = drain(sim)
        self.assertEqual(len(events), 2)
        self.assertFalse(events[0]["data"]["target_on"])
        self.assertEqual(events[0]["ts_ms"], 0)
        self.assertTrue(events[1]["data"]["target_on"])
        self.assertEqual(events[1]["ts_ms"], 200)
        self.assertTrue(ok(sim, "info")["target"]["on"])

    def test_cycle_defaults_and_from_off(self) -> None:
        sim, clock = make_sim()
        result = ok(sim, "power.target.cycle")
        self.assertEqual(result["off_ms"], 200)
        self.assertEqual(result["settle_ms"], 0)
        self.assertEqual(clock.now_ms, 200)
        events = drain(sim)
        self.assertEqual(len(events), 1)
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
        self.assertEqual(
            err(sim, "power.target.cycle", {"bogus": 1})["error"]["code"], "E_ARG"
        )
        ok(sim, "sim.set", {"source": "ext"})
        drain(sim)
        self.assertEqual(err(sim, "power.target.cycle")["error"]["code"], "E_STATE")
        self.assertEqual(clock.now_ms, 0)
        self.assertEqual(drain(sim), [])

    def test_cycle_preconditions_are_checked_before_switching(self) -> None:
        sim, clock = make_sim()
        ok(sim, "power.target.on")
        ok(sim, "sim.set", {"external_vtref_mv": 0})  # no-op
        ok(sim, "power.target.off")
        ok(sim, "sim.set", {"external_vtref_mv": 1800})
        drain(sim)
        response = err(sim, "power.target.cycle")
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

    def test_cycle_timing_and_defaults(self) -> None:
        sim, clock = make_sim()
        ok(sim, "sim.set", {"source": "ext"})
        ok(sim, "power.ext.on")
        drain(sim)
        result = ok(sim, "power.ext.cycle", {"off_ms": 120})
        self.assertEqual(
            result,
            {"on": True, "range": "high", "range_mode": "auto", "off_ms": 120},
        )
        self.assertEqual(clock.now_ms, 120)
        events = drain(sim)
        self.assertEqual(
            [e["data"]["ext_on"] for e in events], [False, True]
        )
        self.assertEqual([e["ts_ms"] for e in events], [0, 120])
        self.assertTrue(ok(sim, "info")["ext"]["on"])
        clock_before = clock.now_ms
        result = ok(sim, "power.ext.cycle")
        self.assertEqual(result["off_ms"], 200)
        self.assertEqual(clock.now_ms - clock_before, 200)

    def test_cycle_validation_and_source_gating(self) -> None:
        sim, clock = make_sim()
        self.assertEqual(
            err(sim, "power.ext.cycle", {"off_ms": 49})["error"]["code"], "E_RANGE"
        )
        self.assertEqual(
            err(sim, "power.ext.cycle", {"off_ms": 5001})["error"]["code"], "E_RANGE"
        )
        self.assertEqual(
            err(sim, "power.ext.cycle", {"settle_ms": 10})["error"]["code"], "E_ARG"
        )
        ok(sim, "sim.set", {"source": "int"})
        drain(sim)
        self.assertEqual(err(sim, "power.ext.cycle")["error"]["code"], "E_STATE")
        self.assertEqual(clock.now_ms, 0)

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
        # No event when nothing changes.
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
        self.assertEqual(
            err(sim, "power.ext.range.set", {})["error"]["code"], "E_ARG"
        )


class AutoRangeTests(unittest.TestCase):
    def _ext_sim(self, load_ma: int, *, source: str = "ext"):
        sim, clock = make_sim()
        ok(sim, "sim.set", {"source": source, "ext_load_ma": load_ma})
        ok(sim, "power.ext.on")
        drain(sim)
        return sim, clock

    def test_starts_high_and_switches_low_after_100ms_below_20ma(self) -> None:
        sim, clock = self._ext_sim(15)
        result = ok(
            sim, "measure.read", {"channel": "ext", "duration_ms": 250, "interval_ms": 50}
        )
        self.assertEqual(result["samples"], 6)
        self.assertEqual(result["range"], "low")
        self.assertTrue(result["range_switched"])
        self.assertEqual(result["avg_mv"], 12000)
        self.assertEqual(result["avg_ma"], 15)
        self.assertEqual(result["avg_mw"], 180)
        self.assertEqual(clock.now_ms, 250)
        events = drain(sim)
        state_events = [e for e in events if e["event"] == "power.state"]
        self.assertEqual(len(state_events), 1)
        self.assertEqual(state_events[0]["data"]["ext_range"], "low")
        self.assertEqual(state_events[0]["ts_ms"], 100)

    def test_load_between_20_and_30_stays_high_when_started_high(self) -> None:
        sim, _ = self._ext_sim(25)
        result = ok(
            sim, "measure.read", {"channel": "ext", "duration_ms": 300, "interval_ms": 50}
        )
        self.assertEqual(result["range"], "high")
        self.assertFalse(result["range_switched"])
        self.assertEqual(result["avg_ma"], 25)

    def test_low_range_hysteresis(self) -> None:
        sim, _ = self._ext_sim(10)
        result = ok(
            sim, "measure.read", {"channel": "ext", "duration_ms": 250, "interval_ms": 50}
        )
        self.assertEqual(result["range"], "low")
        drain(sim)
        # 25 mA is inside the 20..30 mA hysteresis band: stay low.
        ok(sim, "sim.set", {"ext_load_ma": 25})
        result = ok(
            sim, "measure.read", {"channel": "ext", "duration_ms": 120, "interval_ms": 40}
        )
        self.assertEqual(result["range"], "low")
        self.assertFalse(result["range_switched"])
        # Above 30 mA: switch low -> high immediately (before the first sample).
        ok(sim, "sim.set", {"ext_load_ma": 35})
        result = ok(
            sim, "measure.read", {"channel": "ext", "duration_ms": 20, "interval_ms": 10}
        )
        self.assertEqual(result["range"], "high")

    def test_forced_high_ignores_low_current(self) -> None:
        sim, _ = self._ext_sim(10)
        self.assertEqual(
            ok(sim, "power.ext.range.set", {"mode": "high"}),
            {"mode": "high", "range": "high"},
        )
        drain(sim)
        result = ok(
            sim, "measure.read", {"channel": "ext", "duration_ms": 300, "interval_ms": 50}
        )
        self.assertEqual(result["range"], "high")
        self.assertEqual(result["range_mode"], "high")
        self.assertFalse(result["range_switched"])
        # Back to auto: (re)starts high and can descend after the dwell.
        ok(sim, "power.ext.range.set", {"mode": "auto"})
        result = ok(
            sim, "measure.read", {"channel": "ext", "duration_ms": 300, "interval_ms": 50}
        )
        self.assertEqual(result["range"], "low")
        self.assertTrue(result["range_switched"])

    def test_auto_range_restarts_high_on_power_cycle(self) -> None:
        sim, clock = self._ext_sim(10)
        ok(
            sim, "measure.read", {"channel": "ext", "duration_ms": 250, "interval_ms": 50}
        )
        self.assertEqual(ok(sim, "info")["ext"]["range"], "low")
        drain(sim)
        ok(sim, "power.ext.cycle", {"off_ms": 50})
        self.assertEqual(ok(sim, "info")["ext"]["range"], "high")
        events = drain(sim)
        state = [e for e in events if e["event"] == "power.state"]
        self.assertEqual(state[-1]["data"]["ext_range"], "high")
        self.assertTrue(state[-1]["data"]["ext_on"])

    def test_lowering_load_starts_dwell_timer_for_telemetry(self) -> None:
        sim, clock = self._ext_sim(85)
        ok(sim, "telemetry.start", {"channels": ["ext"], "interval_ms": 100})
        drain(sim)
        clock.advance(50)
        ok(sim, "sim.set", {"ext_load_ma": 15})  # starts dwell at t=50
        clock.advance(60)  # t=110: only 110ms due; first due was handled at t?
        events = drain(sim)
        telemetry = [e for e in events if e["event"] == "telemetry.sample"]
        self.assertGreaterEqual(len(telemetry), 1)
        # At due t=100 the load has been <20 mA for 50 ms: still high.
        self.assertEqual(telemetry[0]["data"]["ext"]["range"], "high")
        clock.advance(100)  # t=210: dwell 160 ms elapsed -> low at t=200
        telemetry = [
            e for e in drain(sim) if e["event"] == "telemetry.sample"
        ]
        self.assertTrue(any(e["data"]["ext"]["range"] == "low" for e in telemetry))


class MeasureTests(unittest.TestCase):
    def test_target_measure_while_off_and_on(self) -> None:
        sim, clock = make_sim()
        result = ok(
            sim, "measure.read", {"channel": "target", "duration_ms": 100, "interval_ms": 50}
        )
        self.assertEqual(result["channel"], "target")
        self.assertEqual(result["samples"], 3)
        self.assertEqual(result["start_ts_ms"], 0)
        self.assertEqual(result["end_ts_ms"], 100)
        self.assertEqual(result["duration_ms"], 100)
        self.assertEqual(result["interval_ms"], 50)
        for prefix in ("avg", "min", "max", "last"):
            for qty in ("mv", "ma", "mw"):
                self.assertEqual(result[f"{prefix}_{qty}"], 0, f"{prefix}_{qty}")
        self.assertEqual(clock.now_ms, 100)
        self.assertNotIn("range", result)
        self.assertNotIn("active", result)

        ok(sim, "power.target.set", {"mv": 5000, "ilim_ma": 2500})
        ok(sim, "power.target.on")
        result = ok(
            sim, "measure.read", {"channel": "target", "duration_ms": 100, "interval_ms": 30}
        )
        self.assertEqual(result["samples"], 4)  # t = 0, 30, 60, 90, plus tail wait
        self.assertEqual(result["end_ts_ms"] - result["start_ts_ms"], 100)
        self.assertEqual(result["avg_mv"], 5000)
        self.assertEqual(result["min_mv"], 5000)
        self.assertEqual(result["max_mv"], 5000)
        self.assertEqual(result["last_mv"], 5000)
        self.assertEqual(result["avg_ma"], 120)
        self.assertEqual(result["avg_mw"], 600)
        self.assertEqual(result["last_mw"], 600)

    def test_default_interval_is_100ms(self) -> None:
        sim, clock = make_sim()
        result = ok(sim, "measure.read", {"channel": "target", "duration_ms": 250})
        self.assertEqual(result["interval_ms"], 100)
        self.assertEqual(result["samples"], 3)
        self.assertEqual(result["end_ts_ms"], 250)
        self.assertEqual(clock.now_ms, 250)

    def test_min_duration_and_short_measure_tail(self) -> None:
        sim, clock = make_sim()
        result = ok(
            sim, "measure.read", {"channel": "target", "duration_ms": 10, "interval_ms": 1000}
        )
        self.assertEqual(result["samples"], 1)
        self.assertEqual(result["end_ts_ms"], 10)
        self.assertEqual(clock.now_ms, 10)

    def test_ext_measure_reports_range(self) -> None:
        sim, _ = make_sim()
        ok(sim, "sim.set", {"source": "ext", "ext_load_ma": 85})
        ok(sim, "power.ext.on")
        result = ok(
            sim, "measure.read", {"channel": "ext", "duration_ms": 100, "interval_ms": 50}
        )
        self.assertEqual(result["channel"], "ext")
        self.assertEqual(result["avg_mv"], 12000)
        self.assertEqual(result["avg_ma"], 85)
        self.assertEqual(result["avg_mw"], 1020)
        self.assertEqual(result["range"], "high")
        self.assertEqual(result["range_mode"], "auto")
        self.assertFalse(result["range_switched"])

        ok(sim, "power.ext.off")
        result = ok(
            sim, "measure.read", {"channel": "ext", "duration_ms": 10, "interval_ms": 10}
        )
        self.assertEqual(result["avg_mv"], 0)
        self.assertEqual(result["avg_ma"], 0)
        self.assertIn("range", result)

    def test_input_measure_and_pd_alias(self) -> None:
        sim, _ = make_sim()
        result = ok(
            sim, "measure.read", {"channel": "input", "duration_ms": 50, "interval_ms": 10}
        )
        self.assertEqual(result["channel"], "input")
        self.assertEqual(result["avg_mv"], 15000)
        self.assertEqual(result["avg_ma"], 600)
        self.assertEqual(result["avg_mw"], 9000)
        self.assertEqual(result["active"], "data_hv")
        self.assertFalse(result["active_changed"])
        self.assertNotIn("range", result)
        alias = ok(
            sim, "measure.read", {"channel": "pd", "duration_ms": 50, "interval_ms": 10}
        )
        self.assertEqual(alias["channel"], "input")
        self.assertEqual(alias["avg_ma"], 600)

    def test_measure_validation(self) -> None:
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
        self.assertEqual(
            err(
                sim,
                "measure.read",
                {"channel": "target", "duration_ms": 100, "bogus": 1},
            )["error"]["code"],
            "E_ARG",
        )
        self.assertEqual(clock.now_ms, 0)

    def test_measure_while_telemetry_active_generates_events(self) -> None:
        sim, clock = make_sim()
        ok(sim, "telemetry.start", {"channels": ["target", "input"], "interval_ms": 50})
        drain(sim)
        ok(sim, "measure.read", {"channel": "target", "duration_ms": 100, "interval_ms": 25})
        events = drain(sim)
        telemetry = [e for e in events if e["event"] == "telemetry.sample"]
        self.assertEqual([e["ts_ms"] for e in telemetry], [50, 100])
        for event in telemetry:
            self.assertEqual(event["data"]["target"], {"mv": 0, "ma": 0, "mw": 0})
            self.assertEqual(event["data"]["input"]["mv"], 15000)
        self.assertEqual(clock.now_ms, 100)
        self.assertTrue(ok(sim, "info")["telemetry"]["active"])


class TelemetryTests(unittest.TestCase):
    def test_start_validation_and_normalization(self) -> None:
        sim, _ = make_sim()
        self.assertEqual(
            err(sim, "telemetry.start", {"interval_ms": 100})["error"]["code"], "E_ARG"
        )
        for channels in ([], "target", ["bogus"], ["target", 3], None):
            with self.subTest(channels=channels):
                self.assertEqual(
                    err(
                        sim,
                        "telemetry.start",
                        {"channels": channels, "interval_ms": 100},
                    )["error"]["code"],
                    "E_ARG",
                )
        self.assertEqual(
            err(sim, "telemetry.start", {"channels": ["target"]})["error"]["code"],
            "E_ARG",
        )
        for interval in (49, 1001):
            with self.subTest(interval=interval):
                self.assertEqual(
                    err(
                        sim,
                        "telemetry.start",
                        {"channels": ["target"], "interval_ms": interval},
                    )["error"]["code"],
                    "E_RANGE",
                )
        self.assertEqual(
            err(
                sim,
                "telemetry.start",
                {"channels": ["target"], "interval_ms": 100, "bogus": 1},
            )["error"]["code"],
            "E_ARG",
        )
        result = ok(
            sim,
            "telemetry.start",
            {"channels": ["target", "pd", "input", "ext"], "interval_ms": 50},
        )
        self.assertEqual(result["channels"], ["target", "input", "ext"])
        self.assertTrue(result["active"])
        self.assertEqual(result["interval_ms"], 50)
        self.assertEqual(
            ok(sim, "info")["telemetry"],
            {"active": True, "channels": ["target", "input", "ext"], "interval_ms": 50},
        )

    def test_periodic_samples_timestamps_and_stop(self) -> None:
        sim, clock = make_sim()
        ok(sim, "power.target.on")
        drain(sim)
        ok(sim, "telemetry.start", {"channels": ["target"], "interval_ms": 100})
        self.assertEqual(clock.now_ms, 0)
        self.assertEqual(drain(sim), [])  # nothing due before the first interval
        self.assertEqual(sim.next_deadline_ms(), 100)
        clock.advance(350)
        telemetry = samples(sim)
        self.assertEqual([e["ts_ms"] for e in telemetry], [100, 200, 300])
        for event in telemetry:
            data = event["data"]
            self.assertEqual(set(data), {"target", "ext", "input", "pd"})
            self.assertEqual(data["target"], {"mv": 3300, "ma": 120, "mw": 396})
            self.assertIsNone(data["ext"])
            self.assertIsNone(data["input"])
            self.assertIsNone(data["pd"])
        self.assertEqual(sim.next_deadline_ms(), 400)
        stop = ok(sim, "telemetry.stop")
        self.assertEqual(stop, {"active": False, "channels": [], "interval_ms": None})
        self.assertIsNone(sim.next_deadline_ms())
        clock.advance(500)
        self.assertEqual(drain(sim), [])
        self.assertEqual(
            err(sim, "telemetry.stop", {"bogus": 1})["error"]["code"], "E_ARG"
        )
        self.assertEqual(ok(sim, "telemetry.stop")["active"], False)

    def test_input_and_pd_alias_in_samples(self) -> None:
        sim, clock = make_sim()
        ok(sim, "telemetry.start", {"channels": ["input"], "interval_ms": 100})
        clock.advance(100)
        telemetry = samples(sim)
        self.assertEqual(len(telemetry), 1)
        data = telemetry[0]["data"]
        self.assertIsNone(data["target"])
        self.assertEqual(
            data["input"],
            {"mv": 15000, "ma": 600, "mw": 9000, "active": "data_hv"},
        )
        self.assertEqual(data["pd"], data["input"])
        self.assertIsNone(data["ext"])  # ext not requested

        ok(sim, "telemetry.stop")
        ok(sim, "telemetry.start", {"channels": ["pd"], "interval_ms": 100})
        clock.advance(100)
        data = samples(sim)[0]["data"]
        self.assertIsNone(data["target"])
        self.assertIsNone(data["ext"])
        self.assertEqual(data["input"]["mv"], 15000)
        self.assertEqual(data["pd"], data["input"])

    def test_restart_replaces_running_session(self) -> None:
        sim, clock = make_sim()
        ok(sim, "telemetry.start", {"channels": ["target"], "interval_ms": 100})
        clock.advance(50)
        ok(sim, "telemetry.start", {"channels": ["input"], "interval_ms": 50})
        clock.advance(50)  # t=100, new session's first due
        telemetry = samples(sim)
        self.assertEqual(len(telemetry), 1)
        self.assertEqual(telemetry[0]["ts_ms"], 100)
        self.assertIsNotNone(telemetry[0]["data"]["input"])
        self.assertIsNone(telemetry[0]["data"]["target"])
        self.assertEqual(sim.next_deadline_ms(), 150)

    def test_ext_telemetry_range_switch(self) -> None:
        sim, clock = make_sim()
        ok(sim, "sim.set", {"source": "ext", "ext_load_ma": 15})
        ok(sim, "power.ext.on")
        drain(sim)
        ok(sim, "telemetry.start", {"channels": ["ext"], "interval_ms": 100})
        clock.advance(350)
        events = drain(sim)
        telemetry = [e for e in events if e["event"] == "telemetry.sample"]
        self.assertEqual([e["ts_ms"] for e in telemetry], [100, 200, 300])
        self.assertEqual(
            [e["data"]["ext"]["range"] for e in telemetry], ["low", "low", "low"]
        )
        self.assertEqual(telemetry[0]["data"]["ext"]["mv"], 12000)
        self.assertEqual(telemetry[0]["data"]["ext"]["ma"], 15)
        self.assertIsNone(telemetry[0]["data"]["input"])
        # Drain again: nothing new, events are not duplicated.
        self.assertEqual(drain(sim), [])

    def test_measure_stop_does_not_resume(self) -> None:
        sim, clock = make_sim()
        ok(sim, "telemetry.start", {"channels": ["target"], "interval_ms": 50})
        clock.advance(50)
        self.assertEqual(len(samples(sim)), 1)
        ok(sim, "telemetry.stop")
        clock.advance(200)
        self.assertEqual(drain(sim), [])


class GpioTests(unittest.TestCase):
    def test_defaults_all_inputs_low(self) -> None:
        sim, _ = make_sim()
        self.assertEqual(
            ok(sim, "gpio.read"), {"ctrl": [0, 0, 0, 0], "exp": [0, 0, 0, 0]}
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
        # The output latch defaults to 0 and overrides the simulated input.
        self.assertEqual(
            ok(sim, "gpio.read", {"port": "exp"})["values"], [0, 1, 1, 0]
        )
        ok(sim, "gpio.write", {"port": "exp", "channel": 0, "value": 1})
        self.assertEqual(
            ok(sim, "gpio.read", {"port": "exp"})["values"], [1, 1, 1, 0]
        )
        self.assertEqual(
            ok(sim, "gpio.write", {"port": "exp", "channel": 0, "value": 0}),
            {"port": "exp", "channel": 0, "value": 0},
        )
        self.assertEqual(
            ok(sim, "gpio.read", {"port": "exp"})["values"], [0, 1, 1, 0]
        )
        # Switching the pin back to input exposes the simulated external level.
        ok(sim, "gpio.config", {"port": "exp", "channel": 0, "dir": "in"})
        self.assertEqual(
            ok(sim, "gpio.read", {"port": "exp"})["values"], [0, 1, 1, 0]
        )

    def test_ctrl_and_exp_ports_are_independent(self) -> None:
        sim, _ = make_sim()
        ok(sim, "gpio.config", {"port": "ctrl", "channel": 3, "dir": "out"})
        ok(sim, "gpio.write", {"port": "ctrl", "channel": 3, "value": 1})
        self.assertEqual(
            ok(sim, "gpio.read"),
            {"ctrl": [0, 0, 0, 1], "exp": [0, 0, 0, 0]},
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

    def test_gpio_validation(self) -> None:
        sim, _ = make_sim()
        self.assertEqual(
            err(sim, "gpio.config", {"port": "exp", "channel": 0})["error"]["code"],
            "E_ARG",
        )
        self.assertEqual(
            err(sim, "gpio.config", {"port": "exp", "channel": 0, "dir": "out", "x": 1})[
                "error"
            ]["code"],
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
        self.assertEqual(
            err(sim, "gpio.read", {"bogus": 1})["error"]["code"], "E_ARG"
        )
        ok(sim, "gpio.config", {"port": "exp", "channel": 0, "dir": "out"})
        self.assertEqual(
            err(sim, "gpio.write", {"port": "exp", "channel": 0, "value": 2})[
                "error"
            ]["code"],
            "E_RANGE",
        )
        self.assertEqual(
            err(sim, "gpio.write", {"port": "exp", "channel": 0, "value": -1})[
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
        # A latched fault blocks re-enabling, even after the load is reduced.
        self.assertEqual(err(sim, "power.target.on")["error"]["code"], "E_STATE")
        ok(sim, "sim.set", {"target_load_ma": 1000})
        self.assertEqual(err(sim, "power.target.on")["error"]["code"], "E_STATE")
        # Clearing is refused while the overcurrent condition is still present.
        ok(sim, "sim.set", {"target_load_ma": 2500})
        self.assertEqual(err(sim, "fault.clear")["error"]["code"], "E_STATE")
        self.assertEqual(
            ok(sim, "info")["target"]["fault"],
            {"code": "E_OVERCURRENT", "latched": True},
        )
        ok(sim, "sim.set", {"target_load_ma": 1000})
        result = ok(sim, "fault.clear")
        self.assertEqual(result, {"cleared": True, "faults": []})
        self.assertIsNone(ok(sim, "info")["target"]["fault"])
        self.assertTrue(ok(sim, "power.target.on")["on"])
        # Clearing with no latched fault reports cleared=false.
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
        # The literal ilim boundary is allowed.
        ok(sim, "sim.set", {"target_load_ma": 1500})
        ok(sim, "fault.clear")
        ok(sim, "power.target.set", {"mv": 3300, "ilim_ma": 1500})
        self.assertTrue(ok(sim, "power.target.on")["on"])
        self.assertTrue(ok(sim, "info")["target"]["on"])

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
        self.assertEqual(
            ok(sim, "fault.clear"), {"cleared": True, "faults": []}
        )
        self.assertTrue(ok(sim, "power.ext.on")["on"])
        result = ok(
            sim, "measure.read", {"channel": "ext", "duration_ms": 20, "interval_ms": 10}
        )
        self.assertEqual(result["avg_ma"], 4000)
        self.assertEqual(result["range"], "high")

    def test_ext_at_full_scale_is_allowed(self) -> None:
        sim, _ = make_sim()
        ok(sim, "sim.set", {"source": "ext", "ext_load_ma": EXT_CURRENT_MAX_MA})
        self.assertTrue(ok(sim, "power.ext.on")["on"])
        result = ok(
            sim, "measure.read", {"channel": "ext", "duration_ms": 10, "interval_ms": 10}
        )
        self.assertEqual(result["avg_ma"], EXT_CURRENT_MAX_MA)
        self.assertIsNone(ok(sim, "info")["ext"]["fault"])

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
        self.assertIsNone(info["target"]["fault"])  # no fault latch for VTREF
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
        # Select ext and enable it; switching back to int forces ext off.
        ok(sim, "power.ext.on")
        drain(sim)
        ok(sim, "sim.set", {"source": "int"})
        info = ok(sim, "info")
        self.assertFalse(info["ext"]["on"])
        events = drain(sim)
        self.assertEqual(len(events), 1)
        self.assertFalse(events[0]["data"]["ext_on"])
        self.assertEqual(events[0]["data"]["source"], "int")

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

    def test_sim_set_validation(self) -> None:
        sim, _ = make_sim()
        self.assertEqual(
            err(sim, "sim.set", {"source": "bogus"})["error"]["code"], "E_ARG"
        )
        self.assertEqual(
            err(sim, "sim.set", {"target_load_ma": -1})["error"]["code"], "E_RANGE"
        )
        self.assertEqual(
            err(sim, "sim.set", {"target_load_ma": 5001})["error"]["code"], "E_RANGE"
        )
        self.assertEqual(
            err(sim, "sim.set", {"ext_load_ma": 8001})["error"]["code"], "E_RANGE"
        )
        self.assertEqual(
            err(sim, "sim.set", {"ext_supply_mv": 30001})["error"]["code"], "E_RANGE"
        )
        self.assertEqual(
            err(sim, "sim.set", {"external_vtref_mv": 5501})["error"]["code"],
            "E_RANGE",
        )
        self.assertEqual(
            err(sim, "sim.set", {"unknown": 1})["error"]["code"], "E_ARG"
        )
        self.assertEqual(
            err(sim, "sim.set", {"input": "data_5v"})["error"]["code"], "E_ARG"
        )
        self.assertEqual(
            err(sim, "sim.set", {"input": {"bogus": 1}})["error"]["code"], "E_ARG"
        )
        self.assertEqual(
            err(sim, "sim.set", {"input": {"active": "bogus"}})["error"]["code"],
            "E_ARG",
        )
        self.assertEqual(
            err(sim, "sim.set", {"input": {"active": "none", "mv": 5000}})["error"][
                "code"
            ],
            "E_ARG",
        )
        self.assertEqual(
            err(sim, "sim.set", {"gpio_input": {"bad": [0, 0, 0, 0]}})["error"]["code"],
            "E_ARG",
        )
        self.assertEqual(
            err(sim, "sim.set", {"gpio_input": {"exp": [0, 0, 0]}})["error"]["code"],
            "E_ARG",
        )
        self.assertEqual(
            err(sim, "sim.set", {"gpio_input": {"exp": [0, 0, 2, 0]}})["error"]["code"],
            "E_ARG",
        )
        self.assertEqual(
            err(sim, "sim.set", {"gpio_input": {"exp": [0, 0, True, 0]}})["error"][
                "code"
            ],
            "E_ARG",
        )
        # Validation is atomic: nothing changed.
        info = ok(sim, "info")
        self.assertEqual(info["source"], "int")
        self.assertEqual(
            ok(sim, "sim.set", {}),
            {
                "source": "int",
                "target_load_ma": 120,
                "ext_load_ma": 85,
                "ext_supply_mv": 12000,
                "external_vtref_mv": 0,
                "input": {"active": "data_hv", "mv": 15000, "ma": 600},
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

        # Change only the level: keeps active/ma, no input.state event.
        ok(sim, "sim.set", {"input": {"mv": 4800}})
        self.assertEqual(drain(sim), [])
        input_data = ok(sim, "info")["input"]
        self.assertEqual((input_data["active"], input_data["mv"], input_data["ma"]), ("data_5v", 4800, 900))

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
        self.assertEqual((input_data["mv"], input_data["ma"]), (15000, 600))

    def test_gpio_input_is_read_only_for_input_pins(self) -> None:
        sim, _ = make_sim()
        result = ok(sim, "sim.set", {"gpio_input": {"ctrl": [1, 0, 1, 0]}})
        self.assertEqual(result["gpio_input"], {"ctrl": [1, 0, 1, 0], "exp": [0, 0, 0, 0]})
        self.assertEqual(ok(sim, "gpio.read", {"port": "ctrl"})["values"], [1, 0, 1, 0])

    def test_load_boundaries_accepted_while_off(self) -> None:
        sim, _ = make_sim()
        result = ok(sim, "sim.set", {"target_load_ma": 5000, "ext_load_ma": 8000})
        self.assertEqual(result["target_load_ma"], 5000)
        self.assertEqual(result["ext_load_ma"], 8000)
        self.assertIsNone(ok(sim, "info")["target"]["fault"])
        self.assertIsNone(ok(sim, "info")["ext"]["fault"])


class RequestEnvelopeTests(unittest.TestCase):
    def test_unknown_command(self) -> None:
        sim, _ = make_sim()
        response = call(sim, "nope")
        self.assertEqual(response["id"], 1)
        self.assertFalse(response["ok"])
        self.assertEqual(response["error"]["code"], "E_UNKNOWN")
        self.assertNotIn("result", response)

    def test_invalid_envelopes_get_null_id(self) -> None:
        sim, _ = make_sim()
        cases = [
            {"cmd": "info"},
            {"id": 0, "cmd": "info"},
            {"id": True, "cmd": "info"},
            {"id": "1", "cmd": "info"},
        ]
        for payload in cases:
            with self.subTest(payload=payload):
                response = sim.handle_request(payload)
                self.assertIsNone(response["id"])
                self.assertFalse(response["ok"])
                self.assertEqual(response["error"]["code"], "E_ARG")

    def test_command_error_echoes_request_id(self) -> None:
        sim, _ = make_sim()
        response = call(sim, "power.target.set", {}, rid=77)
        self.assertEqual(response["id"], 77)
        self.assertFalse(response["ok"])
        self.assertNotIn("result", response)
        # Bad args still echo the id when present.
        response = sim.handle_request({"id": 78, "cmd": "measure.read", "args": []})
        self.assertEqual(response["id"], 78)
        self.assertEqual(response["error"]["code"], "E_ARG")

    def test_errors_do_not_change_state(self) -> None:
        sim, _ = make_sim()
        err(sim, "power.target.on", {"bogus": 1})
        err(sim, "power.target.set", {"mv": 9999})
        err(sim, "power.ext.on")
        self.assertEqual(
            ok(sim, "info")["target"],
            {"mv": 3300, "ilim_ma": 2000, "on": False, "fault": None},
        )
        self.assertFalse(ok(sim, "info")["ext"]["on"])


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
        self.assertFalse(info["telemetry"]["active"])  # not persisted
        self.assertEqual(info["telemetry"]["channels"], [])
        self.assertEqual(
            ok(restored, "gpio.read", {"port": "exp"})["values"], [1, 0, 1, 0]
        )
        self.assertEqual(ok(restored, "sim.set", {})["target_load_ma"], 220)
        # ext load 15 with auto range would switch low after 100 ms; mode is high here.
        result = ok(
            restored,
            "measure.read",
            {"channel": "ext", "duration_ms": 200, "interval_ms": 50},
        )
        self.assertEqual(result["avg_ma"], 15)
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
            {"channel": "ext", "duration_ms": 150, "interval_ms": 50},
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
        # The fresh state is written back on the first request.
        again, _ = make_sim(state_file=self.state_path)
        self.assertFalse(ok(again, "info")["target"]["on"])

    def test_corrupt_or_unsupported_state_rejected(self) -> None:
        Path(self.state_path).write_text("{not json", encoding="utf-8")
        with self.assertRaises(SimulatorStateError):
            make_sim(state_file=self.state_path)
        Path(self.state_path).write_text(
            json.dumps({"version": 2}), encoding="utf-8"
        )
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
        # Nothing has been requested yet, so no file exists until the first request.
        self.assertFalse(os.path.exists(self.state_path))
        self.assertEqual(ok(sim, "info")["source"], "ext")
        # The info request saved the state; reload it.
        self.assertTrue(os.path.exists(self.state_path))
        restored, _ = make_sim(state_file=self.state_path)
        self.assertEqual(ok(restored, "info")["source"], "ext")

    def test_load_invariants_force_outputs_off(self) -> None:
        Path(self.state_path).write_text(
            json.dumps(
                {
                    "version": 1,
                    "source": "ext",
                    "target": {
                        "mv": 3300,
                        "ilim_ma": 2000,
                        "on": True,
                        "fault": None,
                    },
                    "ext": {
                        "on": True,
                        "range": "low",
                        "range_mode": "auto",
                        "fault": None,
                    },
                }
            ),
            encoding="utf-8",
        )
        sim, _ = make_sim(state_file=self.state_path)
        info = ok(sim, "info")
        self.assertFalse(info["target"]["on"])  # SOURCE=EXT cannot power target
        self.assertTrue(info["ext"]["on"])


if __name__ == "__main__":
    unittest.main()
