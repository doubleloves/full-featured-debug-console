"""Target-control boot straps and nRESET pulse: simulator, CLI and firmware interop."""

from __future__ import annotations

import os
import tempfile
import unittest

from udbctl.client import UdbClient, UdbError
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


class SimulatorTargetCtrlTests(unittest.TestCase):
    def test_info_defaults_and_capabilities(self) -> None:
        sim, _ = make_sim()
        info = ok(sim, "info")
        self.assertEqual(info["boot"], {"boot0": False, "boot1": False})
        for capability in ("boot.set", "reset.pulse"):
            self.assertIn(capability, info["capabilities"])

    def test_boot_set_and_validation(self) -> None:
        sim, _ = make_sim()
        for boot0, boot1 in ((1, 0), (0, 1), (1, 1), (0, 0)):
            with self.subTest(boot0=boot0, boot1=boot1):
                self.assertEqual(
                    ok(sim, "boot.set", {"boot0": boot0, "boot1": boot1}),
                    {"boot0": boot0, "boot1": boot1},
                )
                self.assertEqual(
                    ok(sim, "info")["boot"],
                    {"boot0": bool(boot0), "boot1": bool(boot1)},
                )

        ok(sim, "boot.set", {"boot0": 1, "boot1": 0})
        cases = [
            ({}, "E_ARG"),
            ({"boot0": 1}, "E_ARG"),
            ({"boot1": 0}, "E_ARG"),
            ({"boot0": "1", "boot1": 0}, "E_ARG"),
            ({"boot0": True, "boot1": 0}, "E_ARG"),
            ({"boot0": None, "boot1": 0}, "E_ARG"),
            ({"boot0": 1.0, "boot1": 0}, "E_ARG"),
            ({"boot0": 2, "boot1": 0}, "E_RANGE"),
            ({"boot0": 0, "boot1": -1}, "E_RANGE"),
        ]
        for args, code in cases:
            with self.subTest(args=args):
                self.assertEqual(err(sim, "boot.set", args)["error"]["code"], code)
                self.assertEqual(
                    ok(sim, "info")["boot"], {"boot0": True, "boot1": False}
                )

    def test_reset_pulse_validation_timing_and_telemetry(self) -> None:
        sim, clock = make_sim()
        cases = [
            ({}, "E_ARG"),
            ({"ms": "10"}, "E_ARG"),
            ({"ms": 10.0}, "E_ARG"),
            ({"ms": True}, "E_ARG"),
            ({"ms": None}, "E_ARG"),
            ({"ms": 0}, "E_RANGE"),
            ({"ms": 5001}, "E_RANGE"),
        ]
        for args, code in cases:
            with self.subTest(args=args):
                self.assertEqual(err(sim, "reset.pulse", args)["error"]["code"], code)
        self.assertEqual(clock.now_ms, 0.0)

        self.assertEqual(ok(sim, "reset.pulse", {"ms": 1}), {"ms": 1})
        self.assertEqual(ok(sim, "reset.pulse", {"ms": 5000}), {"ms": 5000})
        self.assertEqual(clock.now_ms, 5001.0)

        ok(sim, "telemetry.start", {"channels": ["target"], "interval_ms": 50})
        self.assertEqual(ok(sim, "reset.pulse", {"ms": 120}), {"ms": 120})
        events = [e for e in drain(sim) if e.get("event") == "telemetry.sample"]
        self.assertEqual([e["ts_ms"] for e in events], [5051, 5101])

    def test_boot_state_persists(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "state.json")
            sim, _ = make_sim(state_file=path)
            ok(sim, "boot.set", {"boot0": 1, "boot1": 0})
            restored, _ = make_sim(state_file=path)
            self.assertEqual(
                ok(restored, "info")["boot"], {"boot0": True, "boot1": False}
            )


class CliTargetCtrlTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.state = os.path.join(self._tmp.name, "sim.json")

    def test_boot_set_and_reset_pulse(self) -> None:
        result = run_cli(
            "boot", "set", "--boot0", "1", "--boot1", "0",
            "--sim-state", self.state,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("boot: BOOT0=1 BOOT1=0", result.stdout)

        info = run_cli("info", "--json", "--sim-state", self.state)
        self.assertEqual(info.returncode, 0, info.stderr)
        info_frame = next(frame for frame in parse_jsonl(info.stdout) if frame.get("ok"))
        self.assertEqual(
            info_frame["result"]["boot"], {"boot0": True, "boot1": False}
        )
        self.assertIn("boot.set", info_frame["result"]["capabilities"])
        self.assertIn("reset.pulse", info_frame["result"]["capabilities"])

        result = run_cli(
            "reset", "pulse", "--ms", "5", "--json",
            "--sim-state", self.state,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = next(frame for frame in parse_jsonl(result.stdout) if frame.get("ok"))
        self.assertEqual(payload["result"], {"ms": 5})

        result = run_cli(
            "reset", "pulse", "--ms", "5", "--sim-state", self.state
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("reset pulse: 5 ms", result.stdout)

    def test_help_lists_target_control_commands(self) -> None:
        result = run_cli("--help")
        self.assertEqual(result.returncode, 0)
        self.assertIn("boot", result.stdout)
        self.assertIn("reset", result.stdout)
        result = run_cli("boot", "set", "--help")
        self.assertEqual(result.returncode, 0)
        self.assertIn("--boot0", result.stdout)
        self.assertIn("--boot1", result.stdout)
        result = run_cli("reset", "pulse", "--help")
        self.assertEqual(result.returncode, 0)
        self.assertIn("--ms", result.stdout)


class FirmwareTargetCtrlInteropTests(unittest.TestCase):
    def setUp(self) -> None:
        harness = require_firmware_harness(self)
        self.transport = SubprocessTransport([str(harness)])
        self.client = UdbClient(self.transport, default_timeout=10.0)
        self.client.start()
        self.addCleanup(self.client.close)

    def test_boot_set_and_reset_pulse_against_firmware(self) -> None:
        info = self.client.request("info")
        self.assertEqual(info["boot"], {"boot0": False, "boot1": False})
        for capability in ("boot.set", "reset.pulse"):
            self.assertIn(capability, info["capabilities"])

        self.assertEqual(
            self.client.request("boot.set", {"boot0": 1, "boot1": 0}),
            {"boot0": 1, "boot1": 0},
        )
        self.assertEqual(
            self.client.request("info")["boot"], {"boot0": True, "boot1": False}
        )
        self.assertEqual(self.client.request("reset.pulse", {"ms": 50}), {"ms": 50})
        result = self.client.request(
            "measure.read", {"channel": "target", "duration_ms": 10, "interval_ms": 10}
        )
        self.assertEqual(result["start_ms"], 50)
        with self.assertRaises(UdbError) as caught:
            self.client.request("reset.pulse", {"ms": 0})
        self.assertEqual(caught.exception.code, "E_RANGE")


if __name__ == "__main__":
    unittest.main()
