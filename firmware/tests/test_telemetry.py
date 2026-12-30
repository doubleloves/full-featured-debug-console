"""telemetry.start/stop validation, event scheduling, samples, null handling."""

import unittest

from udbtest import UdbTestCase, events_named


class TelemetryValidationTests(UdbTestCase):
    def test_start_validation_and_inactive_state(self):
        cases = [
            ({}, "E_ARG"),
            ({"interval_ms": 50}, "E_ARG"),
            ({"channels": [], "interval_ms": 50}, "E_ARG"),
            ({"channels": "target", "interval_ms": 50}, "E_ARG"),
            ({"channels": [1], "interval_ms": 50}, "E_ARG"),
            ({"channels": ["bogus"], "interval_ms": 50}, "E_ARG"),
            ({"channels": ["target", "target"], "interval_ms": 50}, "E_ARG"),
            (
                {"channels": ["target", "ext", "pd", "target"], "interval_ms": 50},
                "E_ARG",
            ),
            ({"channels": ["target"]}, "E_ARG"),
            ({"channels": ["target"], "interval_ms": 49}, "E_RANGE"),
            ({"channels": ["target"], "interval_ms": 1001}, "E_RANGE"),
            ({"channels": ["target"], "interval_ms": "50"}, "E_ARG"),
            ({"channels": ["target"], "interval_ms": 50.0}, "E_ARG"),
            ({"channels": ["target"], "interval_ms": None}, "E_ARG"),
            ({"channels": ["target"], "interval_ms": True}, "E_ARG"),
        ]
        for args, code in cases:
            with self.subTest(args=args):
                reply = self.c.request("telemetry.start", args)
                self.err(reply, code)
                self.assertEqual(reply.events, [])
        info = self.info()
        self.assertEqual(
            info["telemetry"], {"active": False, "interval_ms": 0, "channels": []}
        )

    def test_invalid_restart_keeps_running_configuration(self):
        reply = self.c.request(
            "telemetry.start", {"channels": ["target"], "interval_ms": 50}
        )
        self.assertEqual(
            self.ok(reply),
            {"active": True, "channels": ["target"], "interval_ms": 50},
        )
        self.assertEqual(self.info()["telemetry"]["active"], True)

        for args in (
            {"channels": [], "interval_ms": 100},
            {"channels": ["target"], "interval_ms": 10},
            {"channels": ["nope"], "interval_ms": 100},
        ):
            with self.subTest(args=args):
                reply = self.c.request("telemetry.start", args)
                self.assertFalse(reply.ok)
                self.assertEqual(reply.events, [])

        # The original subscription and schedule are untouched.
        info = self.info()
        self.assertEqual(
            info["telemetry"],
            {"active": True, "interval_ms": 50, "channels": ["target"]},
        )
        reply = self.c.advance(50)
        events = self.telemetry_events(reply.events)
        self.assertEqual([event["ts_ms"] for event in events], [50])

    def test_interval_boundaries(self):
        reply = self.c.request(
            "telemetry.start", {"channels": ["target"], "interval_ms": 1000}
        )
        self.ok(reply)
        reply = self.c.advance(999)
        self.assertEqual(self.telemetry_events(reply.events), [])
        reply = self.c.advance(1)
        events = self.telemetry_events(reply.events)
        self.assertEqual([event["ts_ms"] for event in events], [1000])

        reply = self.c.request(
            "telemetry.start", {"channels": ["target"], "interval_ms": 50}
        )
        self.ok(reply)
        reply = self.c.advance(49)
        self.assertEqual(self.telemetry_events(reply.events), [])
        reply = self.c.advance(1)
        events = self.telemetry_events(reply.events)
        self.assertEqual([event["ts_ms"] for event in events], [1050])


class TelemetrySamplingTests(UdbTestCase):
    def test_all_channels_and_default_samples(self):
        reply = self.c.request(
            "telemetry.start",
            {"channels": ["target", "ext", "pd"], "interval_ms": 100},
        )
        self.assertEqual(
            self.ok(reply),
            {
                "active": True,
                "channels": ["target", "ext", "pd"],
                "interval_ms": 100,
            },
        )
        info = self.info()
        self.assertEqual(
            info["telemetry"],
            {"active": True, "interval_ms": 100, "channels": ["target", "ext", "pd"]},
        )

        reply = self.c.advance(250)
        events = self.telemetry_events(reply.events)
        self.assertEqual([event["ts_ms"] for event in events], [100, 200])
        self.assertEqual(events_named(reply.events, "telemetry.sample"), events)
        for event in events:
            self.assertEqual(set(event), {"event", "ts_ms", "data"})
            data = event["data"]
            self.assertEqual(set(data), {"target", "ext", "pd"})
            self.assertEqual(data["target"], {"mv": 0, "ma": 0, "mw": 0})
            self.assertEqual(
                data["ext"], {"mv": 0, "ma": 0, "mw": 0, "range": "high"}
            )
            self.assertEqual(data["pd"], {"mv": 15000, "ma": 500, "mw": 7500})

        # Next slice: only the t=300 sample is due (next_ms was 300).
        reply = self.c.advance(100)
        events = self.telemetry_events(reply.events)
        self.assertEqual([event["ts_ms"] for event in events], [300])

    def test_subset_order_and_null_channels(self):
        reply = self.c.request(
            "telemetry.start", {"channels": ["pd", "ext"], "interval_ms": 50}
        )
        self.assertEqual(
            self.ok(reply)["channels"], ["pd", "ext"]
        )
        # info reports the requested order as well.
        self.assertEqual(self.info()["telemetry"]["channels"], ["pd", "ext"])

        reply = self.c.advance(100)
        events = self.telemetry_events(reply.events)
        self.assertEqual([event["ts_ms"] for event in events], [50, 100])
        for event in events:
            data = event["data"]
            self.assertIsNone(data["target"])
            self.assertIsInstance(data["ext"], dict)
            self.assertIsInstance(data["pd"], dict)
            self.assertEqual(set(data["ext"]), {"mv", "ma", "mw", "range"})
            self.assertEqual(set(data["pd"]), {"mv", "ma", "mw"})

    def test_stop_stops_events_and_clears_config(self):
        self.ok(
            self.c.request(
                "telemetry.start", {"channels": ["target"], "interval_ms": 50}
            )
        )
        reply = self.c.advance(100)
        self.assertEqual(len(self.telemetry_events(reply.events)), 2)

        reply = self.c.request("telemetry.stop")
        self.assertEqual(self.ok(reply), {"active": False})
        self.assertEqual(reply.events, [])
        info = self.info()
        self.assertEqual(
            info["telemetry"], {"active": False, "interval_ms": 0, "channels": []}
        )

        reply = self.c.advance(200)
        self.assertEqual(self.telemetry_events(reply.events), [])
        self.assertEqual(events_named(reply.events, "power.state"), [])
        reply = self.c.request("telemetry.stop")
        self.assertTrue(reply.ok)
        self.assertEqual(reply.events, [])

    def test_restart_resets_schedule(self):
        self.ok(
            self.c.request(
                "telemetry.start", {"channels": ["target"], "interval_ms": 100}
            )
        )
        reply = self.c.advance(100)
        events = self.telemetry_events(reply.events)
        self.assertEqual([event["ts_ms"] for event in events], [100])

        # Restart at t=100 with a 200 ms interval: next sample is due at 300,
        # not at the old 200/300 cadence.
        self.ok(
            self.c.request(
                "telemetry.start", {"channels": ["target"], "interval_ms": 200}
            )
        )
        reply = self.c.advance(250)
        events = self.telemetry_events(reply.events)
        self.assertEqual([event["ts_ms"] for event in events], [300])
        reply = self.c.advance(150)
        events = self.telemetry_events(reply.events)
        self.assertEqual([event["ts_ms"] for event in events], [500])

    def test_target_samples_follow_output_state(self):
        self.ok(self.set_source("int"))
        self.ok(self.c.request("power.target.set", {"mv": 3300, "ilim_ma": 2000}))
        self.ok(self.c.request("power.target.on"))
        self.ok(self.c.control("@load target 200"))
        self.ok(
            self.c.request(
                "telemetry.start", {"channels": ["target"], "interval_ms": 50}
            )
        )
        reply = self.c.advance(100)
        events = self.telemetry_events(reply.events)
        self.assertEqual([event["ts_ms"] for event in events], [50, 100])
        for event in events:
            self.assertEqual(event["data"]["target"], {"mv": 3300, "ma": 200, "mw": 660})
            self.assertIsNone(event["data"]["ext"])
            self.assertIsNone(event["data"]["pd"])

        # Moving SOURCE away forces the target off; later telemetry shows zero.
        reply = self.set_source("off")
        power = events_named(reply.events, "power.state")
        self.assertEqual(len(power), 1, reply.events)
        self.assertIs(power[0]["data"]["target_on"], False)

        reply = self.c.advance(50)
        events = self.telemetry_events(reply.events)
        self.assertEqual([event["ts_ms"] for event in events], [150])
        self.assertEqual(events[0]["data"]["target"], {"mv": 0, "ma": 0, "mw": 0})

    def test_ext_auto_range_reported_in_telemetry_and_events(self):
        self.ok(self.set_source("ext"))
        self.ok(self.c.request("power.ext.on"))
        self.ok(self.c.control("@load ext 100"))
        self.ok(
            self.c.request(
                "telemetry.start", {"channels": ["ext"], "interval_ms": 50}
            )
        )

        # 100 mA stays on the HIGH range.
        reply = self.c.advance(50)
        events = self.telemetry_events(reply.events)
        self.assertEqual([event["ts_ms"] for event in events], [50])
        self.assertEqual(
            events[0]["data"]["ext"], {"mv": 5000, "ma": 100, "mw": 500, "range": "high"}
        )
        self.assertEqual(events_named(reply.events, "power.state"), [])

        # 10 mA at t=100: the t=50-era next sample at 100 is taken on HIGH,
        # then the range switches to LOW; the next sample is on LOW.
        reply = self.c.control("@load ext 10")
        self.assertEqual(reply.events, [])

        reply = self.c.advance(100)
        names = [event["event"] for event in reply.events]
        self.assertEqual(
            names, ["telemetry.sample", "power.state", "telemetry.sample"]
        )
        first, power, second = reply.events
        self.assertEqual(first["ts_ms"], 100)
        self.assertEqual(
            first["data"]["ext"], {"mv": 5000, "ma": 10, "mw": 50, "range": "high"}
        )
        self.assertEqual(power["ts_ms"], 100)
        self.assertEqual(power["data"]["ext_range"], "low")
        self.assertEqual(power["data"]["ext_range_mode"], "auto")
        self.assertIs(power["data"]["ext_on"], True)
        self.assertEqual(second["ts_ms"], 150)
        self.assertEqual(
            second["data"]["ext"], {"mv": 5000, "ma": 10, "mw": 50, "range": "low"}
        )

    def test_measure_failure_yields_null_channels(self):
        self.ok(self.c.control("@fail measure 1"))
        self.ok(
            self.c.request(
                "telemetry.start",
                {"channels": ["target", "ext", "pd"], "interval_ms": 50},
            )
        )
        reply = self.c.advance(50)
        events = self.telemetry_events(reply.events)
        self.assertEqual([event["ts_ms"] for event in events], [50])
        self.assertEqual(
            events[0]["data"], {"target": None, "ext": None, "pd": None}
        )

        self.ok(self.c.control("@fail measure 0"))
        reply = self.c.advance(50)
        events = self.telemetry_events(reply.events)
        self.assertEqual([event["ts_ms"] for event in events], [100])
        data = events[0]["data"]
        self.assertEqual(data["target"], {"mv": 0, "ma": 0, "mw": 0})
        self.assertEqual(
            data["ext"], {"mv": 0, "ma": 0, "mw": 0, "range": "high"}
        )
        self.assertEqual(data["pd"], {"mv": 15000, "ma": 500, "mw": 7500})

    def test_telemetry_pumped_during_blocking_measure_and_cycle(self):
        self.ok(
            self.c.request(
                "telemetry.start", {"channels": ["target"], "interval_ms": 50}
            )
        )
        reply = self.c.request(
            "measure.read", {"channel": "target", "duration_ms": 120, "interval_ms": 30}
        )
        result = self.ok(reply)
        self.assertEqual(result["samples"], 4)
        self.assertEqual(result["start_ms"], 0)
        self.assertEqual(result["end_ms"], 120)
        events = self.telemetry_events(reply.events)
        self.assertEqual([event["ts_ms"] for event in events], [50, 100])
        for event in events:
            self.assertEqual(event["data"]["target"], {"mv": 0, "ma": 0, "mw": 0})

        reply = self.c.advance(50)
        events = self.telemetry_events(reply.events)
        self.assertEqual([event["ts_ms"] for event in events], [150])

        # Blocking power cycle also pumps telemetry.
        self.ok(self.set_source("int"))
        self.ok(self.c.request("power.target.set", {"mv": 3300, "ilim_ma": 2000}))
        reply = self.c.request(
            "power.target.cycle", {"off_ms": 100, "settle_ms": 80}
        )
        self.ok(reply)
        # Cycle ran t=170..350 (off 100 + settle 80); telemetry at 200,250,300,350.
        events = self.telemetry_events(reply.events)
        self.assertEqual([event["ts_ms"] for event in events], [200, 250, 300, 350])
        self.assertEqual(events[0]["data"]["target"], {"mv": 0, "ma": 0, "mw": 0})
        self.assertEqual(
            events[-1]["data"]["target"], {"mv": 3300, "ma": 120, "mw": 396}
        )


if __name__ == "__main__":
    unittest.main()
