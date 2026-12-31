"""Software overcurrent faults: periodic/measure trip, latch and fault.clear."""

import unittest

from udbtest import UdbTestCase, events_named


class FaultTests(UdbTestCase):
    def test_defaults_and_clear_without_fault(self):
        info = self.info()
        self.assertIn("fault.clear", info["capabilities"])
        self.assertNotIn("fault", info["target"])
        self.assertNotIn("fault", info["ext"])
        self.assertEqual(
            self.ok(self.c.request("fault.clear")), {"cleared": False, "faults": []}
        )
        self.assertEqual(self.c.request("info").raw["result"]["target"]["on"], False)

    def test_target_periodic_trip_latch_and_clear(self):
        self.ok(self.set_source("int"))
        self.ok(self.c.request("power.target.set", {"mv": 3300, "ilim_ma": 1000}))
        self.ok(self.c.control("@load target 1500"))
        self.ok(self.c.request("power.target.on"))

        reply = self.c.control("@advance 100")
        faults = events_named(reply.events, "fault")
        self.assertEqual(len(faults), 1, reply.events)
        self.assertEqual(faults[0]["ts_ms"], 1)
        self.assertEqual(
            faults[0]["data"],
            {"code": "E_OVERCURRENT", "channel": "target", "latched": True},
        )
        power = self.power_events(reply.events)
        self.assertEqual(len(power), 1)
        self.assertIs(power[0]["data"]["target_on"], False)

        info = self.info()
        self.assertEqual(
            info["target"],
            {
                "mv": 3300,
                "ilim_ma": 1000,
                "on": False,
                "fault": {"code": "E_OVERCURRENT", "latched": True},
            },
        )
        self.assertNotIn("fault", info["ext"])
        self.err(self.c.request("power.target.on"), "E_STATE")
        self.err(self.c.request("power.target.cycle"), "E_STATE")

        self.assertEqual(
            self.ok(self.c.request("fault.clear")), {"cleared": True, "faults": []}
        )
        info = self.info()
        self.assertEqual(
            info["target"], {"mv": 3300, "ilim_ma": 1000, "on": False}
        )
        self.ok(self.c.control("@load target 120"))
        self.assertIs(self.ok(self.c.request("power.target.on"))["on"], True)

    def test_ext_periodic_trip_latch_and_clear(self):
        self.ok(self.set_source("ext"))
        self.ok(self.c.control("@load ext 6000"))
        self.ok(self.c.request("power.ext.on"))

        reply = self.c.control("@advance 100")
        faults = events_named(reply.events, "fault")
        self.assertEqual(len(faults), 1, reply.events)
        self.assertEqual(faults[0]["ts_ms"], 1)
        self.assertEqual(
            faults[0]["data"],
            {"code": "E_OVERCURRENT", "channel": "ext", "latched": True},
        )
        power = self.power_events(reply.events)
        self.assertEqual(len(power), 1)
        self.assertIs(power[0]["data"]["ext_on"], False)

        info = self.info()
        self.assertEqual(
            info["ext"],
            {
                "on": False,
                "range_mode": "auto",
                "range": "high",
                "fault": {"code": "E_OVERCURRENT", "latched": True},
            },
        )
        self.assertNotIn("fault", info["target"])
        self.err(self.c.request("power.ext.on"), "E_STATE")
        self.err(self.c.request("power.ext.cycle"), "E_STATE")

        self.assertEqual(
            self.ok(self.c.request("fault.clear")), {"cleared": True, "faults": []}
        )
        self.assertEqual(
            self.info()["ext"],
            {"on": False, "range_mode": "auto", "range": "high"},
        )
        self.ok(self.c.control("@load ext 100"))
        self.assertIs(self.ok(self.c.request("power.ext.on"))["on"], True)

    def test_measure_trip_before_tick_and_result_samples(self):
        self.ok(self.set_source("int"))
        self.ok(self.c.request("power.target.set", {"mv": 3300, "ilim_ma": 1000}))
        self.ok(self.c.control("@load target 1500"))
        self.ok(self.c.request("power.target.on"))

        reply = self.c.request(
            "measure.read", {"channel": "target", "duration_ms": 20, "interval_ms": 10}
        )
        result = self.ok(reply)
        self.assertEqual(result["samples"], 2)
        self.assertEqual(result["max"], {"mv": 3300, "ma": 1500, "mw": 4950})
        self.assertEqual(result["last"], {"mv": 0, "ma": 0, "mw": 0})
        events = reply.events
        faults = events_named(events, "fault")
        self.assertEqual(len(faults), 1, events)
        self.assertEqual(faults[0]["data"]["channel"], "target")
        power = self.power_events(events)
        self.assertEqual(power[-1]["data"]["target_on"], False)
        self.assertTrue(self.info()["target"]["fault"]["latched"])

    def test_fault_clear_stops_buzzer(self):
        self.assertEqual(
            self.ok(self.c.request("buzzer.beep", {"ms": 1000})),
            {"ms": 1000, "hz": 2700},
        )
        self.assertTrue(self.info()["buzzer"]["active"])
        self.assertEqual(
            self.ok(self.c.request("fault.clear")), {"cleared": False, "faults": []}
        )
        self.assertEqual(
            self.info()["buzzer"],
            {"active": False, "hz": 0, "remaining_ms": 0},
        )


if __name__ == "__main__":
    unittest.main()
