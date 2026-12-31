"""Partial selftest: simulator, CLI and firmware-harness interop tests."""

from __future__ import annotations

import unittest

from udbctl.client import UdbClient
from udbctl.transport import SubprocessTransport

from tests.helpers import (
    err,
    make_sim,
    ok,
    parse_jsonl,
    require_firmware_harness,
    run_cli,
)


class SimulatorSelftestTests(unittest.TestCase):
    def test_quick_default_and_full(self) -> None:
        sim, clock = make_sim()
        info = ok(sim, "info")
        self.assertIn("selftest", info["capabilities"])
        quick = ok(sim, "selftest")
        self.assertEqual(
            quick,
            {
                "scope": "quick",
                "ok": True,
                "source": "int",
                "vtref": False,
                "items": [
                    {"name": "mcp23017", "ok": True},
                    {"name": "gpio_exp", "ok": True},
                    {
                        "name": "keys",
                        "ok": True,
                        "pressed_mask": 0,
                        "in_c_mask": 0,
                    },
                ],
            },
        )
        self.assertEqual(clock.now_ms, 0.0)

        full = ok(sim, "selftest", {"scope": "full"})
        self.assertEqual(full["scope"], "full")
        self.assertTrue(full["ok"])
        self.assertEqual(full["source"], "int")
        self.assertIs(full["vtref"], False)
        self.assertEqual(
            [item["name"] for item in full["items"]],
            [
                "mcp23017",
                "gpio_exp",
                "keys",
                "ina_pd",
                "ina_target",
                "ina_ext_high",
                "ina_ext_low",
                "buzzer",
            ],
        )
        items = {item["name"]: item for item in full["items"]}
        self.assertEqual(
            {k: items["ina_pd"][k] for k in ("mv", "ma", "mw")},
            {"mv": 15000, "ma": 500, "mw": 7500},
        )
        for name in ("ina_target", "ina_ext_high", "ina_ext_low"):
            self.assertEqual(
                {k: items[name][k] for k in ("mv", "ma", "mw")},
                {"mv": 0, "ma": 0, "mw": 0},
            )
        self.assertEqual(items["buzzer"], {"name": "buzzer", "ok": True})
        # The diagnostic chirp advances the simulator clock and leaves the
        # buzzer off afterwards.
        self.assertEqual(clock.now_ms, 20.0)
        self.assertEqual(
            ok(sim, "info")["buzzer"],
            {"active": False, "hz": 0, "remaining_ms": 0},
        )

    def test_scope_validation_vtref_and_measurements(self) -> None:
        sim, _ = make_sim(external_vtref_mv=3300)
        self.assertIs(ok(sim, "selftest")["vtref"], True)
        for scope in ("bogus", 1, None, True):
            with self.subTest(scope=scope):
                self.assertEqual(
                    err(sim, "selftest", {"scope": scope})["error"]["code"], "E_ARG"
                )
        self.assertEqual(
            ok(sim, "selftest", {"future": {"x": 1}})["scope"], "quick"
        )

        # Outputs ON: target and both ext-range readings are reported.
        sim2, _ = make_sim()
        ok(sim2, "power.target.set", {"mv": 3300, "ilim_ma": 2000})
        ok(sim2, "power.target.on")
        full = ok(sim2, "selftest", {"scope": "full"})
        items = {item["name"]: item for item in full["items"]}
        self.assertEqual(
            {k: items["ina_target"][k] for k in ("mv", "ma", "mw")},
            {"mv": 3300, "ma": 120, "mw": 396},
        )
        sim3, _ = make_sim(source="ext")
        ok(sim3, "power.ext.on")
        ext_full = ok(sim3, "selftest", {"scope": "full"})
        self.assertTrue(ext_full["ok"])
        ext_items = {item["name"]: item for item in ext_full["items"]}
        self.assertEqual(
            {k: ext_items["ina_ext_high"][k] for k in ("mv", "ma", "mw")},
            {"mv": 5000, "ma": 100, "mw": 500},
        )
        self.assertEqual(
            {k: ext_items["ina_ext_low"][k] for k in ("mv", "ma", "mw")},
            {"mv": 5000, "ma": 50, "mw": 250},
        )


class CliSelftestTests(unittest.TestCase):
    def test_human_json_and_help(self) -> None:
        result = run_cli("selftest", "--sim-fresh")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("selftest quick: PASS", result.stdout)
        self.assertIn("ok mcp23017", result.stdout)
        self.assertIn("ok gpio_exp", result.stdout)
        self.assertIn("ok keys | pressed_mask=0 in_c_mask=0", result.stdout)

        result = run_cli("selftest", "--scope", "full", "--sim-fresh")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("selftest full: PASS", result.stdout)
        self.assertIn("ok ina_pd | 15000 mV | 500 mA | 7500 mW", result.stdout)
        self.assertIn("ok buzzer", result.stdout)

        result = run_cli("selftest", "--scope", "quick", "--json", "--sim-fresh")
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = next(frame for frame in parse_jsonl(result.stdout) if frame.get("ok"))
        self.assertEqual(payload["result"]["scope"], "quick")
        self.assertEqual(payload["result"]["items"][0]["name"], "mcp23017")

        result = run_cli("--help")
        self.assertEqual(result.returncode, 0)
        self.assertIn("selftest", result.stdout)
        result = run_cli("selftest", "--help")
        self.assertEqual(result.returncode, 0)
        self.assertIn("--scope", result.stdout)


class FirmwareSelftestInteropTests(unittest.TestCase):
    def setUp(self) -> None:
        harness = require_firmware_harness(self)
        self.transport = SubprocessTransport([str(harness)])
        self.client = UdbClient(self.transport, default_timeout=10.0)
        self.client.start()
        self.addCleanup(self.client.close)

    def test_quick_full_and_post_full_clock(self) -> None:
        info = self.client.request("info")
        self.assertIn("selftest", info["capabilities"])
        quick = self.client.request("selftest")
        self.assertEqual(quick["scope"], "quick")
        self.assertTrue(quick["ok"])
        self.assertEqual(
            [item["name"] for item in quick["items"]],
            ["mcp23017", "gpio_exp", "keys"],
        )

        full = self.client.request("selftest", {"scope": "full"})
        self.assertEqual(full["scope"], "full")
        self.assertTrue(full["ok"])
        self.assertEqual(len(full["items"]), 8)
        items = {item["name"]: item for item in full["items"]}
        self.assertEqual(
            {k: items["ina_pd"][k] for k in ("mv", "ma", "mw")},
            {"mv": 15000, "ma": 500, "mw": 7500},
        )
        self.assertEqual(items["buzzer"], {"name": "buzzer", "ok": True})
        self.assertEqual(
            self.client.request("info")["buzzer"],
            {"active": False, "hz": 0, "remaining_ms": 0},
        )
        result = self.client.request(
            "measure.read", {"channel": "pd", "duration_ms": 10, "interval_ms": 10}
        )
        self.assertEqual(result["start_ms"], 20)

        self.client.send_raw_line("@keys 21")
        self.client.send_raw_line("@inc 10")
        quick = self.client.request("selftest")
        keys = next(item for item in quick["items"] if item["name"] == "keys")
        self.assertEqual(
            keys,
            {
                "name": "keys",
                "ok": True,
                "pressed_mask": 21,
                "in_c_mask": 10,
            },
        )

    def test_scope_errors(self) -> None:
        from udbctl.client import UdbError

        with self.assertRaises(UdbError) as caught:
            self.client.request("selftest", {"scope": "bogus"})
        self.assertEqual(caught.exception.code, "E_ARG")


if __name__ == "__main__":
    unittest.main()
