"""measure.read sampling/aggregation/auto-range and GPIO commands."""

import unittest

from udbtest import UdbTestCase


class MeasureTargetPdTests(UdbTestCase):
    def test_target_off_returns_zeros(self):
        reply = self.c.request(
            "measure.read", {"channel": "target", "duration_ms": 40, "interval_ms": 10}
        )
        result = self.ok(reply)
        self.assertEqual(result["channel"], "target")
        self.assertEqual(result["samples"], 4)
        self.assertEqual(result["start_ms"], 0)
        self.assertEqual(result["end_ms"], 40)
        self.assertEqual(result["duration_ms"], 40)
        self.assertEqual(result["interval_ms"], 10)
        zeros = {"mv": 0, "ma": 0, "mw": 0}
        for key in ("avg", "min", "max", "last"):
            self.assertEqual(result[key], zeros, key)
        self.assertEqual(reply.events, [])
        # Only ext results carry range metadata.
        for key in ("range", "range_mode", "range_switches"):
            self.assertNotIn(key, result)

    def test_target_on_samples(self):
        self.ok(self.set_source("int"))
        self.ok(self.c.request("power.target.set", {"mv": 3300, "ilim_ma": 2000}))
        self.ok(self.c.request("power.target.on"))

        reply = self.c.request(
            "measure.read", {"channel": "target", "duration_ms": 40, "interval_ms": 10}
        )
        result = self.ok(reply)
        expected = {"mv": 3300, "ma": 120, "mw": 396}
        self.assertEqual(result["samples"], 4)
        self.assertEqual(result["start_ms"], 0)
        self.assertEqual(result["end_ms"], 40)
        for key in ("avg", "min", "max", "last"):
            self.assertEqual(result[key], expected, key)
        self.assertEqual(reply.events, [])

    def test_default_interval_and_partial_last_interval(self):
        reply = self.c.request("measure.read", {"channel": "target", "duration_ms": 10})
        result = self.ok(reply)
        self.assertEqual(result["interval_ms"], 100)
        self.assertEqual(result["samples"], 1)
        self.assertEqual(result["start_ms"], 0)
        self.assertEqual(result["end_ms"], 10)

        reply = self.c.request(
            "measure.read", {"channel": "target", "duration_ms": 25, "interval_ms": 10}
        )
        result = self.ok(reply)
        # Samples at t=10, 20, 30 (start after previous measure); the final
        # 5 ms slice is waited out so end_ms - start_ms == duration_ms.
        self.assertEqual(result["samples"], 3)
        self.assertEqual(result["start_ms"], 10)
        self.assertEqual(result["end_ms"], 35)
        self.assertEqual(result["duration_ms"], 25)

    def test_pd_channel_uses_pd_load(self):
        reply = self.c.request(
            "measure.read", {"channel": "pd", "duration_ms": 10, "interval_ms": 10}
        )
        self.assertEqual(
            self.ok(reply)["avg"], {"mv": 15000, "ma": 500, "mw": 7500}
        )

        self.ok(self.c.control("@pdmv 20000"))
        self.ok(self.c.control("@load pd 1000"))
        reply = self.c.request(
            "measure.read", {"channel": "pd", "duration_ms": 30, "interval_ms": 10}
        )
        result = self.ok(reply)
        expected = {"mv": 20000, "ma": 1000, "mw": 20000}
        for key in ("avg", "min", "max", "last"):
            self.assertEqual(result[key], expected, key)
        self.assertEqual(result["samples"], 3)
        self.assertEqual(result["start_ms"], 10)
        self.assertEqual(result["end_ms"], 40)


class MeasureExtAutoRangeTests(UdbTestCase):
    def enable_ext(self):
        self.ok(self.set_source("ext"))
        self.ok(self.c.request("power.ext.on"))

    def test_ext_high_range_and_aggregation(self):
        self.enable_ext()
        self.ok(self.c.control("@load ext 100"))
        reply = self.c.request(
            "measure.read", {"channel": "ext", "duration_ms": 40, "interval_ms": 10}
        )
        result = self.ok(reply)
        expected = {"mv": 5000, "ma": 100, "mw": 500}
        for key in ("avg", "min", "max", "last"):
            self.assertEqual(result[key], expected, key)
        self.assertEqual(result["samples"], 4)
        self.assertEqual(result["range"], "high")
        self.assertEqual(result["range_mode"], "auto")
        self.assertEqual(result["range_switches"], 0)
        self.assertEqual(reply.events, [])

    def test_auto_range_thresholds_and_hysteresis(self):
        self.enable_ext()

        # Exactly 20 mA on HIGH does not switch (switch only below 20).
        self.ok(self.c.control("@load ext 20"))
        reply = self.c.request(
            "measure.read", {"channel": "ext", "duration_ms": 30, "interval_ms": 10}
        )
        result = self.ok(reply)
        self.assertEqual(result["range"], "high")
        self.assertEqual(result["range_switches"], 0)
        self.assertEqual(result["avg"], {"mv": 5000, "ma": 20, "mw": 100})

        # 19 mA: first sample on HIGH (reported), then LOW. One switch, honest
        # first sample on the old range; event power.state reports the new one.
        self.ok(self.c.control("@load ext 19"))
        reply = self.c.request(
            "measure.read", {"channel": "ext", "duration_ms": 40, "interval_ms": 10}
        )
        result = self.ok(reply)
        self.assertEqual(result["samples"], 4)
        self.assertEqual(result["range"], "low")
        self.assertEqual(result["range_switches"], 1)
        self.assertEqual(result["avg"], {"mv": 5000, "ma": 19, "mw": 95})
        events = self.power_events(reply.events)
        self.assertEqual(len(events), 1, reply.events)
        self.assertEqual(events[0]["data"]["ext_range"], "low")
        self.assertEqual(events[0]["data"]["ext_range_mode"], "auto")
        self.assertIs(events[0]["data"]["ext_on"], True)

        # 30 mA in LOW stays LOW (switch to HIGH only above 30).
        self.ok(self.c.control("@load ext 30"))
        reply = self.c.request(
            "measure.read", {"channel": "ext", "duration_ms": 30, "interval_ms": 10}
        )
        result = self.ok(reply)
        self.assertEqual(result["range"], "low")
        self.assertEqual(result["range_switches"], 0)
        self.assertEqual(result["avg"], {"mv": 5000, "ma": 30, "mw": 150})
        self.assertEqual(reply.events, [])

        # 31 mA in LOW: first sample on LOW, then HIGH for the rest.
        self.ok(self.c.control("@load ext 31"))
        reply = self.c.request(
            "measure.read", {"channel": "ext", "duration_ms": 40, "interval_ms": 10}
        )
        result = self.ok(reply)
        self.assertEqual(result["samples"], 4)
        self.assertEqual(result["range"], "high")
        self.assertEqual(result["range_switches"], 1)
        self.assertEqual(result["avg"], {"mv": 5000, "ma": 31, "mw": 155})
        self.assertEqual(result["last"], {"mv": 5000, "ma": 31, "mw": 155})
        events = self.power_events(reply.events)
        self.assertEqual(len(events), 1, reply.events)
        self.assertEqual(events[0]["data"]["ext_range"], "high")

    def test_unpowered_ext_does_not_auto_range_and_on_starts_high(self):
        self.ok(self.set_source("ext"))
        self.ok(self.c.control("@load ext 10"))
        reply = self.c.request(
            "measure.read", {"channel": "ext", "duration_ms": 20, "interval_ms": 10}
        )
        result = self.ok(reply)
        self.assertEqual(result["samples"], 2)
        self.assertEqual(result["avg"], {"mv": 0, "ma": 0, "mw": 0})
        self.assertEqual(result["range"], "high")
        self.assertEqual(result["range_switches"], 0)
        self.assertEqual(reply.events, [])

        self.ok(self.c.request("power.ext.on"))
        reply = self.c.request(
            "measure.read", {"channel": "ext", "duration_ms": 40, "interval_ms": 10}
        )
        result = self.ok(reply)
        # ext.on resets auto mode to HIGH, so the first sample is on HIGH and
        # then the 10 mA load triggers the LOW range.
        self.assertEqual(result["range"], "low")
        self.assertEqual(result["range_mode"], "auto")
        self.assertEqual(result["range_switches"], 1)
        self.assertEqual(result["avg"], {"mv": 5000, "ma": 10, "mw": 50})

    def test_force_high_and_back_to_auto(self):
        self.enable_ext()
        self.ok(self.c.control("@load ext 10"))
        reply = self.c.request(
            "measure.read", {"channel": "ext", "duration_ms": 40, "interval_ms": 10}
        )
        self.assertEqual(self.ok(reply)["range"], "low")

        reply = self.c.request("power.ext.range.set", {"mode": "high"})
        self.assertEqual(self.ok(reply), {"mode": "high", "range": "high"})
        events = self.power_events(reply.events)
        self.assertEqual(len(events), 1, reply.events)
        self.assertEqual(events[0]["data"]["ext_range_mode"], "high")
        self.assertEqual(events[0]["data"]["ext_range"], "high")

        # Forced HIGH: a 10 mA load must NOT switch to LOW.
        reply = self.c.request(
            "measure.read", {"channel": "ext", "duration_ms": 40, "interval_ms": 10}
        )
        result = self.ok(reply)
        self.assertEqual(result["range"], "high")
        self.assertEqual(result["range_mode"], "high")
        self.assertEqual(result["range_switches"], 0)
        self.assertEqual(result["avg"], {"mv": 5000, "ma": 10, "mw": 50})
        self.assertEqual(reply.events, [])

        # Back to auto resets to HIGH; the low load switches again.
        reply = self.c.request("power.ext.range.set", {"mode": "auto"})
        self.assertEqual(self.ok(reply), {"mode": "auto", "range": "high"})
        events = self.power_events(reply.events)
        self.assertEqual(len(events), 1, reply.events)
        self.assertEqual(events[0]["data"]["ext_range_mode"], "auto")
        self.assertEqual(events[0]["data"]["ext_range"], "high")

        reply = self.c.request(
            "measure.read", {"channel": "ext", "duration_ms": 40, "interval_ms": 10}
        )
        result = self.ok(reply)
        self.assertEqual(result["range"], "low")
        self.assertEqual(result["range_mode"], "auto")
        self.assertEqual(result["range_switches"], 1)


class MeasureValidationTests(UdbTestCase):
    def test_invalid_arguments_do_not_advance_time(self):
        cases = [
            ({}, "E_ARG"),
            ({"duration_ms": 10}, "E_ARG"),
            ({"channel": 2, "duration_ms": 10}, "E_ARG"),
            ({"channel": "input", "duration_ms": 10}, "E_ARG"),
            ({"channel": "target"}, "E_ARG"),
            ({"channel": "target", "duration_ms": 9}, "E_RANGE"),
            ({"channel": "target", "duration_ms": 60001}, "E_RANGE"),
            ({"channel": "target", "duration_ms": "100"}, "E_ARG"),
            ({"channel": "target", "duration_ms": 100.0}, "E_ARG"),
            ({"channel": "target", "duration_ms": True}, "E_ARG"),
            ({"channel": "target", "duration_ms": None}, "E_ARG"),
            ({"channel": "target", "duration_ms": 10, "interval_ms": 9}, "E_RANGE"),
            ({"channel": "target", "duration_ms": 10, "interval_ms": 1001}, "E_RANGE"),
            ({"channel": "target", "duration_ms": 10, "interval_ms": "10"}, "E_ARG"),
            ({"channel": "target", "duration_ms": 10, "interval_ms": 10.0}, "E_ARG"),
            ({"channel": "target", "duration_ms": 10, "interval_ms": None}, "E_ARG"),
        ]
        for args, code in cases:
            with self.subTest(args=args):
                reply = self.c.request("measure.read", args)
                self.err(reply, code)
                self.assertEqual(reply.events, [])
        # None of the failed requests sampled or waited.
        result = self.ok(
            self.c.request("measure.read", {"channel": "target", "duration_ms": 10})
        )
        self.assertEqual(result["start_ms"], 0)
        self.assertEqual(result["end_ms"], 10)

    def test_duration_and_interval_boundaries(self):
        reply = self.c.request(
            "measure.read", {"channel": "target", "duration_ms": 10, "interval_ms": 1000}
        )
        result = self.ok(reply)
        self.assertEqual(result["samples"], 1)
        self.assertEqual(result["end_ms"] - result["start_ms"], 10)

        reply = self.c.request(
            "measure.read",
            {"channel": "target", "duration_ms": 60000, "interval_ms": 1000},
        )
        result = self.ok(reply)
        self.assertEqual(result["samples"], 60)
        self.assertEqual(result["end_ms"] - result["start_ms"], 60000)
        self.assertEqual(result["start_ms"], 10)
        self.assertEqual(result["end_ms"], 60010)

    def test_measure_hal_failure(self):
        self.ok(self.c.control("@fail measure 1"))
        reply = self.c.request(
            "measure.read", {"channel": "target", "duration_ms": 20, "interval_ms": 10}
        )
        self.err(reply, "E_HW")
        self.assertEqual(reply.events, [])
        self.ok(self.c.control("@fail measure 0"))
        result = self.ok(
            self.c.request("measure.read", {"channel": "target", "duration_ms": 10})
        )
        self.assertEqual(result["start_ms"], 0)

    def test_range_switch_hal_failure_mid_measure(self):
        self.ok(self.set_source("ext"))
        self.ok(self.c.request("power.ext.on"))
        self.ok(self.c.control("@load ext 10"))
        self.ok(self.c.control("@fail ext_range_set 1"))
        reply = self.c.request(
            "measure.read", {"channel": "ext", "duration_ms": 40, "interval_ms": 10}
        )
        self.err(reply, "E_HW")
        info = self.info()
        self.assertEqual(info["ext"]["range"], "high")
        self.ok(self.c.control("@fail ext_range_set 0"))
        result = self.ok(
            self.c.request(
                "measure.read", {"channel": "ext", "duration_ms": 40, "interval_ms": 10}
            )
        )
        self.assertEqual(result["range"], "low")
        self.assertEqual(result["range_switches"], 1)


class GpioTests(UdbTestCase):
    def test_defaults_and_read_shapes(self):
        reply = self.c.request("gpio.read")
        self.assertEqual(
            self.ok(reply),
            {"ports": {"ctrl": [0, 0, 0, 0], "exp": [0, 0, 0, 0]}},
        )
        for port in ("ctrl", "exp"):
            with self.subTest(port=port):
                reply = self.c.request("gpio.read", {"port": port})
                self.assertEqual(self.ok(reply), {"port": port, "values": [0, 0, 0, 0]})

    def test_config_write_read_both_ports(self):
        reply = self.c.request(
            "gpio.config", {"port": "exp", "channel": 0, "dir": "out"}
        )
        self.assertEqual(
            self.ok(reply), {"port": "exp", "channel": 0, "dir": "out"}
        )
        # New outputs start low.
        self.assertEqual(
            self.ok(self.c.request("gpio.read", {"port": "exp"}))["values"],
            [0, 0, 0, 0],
        )

        reply = self.c.request(
            "gpio.write", {"port": "exp", "channel": 0, "value": 1}
        )
        self.assertEqual(
            self.ok(reply), {"port": "exp", "channel": 0, "value": 1}
        )
        self.assertEqual(
            self.ok(self.c.request("gpio.read", {"port": "exp"}))["values"],
            [1, 0, 0, 0],
        )
        self.assertEqual(
            self.ok(self.c.request("gpio.read", {"port": "ctrl"}))["values"],
            [0, 0, 0, 0],
        )

        self.ok(
            self.c.request("gpio.config", {"port": "ctrl", "channel": 2, "dir": "out"})
        )
        self.ok(self.c.request("gpio.write", {"port": "ctrl", "channel": 2, "value": 1}))
        self.assertEqual(
            self.ok(self.c.request("gpio.read", {"port": "ctrl"}))["values"],
            [0, 0, 1, 0],
        )
        self.assertEqual(
            self.ok(self.c.request("gpio.read")),
            {"ports": {"ctrl": [0, 0, 1, 0], "exp": [1, 0, 0, 0]}},
        )

        # Re-configuring an output as output must not disturb its latch.
        self.ok(
            self.c.request("gpio.config", {"port": "exp", "channel": 0, "dir": "out"})
        )
        self.assertEqual(
            self.ok(self.c.request("gpio.read", {"port": "exp"}))["values"],
            [1, 0, 0, 0],
        )

        reply = self.c.request(
            "gpio.write", {"port": "exp", "channel": 0, "value": 0}
        )
        self.assertEqual(
            self.ok(reply), {"port": "exp", "channel": 0, "value": 0}
        )
        self.assertEqual(
            self.ok(self.c.request("gpio.read", {"port": "exp"}))["values"],
            [0, 0, 0, 0],
        )

    def test_inputs_and_direction_changes(self):
        self.ok(self.c.control("@pin exp 2 1"))
        self.ok(self.c.control("@pin ctrl 1 1"))
        self.assertEqual(
            self.ok(self.c.request("gpio.read", {"port": "exp"}))["values"],
            [0, 0, 1, 0],
        )
        self.assertEqual(
            self.ok(self.c.request("gpio.read", {"port": "ctrl"}))["values"],
            [0, 1, 0, 0],
        )

        # Input -> output drives the latch low before enabling the driver, so
        # the high input level is no longer read back.
        self.ok(
            self.c.request("gpio.config", {"port": "exp", "channel": 2, "dir": "out"})
        )
        self.assertEqual(
            self.ok(self.c.request("gpio.read", {"port": "exp"}))["values"],
            [0, 0, 0, 0],
        )
        self.ok(self.c.request("gpio.write", {"port": "exp", "channel": 2, "value": 1}))
        self.assertEqual(
            self.ok(self.c.request("gpio.read", {"port": "exp"}))["values"],
            [0, 0, 1, 0],
        )

        # Output -> input returns to high-Z input; the externally applied pin
        # level is visible again and writes are refused.
        self.ok(
            self.c.request("gpio.config", {"port": "exp", "channel": 2, "dir": "in"})
        )
        self.assertEqual(
            self.ok(self.c.request("gpio.read", {"port": "exp"}))["values"],
            [0, 0, 1, 0],
        )
        self.err(
            self.c.request("gpio.write", {"port": "exp", "channel": 2, "value": 1}),
            "E_STATE",
        )
        self.err(
            self.c.request("gpio.write", {"port": "exp", "channel": 0, "value": 1}),
            "E_STATE",
        )

        self.ok(self.c.control("@pin exp 2 0"))
        self.assertEqual(
            self.ok(self.c.request("gpio.read", {"port": "exp"}))["values"],
            [0, 0, 0, 0],
        )

    def test_validation(self):
        config_cases = [
            ({}, "E_ARG"),
            ({"port": "exp", "channel": 0}, "E_ARG"),
            ({"channel": 0, "dir": "out"}, "E_ARG"),
            ({"port": "j12", "channel": 0, "dir": "out"}, "E_ARG"),
            ({"port": "exp", "channel": 4, "dir": "out"}, "E_RANGE"),
            ({"port": "exp", "channel": -1, "dir": "out"}, "E_RANGE"),
            ({"port": "exp", "channel": "0", "dir": "out"}, "E_ARG"),
            ({"port": "exp", "channel": 0.0, "dir": "out"}, "E_ARG"),
            ({"port": "exp", "channel": 0, "dir": "toggle"}, "E_ARG"),
            ({"port": "exp", "channel": 0, "dir": 1}, "E_ARG"),
            ({"port": "exp", "channel": 0, "dir": None}, "E_ARG"),
        ]
        for args, code in config_cases:
            with self.subTest(args=args):
                self.err(self.c.request("gpio.config", args), code)

        write_cases = [
            ({}, "E_ARG"),
            ({"port": "exp", "channel": 0}, "E_ARG"),
            ({"channel": 0, "value": 1}, "E_ARG"),
            ({"port": "bad", "channel": 0, "value": 1}, "E_ARG"),
            ({"port": "exp", "channel": 4, "value": 1}, "E_RANGE"),
            ({"port": "exp", "channel": -1, "value": 1}, "E_RANGE"),
            ({"port": "exp", "channel": "0", "value": 1}, "E_ARG"),
            ({"port": "exp", "channel": 0, "value": 2}, "E_RANGE"),
            ({"port": "exp", "channel": 0, "value": -1}, "E_RANGE"),
            ({"port": "exp", "channel": 0, "value": "1"}, "E_ARG"),
            ({"port": "exp", "channel": 0, "value": True}, "E_ARG"),
            ({"port": "exp", "channel": 0, "value": 1.0}, "E_ARG"),
            # Valid arguments, but the pin is still an input.
            ({"port": "exp", "channel": 0, "value": 1}, "E_STATE"),
        ]
        for args, code in write_cases:
            with self.subTest(args=args):
                self.err(self.c.request("gpio.write", args), code)

        read_cases = [
            ({"port": "bad"}, "E_ARG"),
            ({"port": 1}, "E_ARG"),
            ({"port": None}, "E_ARG"),
        ]
        for args, code in read_cases:
            with self.subTest(args=args):
                self.err(self.c.request("gpio.read", args), code)

        # Unknown args are ignored, and failed writes never toggled anything.
        reply = self.c.request("gpio.read", {"port": "exp", "future": 1})
        self.assertEqual(self.ok(reply), {"port": "exp", "values": [0, 0, 0, 0]})

    def test_hal_failures_do_not_commit_state(self):
        self.ok(self.c.control("@fail gpio 1"))
        self.err(self.c.request("gpio.read"), "E_HW")
        self.err(
            self.c.request("gpio.config", {"port": "exp", "channel": 0, "dir": "out"}),
            "E_HW",
        )
        self.ok(self.c.control("@fail gpio 0"))
        # Configuration failed, so the pin is still an input.
        self.err(
            self.c.request("gpio.write", {"port": "exp", "channel": 0, "value": 1}),
            "E_STATE",
        )
        self.ok(
            self.c.request("gpio.config", {"port": "exp", "channel": 0, "dir": "out"})
        )
        self.ok(self.c.request("gpio.write", {"port": "exp", "channel": 0, "value": 1}))

        self.ok(self.c.control("@fail gpio 1"))
        reply = self.c.request("gpio.write", {"port": "exp", "channel": 0, "value": 0})
        self.err(reply, "E_HW")
        self.ok(self.c.control("@fail gpio 0"))
        # Failed write did not change the pin.
        self.assertEqual(
            self.ok(self.c.request("gpio.read", {"port": "exp"}))["values"],
            [1, 0, 0, 0],
        )
        self.ok(self.c.request("gpio.write", {"port": "exp", "channel": 0, "value": 0}))
        self.assertEqual(
            self.ok(self.c.request("gpio.read", {"port": "exp"}))["values"],
            [0, 0, 0, 0],
        )


if __name__ == "__main__":
    unittest.main()
