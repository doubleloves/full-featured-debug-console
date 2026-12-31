"""Partial selftest: quick GPIO/expander probe and full monitor/buzzer probe."""

import unittest

from udbtest import UdbTestCase


class SelfTestTests(UdbTestCase):
    def test_quick_default_and_full_results(self):
        reply = self.c.request("selftest")
        result = self.ok(reply)
        self.assertEqual(
            result,
            {
                "scope": "quick",
                "ok": True,
                "source": "off",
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
        self.assertEqual(reply.events, [])

        self.assertEqual(
            self.ok(self.c.request("selftest", {"scope": "quick"})), result
        )
        info = self.info()
        self.assertIn("selftest", info["capabilities"])
        self.assertEqual(
            info["buzzer"], {"active": False, "hz": 0, "remaining_ms": 0}
        )

        reply = self.c.request("selftest", {"scope": "full"})
        result = self.ok(reply)
        self.assertEqual(result["scope"], "full")
        self.assertTrue(result["ok"])
        self.assertEqual(
            [item["name"] for item in result["items"]],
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
        items = {item["name"]: item for item in result["items"]}
        self.assertTrue(all(item["ok"] for item in result["items"]))
        self.assertEqual(
            {k: items["ina_pd"][k] for k in ("mv", "ma", "mw")},
            {"mv": 15000, "ma": 500, "mw": 7500},
        )
        for name in ("ina_target", "ina_ext_high", "ina_ext_low"):
            self.assertEqual(
                {k: items[name][k] for k in ("mv", "ma", "mw")},
                {"mv": 0, "ma": 0, "mw": 0},
            )

        # The full test's 20 ms diagnostic chirp advances virtual time, stops
        # itself, and leaves target/ext/buzzer state unchanged.
        self.assertEqual(
            self.info()["buzzer"],
            {"active": False, "hz": 0, "remaining_ms": 0},
        )
        reply = self.c.request(
            "measure.read", {"channel": "pd", "duration_ms": 10, "interval_ms": 10}
        )
        self.assertEqual(self.ok(reply)["start_ms"], 20)

    def test_source_and_vtref_are_reported(self):
        self.ok(self.set_source("int"))
        self.ok(self.c.request("boot.set", {"boot0": 1, "boot1": 0}))
        reply = self.c.request("selftest")
        result = self.ok(reply)
        self.assertEqual(result["source"], "int")
        self.assertIs(result["vtref"], False)
        self.ok(self.c.control("@vtref 1"))
        result = self.ok(self.c.request("selftest"))
        self.assertIs(result["vtref"], True)
        self.assertEqual(result["items"][0], {"name": "mcp23017", "ok": True})

    def test_key_and_in_c_masks(self):
        self.ok(self.c.control("@keys 21"))
        self.ok(self.c.control("@inc 10"))
        result = self.ok(self.c.request("selftest"))
        items = {item["name"]: item for item in result["items"]}
        self.assertEqual(
            items["keys"],
            {
                "name": "keys",
                "ok": True,
                "pressed_mask": 21,
                "in_c_mask": 10,
            },
        )
        self.assertTrue(result["ok"])

    def test_scope_validation(self):
        for args in (
            {"scope": "bogus"},
            {"scope": 1},
            {"scope": None},
            {"scope": True},
            {"scope": []},
        ):
            with self.subTest(args=args):
                reply = self.c.request("selftest", args)
                self.err(reply, "E_ARG")
                self.assertEqual(reply.events, [])
        # Unknown arguments are ignored.
        result = self.ok(self.c.request("selftest", {"future": {"x": 1}}))
        self.assertEqual(result["scope"], "quick")

    def test_failure_injection_marks_items_and_overall(self):
        self.ok(self.c.control("@fail gpio 1"))
        result = self.ok(self.c.request("selftest"))
        self.assertFalse(result["ok"])
        self.assertEqual(
            result["items"],
            [
                {"name": "mcp23017", "ok": False},
                {"name": "gpio_exp", "ok": False},
                {"name": "keys", "ok": True, "pressed_mask": 0, "in_c_mask": 0},
            ],
        )
        self.ok(self.c.control("@fail gpio 0"))
        self.assertTrue(self.ok(self.c.request("selftest"))["ok"])

        self.ok(self.c.control("@fail ui 1"))
        result = self.ok(self.c.request("selftest"))
        self.assertFalse(result["ok"])
        items = {item["name"]: item for item in result["items"]}
        self.assertEqual(items["keys"], {"name": "keys", "ok": False})
        self.assertTrue(items["mcp23017"]["ok"])
        self.assertTrue(items["gpio_exp"]["ok"])
        self.ok(self.c.control("@fail ui 0"))

        self.ok(self.c.control("@fail measure 1"))
        result = self.ok(self.c.request("selftest", {"scope": "full"}))
        self.assertFalse(result["ok"])
        items = {item["name"]: item for item in result["items"]}
        for name in ("mcp23017", "gpio_exp", "buzzer"):
            self.assertTrue(items[name]["ok"], name)
        for name in ("ina_pd", "ina_target", "ina_ext_high", "ina_ext_low"):
            self.assertEqual(items[name], {"name": name, "ok": False})
        self.ok(self.c.control("@fail measure 0"))

        self.ok(self.c.control("@fail buzzer 1"))
        result = self.ok(self.c.request("selftest", {"scope": "full"}))
        self.assertFalse(result["ok"])
        items = {item["name"]: item for item in result["items"]}
        self.assertEqual(items["buzzer"], {"name": "buzzer", "ok": False})
        for name in ("ina_pd", "ina_target", "ina_ext_high", "ina_ext_low"):
            self.assertTrue(items[name]["ok"], name)
        self.assertEqual(
            self.info()["buzzer"],
            {"active": False, "hz": 0, "remaining_ms": 0},
        )
        self.ok(self.c.control("@fail buzzer 0"))
        self.assertTrue(self.ok(self.c.request("selftest", {"scope": "full"}))["ok"])


if __name__ == "__main__":
    unittest.main()
