"""Local UI key actions (tested through the host harness @uiaction control)."""

import unittest

from udbtest import UdbTestCase, events_named


class UiActionTests(UdbTestCase):
    def test_pwr_toggle_source_interlock_and_fault(self):
        reply = self.c.control("@uiaction pwr")
        self.assertFalse(self.info()["target"]["on"])
        self.assertEqual(reply.events, [])

        self.ok(self.set_source("int"))
        reply = self.c.control("@uiaction pwr")
        info = self.ok(reply)
        self.assertIs(info["target"]["on"], True)
        power = self.power_events(reply.events)
        self.assertEqual(len(power), 1)
        self.assertIs(power[0]["data"]["target_on"], True)

        reply = self.c.control("@uiaction pwr")
        info = self.ok(reply)
        self.assertIs(info["target"]["on"], False)
        power = self.power_events(reply.events)
        self.assertEqual(len(power), 1)
        self.assertIs(power[0]["data"]["target_on"], False)

        # A latched target fault rejects the UI power-on action.
        self.ok(self.c.request("power.target.set", {"mv": 3300, "ilim_ma": 1000}))
        self.ok(self.c.control("@load target 1500"))
        self.ok(self.c.control("@uiaction pwr"))
        self.c.control("@advance 100")
        self.assertTrue(self.info()["target"]["fault"]["latched"])
        reply = self.c.control("@uiaction pwr")
        self.assertFalse(self.info()["target"]["on"])
        self.assertEqual(reply.events, [])
        self.ok(self.c.request("fault.clear"))
        self.ok(self.c.control("@load target 120"))
        self.assertTrue(self.ok(self.c.control("@uiaction pwr"))["target"]["on"])

    def test_auto_toggle_range_mode_and_hal_failure(self):
        info = self.info()
        self.assertEqual(info["ext"]["range_mode"], "auto")
        reply = self.c.control("@uiaction auto")
        info = self.ok(reply)
        self.assertEqual(info["ext"]["range_mode"], "high")
        self.assertEqual(info["ext"]["range"], "high")
        power = self.power_events(reply.events)
        self.assertEqual(len(power), 1)

        reply = self.c.control("@uiaction auto")
        info = self.ok(reply)
        self.assertEqual(info["ext"]["range_mode"], "auto")
        self.assertEqual(len(self.power_events(reply.events)), 1)

        self.ok(self.c.control("@fail ext_range_set 1"))
        reply = self.c.control("@uiaction auto")
        self.assertEqual(self.ok(reply)["ext"]["range_mode"], "auto")
        self.ok(self.c.control("@fail ext_range_set 0"))

    def test_boot_toggle_and_failure(self):
        self.assertEqual(
            self.info()["boot"], {"boot0": False, "boot1": False}
        )
        reply = self.c.control("@uiaction boot")
        self.assertEqual(self.ok(reply)["boot"], {"boot0": True, "boot1": False})
        self.assertEqual(reply.events, [])
        self.ok(self.c.control("@uiaction boot"))
        self.assertEqual(
            self.info()["boot"], {"boot0": False, "boot1": False}
        )

        self.ok(self.c.control("@fail boot 1"))
        self.c.control("@uiaction boot")
        self.assertEqual(
            self.info()["boot"], {"boot0": False, "boot1": False}
        )
        self.ok(self.c.control("@fail boot 0"))

    def test_reset_pulse_advances_virtual_time(self):
        reply = self.c.control("@uiaction rst")
        self.assertEqual(reply.events, [])
        result = self.ok(
            self.c.request(
                "measure.read",
                {"channel": "pd", "duration_ms": 10, "interval_ms": 10},
            )
        )
        self.assertEqual(result["start_ms"], 20)


if __name__ == "__main__":
    unittest.main()
