"""Shared unittest helpers for the UDB-CTL host tests."""

import unittest

from udbctl_client import UdbClient


def events_named(events, name):
    return [event for event in events if event.get("event") == name]


class UdbTestCase(unittest.TestCase):
    """One fresh harness process per test keeps virtual time deterministic."""

    def setUp(self):
        self.c = UdbClient()

    def tearDown(self):
        returncode, stderr = self.c.close()
        self.assertEqual(
            returncode, 0, "host harness exited with %r (stderr=%r)" % (returncode, stderr)
        )
        self.assertEqual(stderr, "", "host harness wrote to stderr: %r" % (stderr,))

    # -- assertion helpers -------------------------------------------------

    def ok(self, reply):
        self.assertIsInstance(reply.raw, dict)
        self.assertTrue(reply.ok, "expected success, got %r" % (reply.raw,))
        self.assertNotIn("error", reply.raw)
        self.assertIn("result", reply.raw)
        return reply.result

    def err(self, reply, code):
        self.assertFalse(reply.ok, "expected failure, got %r" % (reply.raw,))
        self.assertIs(reply.raw.get("ok"), False)
        self.assertNotIn("result", reply.raw)
        self.assertIsInstance(reply.error, dict, "missing error object: %r" % (reply.raw,))
        self.assertEqual(reply.error.get("code"), code, "wrong error code: %r" % (reply.raw,))
        self.assertIsInstance(reply.error.get("message"), str, reply.raw)
        self.assertTrue(reply.error.get("message"), "error message must not be empty")
        return reply.error

    def info(self):
        return self.ok(self.c.request("info"))

    def power_events(self, events):
        return events_named(events, "power.state")

    def telemetry_events(self, events):
        return events_named(events, "telemetry.sample")

    # -- common setup helpers ---------------------------------------------

    def set_source(self, source):
        return self.c.control("@source %s" % source)

    def set_default_target(self):
        """SOURCE=INT and target configured to 3.3 V / 2000 mA (still OFF)."""
        self.ok(self.set_source("int"))
        return self.ok(self.c.request("power.target.set", {"mv": 3300, "ilim_ma": 2000}))
