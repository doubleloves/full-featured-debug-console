"""Target-control BOOT0/BOOT1 straps and nRESET pulse commands."""

import unittest

from udbtest import UdbTestCase


class BootSetTests(UdbTestCase):
    def test_info_defaults_capabilities_and_boot_set(self):
        info = self.info()
        self.assertEqual(info["boot"], {"boot0": False, "boot1": False})
        for capability in ("boot.set", "reset.pulse"):
            self.assertIn(capability, info["capabilities"])

        for boot0, boot1 in ((1, 0), (0, 1), (1, 1), (0, 0)):
            with self.subTest(boot0=boot0, boot1=boot1):
                reply = self.c.request(
                    "boot.set", {"boot0": boot0, "boot1": boot1}
                )
                self.assertEqual(
                    self.ok(reply), {"boot0": boot0, "boot1": boot1}
                )
                self.assertEqual(reply.events, [])
                self.assertEqual(
                    self.info()["boot"],
                    {"boot0": bool(boot0), "boot1": bool(boot1)},
                )

    def test_validation_and_state_unchanged_on_error(self):
        self.ok(self.c.request("boot.set", {"boot0": 1, "boot1": 0}))
        cases = [
            ({}, "E_ARG"),
            ({"boot0": 1}, "E_ARG"),
            ({"boot1": 0}, "E_ARG"),
            ({"boot0": "1", "boot1": 0}, "E_ARG"),
            ({"boot0": 1, "boot1": "0"}, "E_ARG"),
            ({"boot0": True, "boot1": 0}, "E_ARG"),
            ({"boot0": None, "boot1": 0}, "E_ARG"),
            ({"boot0": 1.0, "boot1": 0}, "E_ARG"),
            ({"boot0": 2, "boot1": 0}, "E_RANGE"),
            ({"boot0": 0, "boot1": -1}, "E_RANGE"),
        ]
        for args, code in cases:
            with self.subTest(args=args):
                reply = self.c.request("boot.set", args)
                self.err(reply, code)
                self.assertEqual(reply.events, [])
                self.assertEqual(
                    self.info()["boot"], {"boot0": True, "boot1": False}
                )

        # A HAL failure is surfaced as E_HW and must not update the shadow.
        self.ok(self.c.control("@fail boot 1"))
        self.err(self.c.request("boot.set", {"boot0": 0, "boot1": 1}), "E_HW")
        self.assertEqual(self.info()["boot"], {"boot0": True, "boot1": False})
        self.ok(self.c.control("@fail boot 0"))
        reply = self.c.request("boot.set", {"boot0": 0, "boot1": 1})
        self.assertEqual(self.ok(reply), {"boot0": 0, "boot1": 1})


class ResetPulseTests(UdbTestCase):
    def test_pulse_timing_and_validation(self):
        cases = [
            ({}, "E_ARG"),
            ({"ms": "10"}, "E_ARG"),
            ({"ms": 10.0}, "E_ARG"),
            ({"ms": None}, "E_ARG"),
            ({"ms": True}, "E_ARG"),
            ({"ms": 0}, "E_RANGE"),
            ({"ms": 5001}, "E_RANGE"),
        ]
        for args, code in cases:
            with self.subTest(args=args):
                reply = self.c.request("reset.pulse", args)
                self.err(reply, code)
                self.assertEqual(reply.events, [])
        self.info()

        # 1 ms and 5000 ms are the accepted boundaries; each advances the
        # virtual clock by exactly the requested pulse width.
        reply = self.c.request("reset.pulse", {"ms": 1})
        self.assertEqual(self.ok(reply), {"ms": 1})
        reply = self.c.request("reset.pulse", {"ms": 5000})
        self.assertEqual(self.ok(reply), {"ms": 5000})

        # A subsequent blocking measurement starts at the post-pulse clock.
        reply = self.c.request(
            "measure.read", {"channel": "pd", "duration_ms": 10, "interval_ms": 10}
        )
        result = self.ok(reply)
        self.assertEqual(result["start_ms"], 5001)
        self.assertEqual(result["end_ms"], 5011)

    def test_pulse_pumps_telemetry_and_hal_failure(self):
        # Defaults are still untouched by the failed validation above.
        reply = self.c.request("reset.pulse", {"ms": 120})
        self.assertEqual(self.ok(reply), {"ms": 120})
        self.assertEqual(
            self.info()["target"], {"mv": 3300, "ilim_ma": 2000, "on": False}
        )

        self.ok(
            self.c.request(
                "telemetry.start", {"channels": ["target"], "interval_ms": 50}
            )
        )
        reply = self.c.request("reset.pulse", {"ms": 120})
        self.assertEqual(self.ok(reply), {"ms": 120})
        events = self.telemetry_events(reply.events)
        self.assertEqual([event["ts_ms"] for event in events], [170, 220])
        for event in events:
            self.assertEqual(event["data"]["target"], {"mv": 0, "ma": 0, "mw": 0})
        self.ok(self.c.request("telemetry.stop"))

        # HAL failure: E_HW, no pulse duration consumed, output state unchanged.
        before = self.info()["boot"]
        self.ok(self.c.control("@fail reset 1"))
        start = self.c.request(
            "measure.read", {"channel": "pd", "duration_ms": 10, "interval_ms": 10}
        )
        start_ms = self.ok(start)["end_ms"]
        reply = self.c.request("reset.pulse", {"ms": 250})
        self.err(reply, "E_HW")
        after = self.c.request(
            "measure.read", {"channel": "pd", "duration_ms": 10, "interval_ms": 10}
        )
        self.assertEqual(self.ok(after)["end_ms"] - start_ms, 10)
        self.assertEqual(self.info()["boot"], before)
        self.ok(self.c.control("@fail reset 0"))
        self.assertEqual(self.ok(self.c.request("reset.pulse", {"ms": 5})), {"ms": 5})


if __name__ == "__main__":
    unittest.main()
