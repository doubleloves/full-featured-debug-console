"""Firmware-harness interop for software overcurrent faults and fault.clear."""

from __future__ import annotations

import unittest

from udbctl.client import UdbClient
from udbctl.transport import SubprocessTransport

from tests.helpers import require_firmware_harness


class FirmwareFaultInteropTests(unittest.TestCase):
    def setUp(self) -> None:
        harness = require_firmware_harness(self)
        self.transport = SubprocessTransport([str(harness)])
        self.client = UdbClient(self.transport, default_timeout=10.0)
        self.client.start()
        self.addCleanup(self.client.close)

    def test_target_overcurrent_latch_events_clear_and_reenable(self) -> None:
        self.client.send_raw_line("@source int")
        self.client.request("info")
        self.client.request(
            "power.target.set", {"mv": 3300, "ilim_ma": 1000}
        )
        self.client.send_raw_line("@load target 1500")
        self.client.request("info")
        self.client.request("power.target.on")
        self.client.drain_events()

        self.client.send_raw_line("@advance 100")
        info = self.client.request("info")
        events = self.client.drain_events()
        faults = [event for event in events if event.get("event") == "fault"]
        self.assertEqual(len(faults), 1, events)
        self.assertEqual(
            faults[0]["data"],
            {"code": "E_OVERCURRENT", "channel": "target", "latched": True},
        )
        self.assertEqual(
            info["target"],
            {
                "mv": 3300,
                "ilim_ma": 1000,
                "on": False,
                "fault": {"code": "E_OVERCURRENT", "latched": True},
            },
        )
        self.assertIn("fault.clear", info["capabilities"])
        self.assertEqual(
            self.client.request("fault.clear"), {"cleared": True, "faults": []}
        )
        self.assertNotIn("fault", self.client.request("info")["target"])

        self.client.send_raw_line("@load target 120")
        self.client.request("info")
        self.assertIs(self.client.request("power.target.on")["on"], True)


if __name__ == "__main__":
    unittest.main()
