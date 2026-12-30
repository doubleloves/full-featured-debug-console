"""Target / external power commands, safety interlocks, events, HAL failures."""

import unittest

from udbtest import UdbTestCase


class TargetSetTests(UdbTestCase):
    def test_set_valid_defaults_and_events(self):
        reply = self.c.request("power.target.set", {"mv": 1800})
        self.assertEqual(
            self.ok(reply), {"mv": 1800, "ilim_ma": 2000, "on": False}
        )
        events = self.power_events(reply.events)
        self.assertEqual(len(events), 1, reply.events)
        data = events[0]["data"]
        self.assertEqual(data["source"], "off")
        self.assertIs(data["target_on"], False)
        self.assertEqual(data["target_mv"], 1800)
        self.assertEqual(data["target_ilim_ma"], 2000)
        self.assertEqual(events[0]["ts_ms"], 0)

        # Every supported voltage and the ilim boundaries are accepted.
        for mv, ilim in ((1800, 500), (3300, 3000), (5000, 500), (5000, 3000)):
            with self.subTest(mv=mv, ilim=ilim):
                reply = self.c.request(
                    "power.target.set", {"mv": mv, "ilim_ma": ilim}
                )
                self.assertEqual(
                    self.ok(reply), {"mv": mv, "ilim_ma": ilim, "on": False}
                )

        # Omitted ilim_ma means the documented default 2000 mA, not "keep
        # whatever was set last".
        self.ok(self.c.request("power.target.set", {"mv": 3300, "ilim_ma": 2500}))
        reply = self.c.request("power.target.set", {"mv": 5000})
        self.assertEqual(
            self.ok(reply), {"mv": 5000, "ilim_ma": 2000, "on": False}
        )
        info = self.info()
        self.assertEqual(info["target"], {"mv": 5000, "ilim_ma": 2000, "on": False})

        # Setting the already-active values is a no-op: success, but no
        # power.state event because nothing changed.
        reply = self.c.request("power.target.set", {"mv": 5000, "ilim_ma": 2000})
        self.assertEqual(
            self.ok(reply), {"mv": 5000, "ilim_ma": 2000, "on": False}
        )
        self.assertEqual(reply.events, [])

    def test_set_validation_and_state_unchanged_on_error(self):
        self.ok(self.c.request("power.target.set", {"mv": 3300, "ilim_ma": 2500}))
        cases = [
            ({}, "E_ARG"),
            ({"mv": "3300"}, "E_ARG"),
            ({"mv": 3300.0}, "E_ARG"),
            ({"mv": True}, "E_ARG"),
            ({"mv": None}, "E_ARG"),
            ({"mv": 2500}, "E_RANGE"),
            ({"mv": 1799}, "E_RANGE"),
            ({"mv": 5001}, "E_RANGE"),
            ({"mv": 0}, "E_RANGE"),
            ({"mv": -1800}, "E_RANGE"),
            ({"mv": 3300, "ilim_ma": "2000"}, "E_ARG"),
            ({"mv": 3300, "ilim_ma": 2000.0}, "E_ARG"),
            ({"mv": 3300, "ilim_ma": True}, "E_ARG"),
            ({"mv": 3300, "ilim_ma": None}, "E_ARG"),
            ({"mv": 3300, "ilim_ma": 499}, "E_RANGE"),
            ({"mv": 3300, "ilim_ma": 3001}, "E_RANGE"),
            ({"mv": 3300, "ilim_ma": -1}, "E_RANGE"),
        ]
        for args, code in cases:
            with self.subTest(args=args):
                reply = self.c.request("power.target.set", args)
                self.err(reply, code)
                self.assertEqual(reply.events, [], "failed set must not emit power.state")
        self.assertEqual(
            self.info()["target"], {"mv": 3300, "ilim_ma": 2500, "on": False}
        )

    def test_set_is_configuration_only_even_when_source_is_ext_or_off(self):
        for source in ("off", "ext"):
            with self.subTest(source=source):
                self.ok(self.set_source(source))
                reply = self.c.request(
                    "power.target.set", {"mv": 1800, "ilim_ma": 1000}
                )
                self.assertEqual(
                    self.ok(reply), {"mv": 1800, "ilim_ma": 1000, "on": False}
                )
                info = self.info()
                self.assertEqual(info["source"], source)
                self.assertEqual(info["target"]["on"], False)
                self.err(self.c.request("power.target.on"), "E_STATE")

    def test_set_refused_while_target_is_on(self):
        self.set_default_target()
        self.ok(self.c.request("power.target.on"))
        reply = self.c.request("power.target.set", {"mv": 5000})
        self.err(reply, "E_STATE")
        self.assertEqual(reply.events, [])
        info = self.info()
        self.assertEqual(info["target"], {"mv": 3300, "ilim_ma": 2000, "on": True})

        self.ok(self.c.request("power.target.off"))
        reply = self.c.request("power.target.set", {"mv": 5000})
        self.assertEqual(
            self.ok(reply), {"mv": 5000, "ilim_ma": 2000, "on": False}
        )


class TargetSwitchTests(UdbTestCase):
    def test_on_requires_source_int(self):
        # SOURCE=OFF
        reply = self.c.request("power.target.on")
        self.err(reply, "E_STATE")
        self.assertEqual(reply.events, [])
        self.assertFalse(self.info()["target"]["on"])

        # SOURCE=EXT
        self.ok(self.set_source("ext"))
        reply = self.c.request("power.target.on")
        self.err(reply, "E_STATE")
        self.assertEqual(reply.events, [])
        reply = self.c.request("power.target.cycle")
        self.err(reply, "E_STATE")
        self.assertEqual(reply.events, [])
        self.assertFalse(self.info()["target"]["on"])

        # OFF is always allowed, even when SOURCE forbids power-on.
        reply = self.c.request("power.target.off")
        self.assertEqual(self.ok(reply), {"mv": 3300, "ilim_ma": 2000, "on": False})

        self.ok(self.set_source("int"))
        reply = self.c.request("power.target.on")
        self.assertEqual(self.ok(reply)["on"], True)

    def test_on_off_events_and_idempotence(self):
        self.ok(self.set_source("int"))
        reply = self.c.request("power.target.on")
        self.assertEqual(
            self.ok(reply), {"mv": 3300, "ilim_ma": 2000, "on": True}
        )
        events = self.power_events(reply.events)
        self.assertEqual(len(events), 1, reply.events)
        self.assertEqual(events[0]["data"]["source"], "int")
        self.assertIs(events[0]["data"]["target_on"], True)
        self.assertEqual(events[0]["ts_ms"], 0)
        self.assertTrue(self.info()["target"]["on"])

        # Already on: idempotent success, no extra state event.
        reply = self.c.request("power.target.on")
        self.assertTrue(reply.ok)
        self.assertEqual(reply.events, [])

        reply = self.c.request("power.target.off")
        self.assertEqual(
            self.ok(reply), {"mv": 3300, "ilim_ma": 2000, "on": False}
        )
        events = self.power_events(reply.events)
        self.assertEqual(len(events), 1, reply.events)
        self.assertIs(events[0]["data"]["target_on"], False)
        self.assertFalse(self.info()["target"]["on"])

        # Already off: idempotent success, no extra state event.
        reply = self.c.request("power.target.off")
        self.assertTrue(reply.ok)
        self.assertEqual(reply.events, [])

    def test_vtref_back_power_interlock(self):
        self.ok(self.set_source("int"))
        self.ok(self.c.control("@vtref 1"))

        reply = self.c.request("power.target.on")
        self.err(reply, "E_SAFETY")
        self.assertEqual(reply.events, [])
        self.assertFalse(self.info()["target"]["on"])

        reply = self.c.request("power.target.cycle")
        self.err(reply, "E_SAFETY")
        self.assertEqual(reply.events, [])
        self.assertFalse(self.info()["target"]["on"])

        self.ok(self.c.control("@vtref 0"))
        self.assertTrue(self.ok(self.c.request("power.target.on"))["on"])

        # VTREF present while already ON: cycle must refuse before switching
        # off, so the target state is not disturbed.
        self.ok(self.c.control("@vtref 1"))
        reply = self.c.request("power.target.cycle", {"off_ms": 100})
        self.err(reply, "E_SAFETY")
        self.assertEqual(reply.events, [])
        self.assertTrue(self.info()["target"]["on"])

        # Turn-off is still permitted (safe direction).
        self.assertEqual(self.ok(self.c.request("power.target.off"))["on"], False)
        reply = self.c.request("power.target.cycle")
        self.err(reply, "E_SAFETY")
        self.assertFalse(self.info()["target"]["on"])

    def test_cycle_timing_events_and_defaults(self):
        self.set_default_target()
        reply = self.c.request(
            "power.target.cycle", {"off_ms": 50, "settle_ms": 200}
        )
        result = self.ok(reply)
        self.assertEqual(
            result,
            {
                "mv": 3300,
                "ilim_ma": 2000,
                "on": True,
                "off_ms": 50,
                "settle_ms": 200,
            },
        )
        # Target started OFF, so the first cycle only emits the ON transition
        # (the ON event is queued at t=50 while settle_ms runs to t=250).
        events = self.power_events(reply.events)
        self.assertEqual([e["data"]["target_on"] for e in events], [True])
        self.assertEqual(events[0]["ts_ms"], 50)
        self.assertTrue(self.info()["target"]["on"])

        # Default timing: off_ms=100, settle_ms=0. Target is now ON, so the
        # cycle emits the off transition (t=250) and then the on transition
        # (t=350).
        reply = self.c.request("power.target.cycle")
        result = self.ok(reply)
        self.assertEqual(result["off_ms"], 100)
        self.assertEqual(result["settle_ms"], 0)
        self.assertTrue(result["on"])
        events = self.power_events(reply.events)
        self.assertEqual([e["data"]["target_on"] for e in events], [False, True])
        self.assertEqual(events[0]["ts_ms"], 250)
        self.assertEqual(events[1]["ts_ms"], 350)

        # Cycle from OFF only emits the ON transition.
        self.ok(self.c.request("power.target.off"))
        reply = self.c.request("power.target.cycle", {"off_ms": 50})
        self.ok(reply)
        events = self.power_events(reply.events)
        self.assertEqual([e["data"]["target_on"] for e in events], [True])
        # t=350 after the two cycles, then a 50 ms off window => t=400.
        self.assertEqual(reply.events[0]["ts_ms"], 400)

    def test_cycle_validation(self):
        self.set_default_target()
        self.assertTrue(self.ok(self.c.request("power.target.on"))["on"])
        cases = [
            ({"off_ms": 49}, "E_RANGE"),
            ({"off_ms": 5001}, "E_RANGE"),
            ({"off_ms": "50"}, "E_ARG"),
            ({"off_ms": 50.0}, "E_ARG"),
            ({"off_ms": None}, "E_ARG"),
            ({"settle_ms": -1}, "E_RANGE"),
            ({"settle_ms": 2001}, "E_RANGE"),
            ({"settle_ms": "0"}, "E_ARG"),
            ({"settle_ms": 0.0}, "E_ARG"),
        ]
        for args, code in cases:
            with self.subTest(args=args):
                reply = self.c.request("power.target.cycle", args)
                self.err(reply, code)
                self.assertEqual(reply.events, [])
        # Failed cycles must not have cycled the output.
        self.assertTrue(self.info()["target"]["on"])

        # Boundary values are accepted.
        reply = self.c.request("power.target.cycle", {"off_ms": 50, "settle_ms": 0})
        self.ok(reply)
        reply = self.c.request("power.target.cycle", {"off_ms": 5000, "settle_ms": 2000})
        self.assertTrue(self.ok(reply)["on"])

    def test_source_change_forces_target_off(self):
        self.set_default_target()
        self.ok(self.c.request("power.target.on"))
        reply = self.set_source("ext")
        self.ok(reply)
        events = self.power_events(reply.events)
        self.assertEqual(len(events), 1, reply.events)
        self.assertEqual(events[0]["data"]["source"], "ext")
        self.assertIs(events[0]["data"]["target_on"], False)
        info = self.info()
        self.assertEqual(info["source"], "ext")
        self.assertFalse(info["target"]["on"])
        # Interlock still applies after the automatic shutdown.
        self.err(self.c.request("power.target.on"), "E_STATE")

        # Switch to INT and turn target on; moving to OFF also forces it off.
        self.ok(self.set_source("int"))
        self.ok(self.c.request("power.target.on"))
        reply = self.set_source("off")
        events = self.power_events(reply.events)
        self.assertEqual(len(events), 1, reply.events)
        self.assertEqual(events[0]["data"]["source"], "off")
        self.assertIs(events[0]["data"]["target_on"], False)
        self.assertFalse(self.info()["target"]["on"])


class ExtPowerTests(UdbTestCase):
    def test_ext_on_off_requires_source_ext(self):
        for source in ("off", "int"):
            with self.subTest(source=source):
                self.ok(self.set_source(source))
                reply = self.c.request("power.ext.on")
                self.err(reply, "E_STATE")
                self.assertEqual(reply.events, [])
                self.err(self.c.request("power.ext.cycle"), "E_STATE")
                self.assertFalse(self.info()["ext"]["on"])

        # OFF is always allowed.
        reply = self.c.request("power.ext.off")
        self.assertEqual(
            self.ok(reply), {"on": False, "range": "high", "range_mode": "auto"}
        )

        self.ok(self.set_source("ext"))
        reply = self.c.request("power.ext.on")
        self.assertEqual(
            self.ok(reply), {"on": True, "range": "high", "range_mode": "auto"}
        )
        events = self.power_events(reply.events)
        self.assertEqual(len(events), 1, reply.events)
        self.assertEqual(events[0]["data"]["source"], "ext")
        self.assertIs(events[0]["data"]["ext_on"], True)
        self.assertIs(events[0]["data"]["target_on"], False)
        self.assertTrue(self.info()["ext"]["on"])

        # Already on: idempotent.
        reply = self.c.request("power.ext.on")
        self.assertTrue(reply.ok)
        self.assertEqual(reply.events, [])

        reply = self.c.request("power.ext.off")
        self.assertEqual(
            self.ok(reply), {"on": False, "range": "high", "range_mode": "auto"}
        )
        events = self.power_events(reply.events)
        self.assertEqual(len(events), 1, reply.events)
        self.assertIs(events[0]["data"]["ext_on"], False)

        reply = self.c.request("power.ext.off")
        self.assertTrue(reply.ok)
        self.assertEqual(reply.events, [])

        # Neither output may be energised from the other SOURCE position.
        self.ok(self.c.request("power.ext.on"))
        self.err(self.c.request("power.target.on"), "E_STATE")

    def test_ext_cycle_timing_events_and_validation(self):
        self.ok(self.set_source("ext"))
        self.ok(self.c.request("power.ext.on"))
        reply = self.c.request("power.ext.cycle")
        result = self.ok(reply)
        self.assertEqual(
            result,
            {
                "on": True,
                "range": "high",
                "range_mode": "auto",
                "off_ms": 100,
            },
        )
        events = self.power_events(reply.events)
        self.assertEqual([e["data"]["ext_on"] for e in events], [False, True])
        self.assertEqual(events[1]["ts_ms"] - events[0]["ts_ms"], 100)
        self.assertTrue(self.info()["ext"]["on"])

        reply = self.c.request("power.ext.cycle", {"off_ms": 250})
        self.assertEqual(self.ok(reply)["off_ms"], 250)
        events = self.power_events(reply.events)
        self.assertEqual([e["data"]["ext_on"] for e in events], [False, True])
        self.assertEqual(events[1]["ts_ms"] - events[0]["ts_ms"], 250)

        # Cycle from OFF only emits the ON transition.
        self.ok(self.c.request("power.ext.off"))
        reply = self.c.request("power.ext.cycle", {"off_ms": 50})
        self.ok(reply)
        events = self.power_events(reply.events)
        self.assertEqual([e["data"]["ext_on"] for e in events], [True])

        cases = [
            ({"off_ms": 49}, "E_RANGE"),
            ({"off_ms": 5001}, "E_RANGE"),
            ({"off_ms": "50"}, "E_ARG"),
            ({"off_ms": 50.0}, "E_ARG"),
            ({"off_ms": None}, "E_ARG"),
        ]
        for args, code in cases:
            with self.subTest(args=args):
                reply = self.c.request("power.ext.cycle", args)
                self.err(reply, code)
                self.assertEqual(reply.events, [])

    def test_ext_source_change_forces_output_off(self):
        self.ok(self.set_source("ext"))
        self.ok(self.c.request("power.ext.on"))
        reply = self.set_source("off")
        events = self.power_events(reply.events)
        self.assertEqual(len(events), 1, reply.events)
        self.assertEqual(events[0]["data"]["source"], "off")
        self.assertIs(events[0]["data"]["ext_on"], False)
        self.assertFalse(self.info()["ext"]["on"])
        self.err(self.c.request("power.ext.on"), "E_STATE")

        self.ok(self.set_source("ext"))
        self.ok(self.c.request("power.ext.on"))
        reply = self.set_source("int")
        events = self.power_events(reply.events)
        self.assertEqual(len(events), 1, reply.events)
        self.assertEqual(events[0]["data"]["source"], "int")
        self.assertIs(events[0]["data"]["ext_on"], False)
        self.assertFalse(self.info()["ext"]["on"])

    def test_ext_range_set_modes_and_events(self):
        reply = self.c.request("power.ext.range.set", {"mode": "high"})
        self.assertEqual(self.ok(reply), {"mode": "high", "range": "high"})
        events = self.power_events(reply.events)
        self.assertEqual(len(events), 1, reply.events)
        self.assertEqual(events[0]["data"]["ext_range_mode"], "high")
        self.assertEqual(events[0]["data"]["ext_range"], "high")

        # Same mode again: no state change, no event.
        reply = self.c.request("power.ext.range.set", {"mode": "high"})
        self.assertEqual(self.ok(reply), {"mode": "high", "range": "high"})
        self.assertEqual(reply.events, [])

        reply = self.c.request("power.ext.range.set", {"mode": "auto"})
        self.assertEqual(self.ok(reply), {"mode": "auto", "range": "high"})
        events = self.power_events(reply.events)
        self.assertEqual(len(events), 1, reply.events)
        self.assertEqual(events[0]["data"]["ext_range_mode"], "auto")

        # "low" can never be forced by the host.
        cases = [
            ({}, "E_ARG"),
            ({"mode": "low"}, "E_ARG"),
            ({"mode": "AUTO"}, "E_ARG"),
            ({"mode": ""}, "E_ARG"),
            ({"mode": 1}, "E_ARG"),
            ({"mode": None}, "E_ARG"),
            ({"mode": True}, "E_ARG"),
        ]
        for args, code in cases:
            with self.subTest(args=args):
                reply = self.c.request("power.ext.range.set", args)
                self.err(reply, code)
                self.assertEqual(reply.events, [])
        info = self.info()
        self.assertEqual(info["ext"]["range_mode"], "auto")
        self.assertEqual(info["ext"]["range"], "high")

    def test_range_set_allowed_regardless_of_source(self):
        for source in ("off", "int"):
            with self.subTest(source=source):
                self.ok(self.set_source(source))
                reply = self.c.request("power.ext.range.set", {"mode": "high"})
                self.assertEqual(self.ok(reply)["mode"], "high")
                reply = self.c.request("power.ext.range.set", {"mode": "auto"})
                self.assertEqual(self.ok(reply)["mode"], "auto")


class HalFailureTests(UdbTestCase):
    def test_target_hal_failures_do_not_commit_state(self):
        self.ok(self.set_source("int"))

        self.ok(self.c.control("@fail target_set 1"))
        reply = self.c.request("power.target.set", {"mv": 5000, "ilim_ma": 1000})
        self.err(reply, "E_HW")
        self.assertEqual(reply.events, [])
        self.assertEqual(
            self.info()["target"], {"mv": 3300, "ilim_ma": 2000, "on": False}
        )
        self.ok(self.c.control("@fail target_set 0"))

        self.ok(self.c.control("@fail target_on 1"))
        reply = self.c.request("power.target.on")
        self.err(reply, "E_HW")
        self.assertEqual(reply.events, [])
        self.assertFalse(self.info()["target"]["on"])
        self.ok(self.c.control("@fail target_on 0"))
        self.assertTrue(self.ok(self.c.request("power.target.on"))["on"])

        self.ok(self.c.control("@fail target_off 1"))
        reply = self.c.request("power.target.off")
        self.err(reply, "E_HW")
        self.assertEqual(reply.events, [])
        self.assertTrue(self.info()["target"]["on"], "failed off must not clear state")
        self.ok(self.c.control("@fail target_off 0"))
        self.assertFalse(self.ok(self.c.request("power.target.off"))["on"])

    def test_ext_hal_failures_do_not_commit_state(self):
        self.ok(self.set_source("ext"))

        self.ok(self.c.control("@fail ext_on 1"))
        reply = self.c.request("power.ext.on")
        self.err(reply, "E_HW")
        self.assertEqual(reply.events, [])
        self.assertFalse(self.info()["ext"]["on"])
        self.ok(self.c.control("@fail ext_on 0"))
        self.assertTrue(self.ok(self.c.request("power.ext.on"))["on"])

        self.ok(self.c.control("@fail ext_off 1"))
        reply = self.c.request("power.ext.off")
        self.err(reply, "E_HW")
        self.assertEqual(reply.events, [])
        self.assertTrue(self.info()["ext"]["on"], "failed off must not clear state")
        self.ok(self.c.control("@fail ext_off 0"))
        self.assertFalse(self.ok(self.c.request("power.ext.off"))["on"])

        self.ok(self.c.control("@fail ext_range_set 1"))
        reply = self.c.request("power.ext.range.set", {"mode": "high"})
        self.err(reply, "E_HW")
        self.assertEqual(reply.events, [])
        info = self.info()
        self.assertEqual(info["ext"]["range_mode"], "auto")
        self.assertEqual(info["ext"]["range"], "high")
        self.ok(self.c.control("@fail ext_range_set 0"))
        self.assertEqual(
            self.ok(self.c.request("power.ext.range.set", {"mode": "high"}))["mode"],
            "high",
        )

    def test_cycle_hal_failures(self):
        self.set_default_target()

        self.ok(self.c.control("@fail target_on 1"))
        reply = self.c.request("power.target.cycle", {"off_ms": 50})
        self.err(reply, "E_HW")
        self.assertFalse(self.info()["target"]["on"])
        self.ok(self.c.control("@fail target_on 0"))

        self.ok(self.c.request("power.target.on"))
        self.ok(self.c.control("@fail target_off 1"))
        reply = self.c.request("power.target.cycle", {"off_ms": 50})
        self.err(reply, "E_HW")
        self.assertTrue(self.info()["target"]["on"])
        self.ok(self.c.control("@fail target_off 0"))

        self.ok(self.set_source("ext"))
        self.ok(self.c.control("@fail ext_on 1"))
        reply = self.c.request("power.ext.cycle", {"off_ms": 50})
        self.err(reply, "E_HW")
        self.assertFalse(self.info()["ext"]["on"])
        self.ok(self.c.control("@fail ext_on 0"))

        self.ok(self.c.request("power.ext.on"))
        self.ok(self.c.control("@fail ext_off 1"))
        reply = self.c.request("power.ext.cycle", {"off_ms": 50})
        self.err(reply, "E_HW")
        self.assertTrue(self.info()["ext"]["on"])
        self.ok(self.c.control("@fail ext_off 0"))


if __name__ == "__main__":
    unittest.main()
