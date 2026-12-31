"""Local UI buzzer: simulator, CLI and firmware-harness interop tests."""

from __future__ import annotations

import unittest

from udbctl.client import UdbClient
from udbctl.transport import SubprocessTransport

from tests.helpers import (
    drain,
    err,
    make_sim,
    ok,
    parse_jsonl,
    require_firmware_harness,
    run_cli,
)


class SimulatorBuzzerTests(unittest.TestCase):
    def test_info_defaults_and_capability(self) -> None:
        sim, _ = make_sim()
        info = ok(sim, "info")
        self.assertEqual(
            info["buzzer"], {"active": False, "hz": 0, "remaining_ms": 0}
        )
        self.assertIn("buzzer.beep", info["capabilities"])

    def test_beep_defaults_nonblocking_and_expiry(self) -> None:
        sim, clock = make_sim()
        self.assertEqual(
            ok(sim, "buzzer.beep", {"ms": 150}), {"ms": 150, "hz": 2700}
        )
        self.assertEqual(drain(sim), [])
        self.assertEqual(
            ok(sim, "info")["buzzer"],
            {"active": True, "hz": 2700, "remaining_ms": 150},
        )

        # The command returned immediately; the fake clock controls expiry.
        clock.advance(100)
        self.assertEqual(
            ok(sim, "info")["buzzer"],
            {"active": True, "hz": 2700, "remaining_ms": 50},
        )
        clock.advance(50)
        self.assertEqual(
            ok(sim, "info")["buzzer"],
            {"active": False, "hz": 0, "remaining_ms": 0},
        )

    def test_hz_boundaries_restart_and_validation(self) -> None:
        sim, clock = make_sim()
        self.assertEqual(
            ok(sim, "buzzer.beep", {"ms": 200, "hz": 4000}),
            {"ms": 200, "hz": 4000},
        )
        clock.advance(100)
        self.assertEqual(
            ok(sim, "buzzer.beep", {"ms": 50, "hz": 2000}),
            {"ms": 50, "hz": 2000},
        )
        self.assertEqual(
            ok(sim, "info")["buzzer"],
            {"active": True, "hz": 2000, "remaining_ms": 50},
        )

        cases = [
            ({}, "E_ARG"),
            ({"ms": "10"}, "E_ARG"),
            ({"ms": 10.0}, "E_ARG"),
            ({"ms": True}, "E_ARG"),
            ({"ms": 0}, "E_RANGE"),
            ({"ms": 5001}, "E_RANGE"),
            ({"ms": 100, "hz": "2700"}, "E_ARG"),
            ({"ms": 100, "hz": True}, "E_ARG"),
            ({"ms": 100, "hz": 1999}, "E_RANGE"),
            ({"ms": 100, "hz": 4001}, "E_RANGE"),
        ]
        for args, code in cases:
            with self.subTest(args=args):
                self.assertEqual(err(sim, "buzzer.beep", args)["error"]["code"], code)
                # Invalid beeps do not disturb the active timer.
                self.assertEqual(
                    ok(sim, "info")["buzzer"],
                    {"active": True, "hz": 2000, "remaining_ms": 50},
                )


class CliBuzzerTests(unittest.TestCase):
    def test_beep_human_json_and_help(self) -> None:
        result = run_cli("buzzer", "beep", "--ms", "150", "--sim-fresh")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("buzzer: 150 ms @ 2700 Hz", result.stdout)

        result = run_cli(
            "buzzer", "beep", "--ms", "120", "--hz", "3000", "--json", "--sim-fresh"
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = next(frame for frame in parse_jsonl(result.stdout) if frame.get("ok"))
        self.assertEqual(payload["result"], {"ms": 120, "hz": 3000})

        result = run_cli("--help")
        self.assertEqual(result.returncode, 0)
        self.assertIn("buzzer", result.stdout)
        result = run_cli("buzzer", "beep", "--help")
        self.assertEqual(result.returncode, 0)
        self.assertIn("--ms", result.stdout)
        self.assertIn("--hz", result.stdout)


class FirmwareBuzzerInteropTests(unittest.TestCase):
    def setUp(self) -> None:
        harness = require_firmware_harness(self)
        self.transport = SubprocessTransport([str(harness)])
        self.client = UdbClient(self.transport, default_timeout=10.0)
        self.client.start()
        self.addCleanup(self.client.close)

    def test_beep_and_virtual_time_expiry_against_firmware(self) -> None:
        info = self.client.request("info")
        self.assertEqual(
            info["buzzer"], {"active": False, "hz": 0, "remaining_ms": 0}
        )
        self.assertIn("buzzer.beep", info["capabilities"])
        self.assertEqual(
            self.client.request("buzzer.beep", {"ms": 150, "hz": 3000}),
            {"ms": 150, "hz": 3000},
        )
        self.assertEqual(
            self.client.request("info")["buzzer"],
            {"active": True, "hz": 3000, "remaining_ms": 150},
        )
        self.client.send_raw_line("@advance 100")
        self.assertEqual(
            self.client.request("info")["buzzer"],
            {"active": True, "hz": 3000, "remaining_ms": 50},
        )
        self.client.send_raw_line("@advance 50")
        self.assertEqual(
            self.client.request("info")["buzzer"],
            {"active": False, "hz": 0, "remaining_ms": 0},
        )


if __name__ == "__main__":
    unittest.main()
