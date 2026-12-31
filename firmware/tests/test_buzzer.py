"""Local UI buzzer: non-blocking beep timing, validation and HAL failures."""

import unittest

from udbtest import UdbTestCase


class BuzzerBeepTests(UdbTestCase):
    def test_info_defaults_and_capabilities(self):
        info = self.info()
        self.assertEqual(
            info["buzzer"], {"active": False, "hz": 0, "remaining_ms": 0}
        )
        self.assertIn("buzzer.beep", info["capabilities"])

    def test_default_hz_nonblocking_and_auto_stop(self):
        reply = self.c.request("buzzer.beep", {"ms": 150})
        self.assertEqual(self.ok(reply), {"ms": 150, "hz": 2700})
        self.assertEqual(reply.events, [])
        self.assertEqual(
            self.info()["buzzer"],
            {"active": True, "hz": 2700, "remaining_ms": 150},
        )

        # The beep is non-blocking: a blocking measurement runs while it is
        # active and the beep's own deadline keeps counting.
        reply = self.c.request(
            "measure.read", {"channel": "pd", "duration_ms": 40, "interval_ms": 10}
        )
        result = self.ok(reply)
        self.assertEqual(result["start_ms"], 0)
        self.assertEqual(result["end_ms"], 40)
        self.assertEqual(
            self.info()["buzzer"],
            {"active": True, "hz": 2700, "remaining_ms": 110},
        )

        # Idle ticks stop it at exactly the requested duration.
        reply = self.c.advance(109)
        self.assertEqual(self.ok(reply)["buzzer"]["remaining_ms"], 1)
        reply = self.c.advance(1)
        self.assertEqual(
            self.ok(reply)["buzzer"],
            {"active": False, "hz": 0, "remaining_ms": 0},
        )

    def test_custom_hz_restart_and_blocking_command(self):
        self.assertEqual(
            self.ok(self.c.request("buzzer.beep", {"ms": 200, "hz": 4000})),
            {"ms": 200, "hz": 4000},
        )
        self.assertEqual(
            self.info()["buzzer"],
            {"active": True, "hz": 4000, "remaining_ms": 200},
        )

        # A second beep replaces the duration/frequency.
        self.assertEqual(
            self.ok(self.c.request("buzzer.beep", {"ms": 50, "hz": 2000})),
            {"ms": 50, "hz": 2000},
        )
        self.assertEqual(
            self.info()["buzzer"],
            {"active": True, "hz": 2000, "remaining_ms": 50},
        )

        # Blocking commands pump tick, so the timer expires during reset.pulse.
        self.assertEqual(self.ok(self.c.request("reset.pulse", {"ms": 60})), {"ms": 60})
        self.assertEqual(
            self.info()["buzzer"],
            {"active": False, "hz": 0, "remaining_ms": 0},
        )

    def test_validation_and_hal_failure(self):
        cases = [
            ({}, "E_ARG"),
            ({"ms": "10"}, "E_ARG"),
            ({"ms": 10.0}, "E_ARG"),
            ({"ms": True}, "E_ARG"),
            ({"ms": None}, "E_ARG"),
            ({"ms": 0}, "E_RANGE"),
            ({"ms": 5001}, "E_RANGE"),
            ({"ms": 100, "hz": "2700"}, "E_ARG"),
            ({"ms": 100, "hz": 2700.0}, "E_ARG"),
            ({"ms": 100, "hz": True}, "E_ARG"),
            ({"ms": 100, "hz": None}, "E_ARG"),
            ({"ms": 100, "hz": 1999}, "E_RANGE"),
            ({"ms": 100, "hz": 4001}, "E_RANGE"),
        ]
        for args, code in cases:
            with self.subTest(args=args):
                reply = self.c.request("buzzer.beep", args)
                self.err(reply, code)
                self.assertEqual(reply.events, [])
        self.assertEqual(
            self.info()["buzzer"],
            {"active": False, "hz": 0, "remaining_ms": 0},
        )

        # HAL failure: E_HW, no timer/state commit.
        self.ok(self.c.control("@fail buzzer 1"))
        self.err(self.c.request("buzzer.beep", {"ms": 100, "hz": 3000}), "E_HW")
        self.assertEqual(
            self.info()["buzzer"],
            {"active": False, "hz": 0, "remaining_ms": 0},
        )
        self.ok(self.c.control("@fail buzzer 0"))

        self.assertEqual(
            self.ok(self.c.request("buzzer.beep", {"ms": 100, "hz": 3000})),
            {"ms": 100, "hz": 3000},
        )
        self.assertEqual(
            self.info()["buzzer"],
            {"active": True, "hz": 3000, "remaining_ms": 100},
        )


if __name__ == "__main__":
    unittest.main()
