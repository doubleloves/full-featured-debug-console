"""Framing, JSON parsing, id handling, error shaping, info and events."""

import unittest

from udbtest import UdbTestCase

REQUIRED_CAPABILITIES = {
    "info",
    "power.target.set",
    "power.target.on",
    "power.target.off",
    "power.target.cycle",
    "power.ext.on",
    "power.ext.off",
    "power.ext.cycle",
    "power.ext.range.set",
    "measure.read",
    "gpio.config",
    "gpio.write",
    "gpio.read",
    "telemetry.start",
    "telemetry.stop",
    "boot.set",
    "reset.pulse",
    "buzzer.beep",
    "selftest",
    "fault.clear",
}


class InfoAndResponseTests(UdbTestCase):
    def test_info_defaults_and_capabilities(self):
        reply = self.c.request("info")
        self.assertEqual(reply.raw["id"], 1)
        self.assertEqual(reply.events, [])
        result = self.ok(reply)

        self.assertEqual(result["fw"], "0.1.0")
        self.assertEqual(result["protocol"], "UDB-CTL/1")
        self.assertEqual(result["hw"], "UDB-1")
        self.assertEqual(result["serial"], "UDB1-MOCK")
        self.assertEqual(result["source"], "off")
        self.assertEqual(result["target"], {"mv": 3300, "ilim_ma": 2000, "on": False})
        self.assertEqual(result["ext"], {"on": False, "range_mode": "auto", "range": "high"})
        self.assertEqual(
            result["telemetry"], {"active": False, "interval_ms": 0, "channels": []}
        )
        self.assertTrue(REQUIRED_CAPABILITIES.issubset(set(result["capabilities"])))
        self.assertEqual(len(result["capabilities"]), len(set(result["capabilities"])))

    def test_ids_are_echoed_and_success_has_no_error(self):
        for expected_id in (1, 2, 3):
            reply = self.c.request("info")
            self.assertEqual(reply.raw["id"], expected_id)
            self.assertTrue(reply.ok)
            self.assertNotIn("error", reply.raw)
            self.assertIn("result", reply.raw)

    def test_error_response_shape_unknown_command(self):
        reply = self.c.request("does.not.exist")
        self.assertTrue(reply.ok is False)
        self.assertEqual(reply.raw["id"], 1)
        self.err(reply, "E_UNKNOWN")
        self.assertEqual(set(reply.raw), {"id", "ok", "error"})
        self.assertEqual(set(reply.error), {"code", "message"})

    def test_unknown_fields_are_ignored(self):
        # Hosts and firmware must both tolerate additive fields. Unknown fields
        # in args may contain arbitrary nested JSON types.
        reply = self.c.request(
            "info", {"future": {"nested": [1, True, None, 1.25, {"x": "y"}]}}
        )
        self.ok(reply)
        reply = self.c.request_raw(
            '{"id":7,"cmd":"info","future":1,"args":{"future":[1,2,3]}}'
        )
        self.assertEqual(reply.raw["id"], 7)
        self.ok(reply)

    def test_status_and_error_codes_for_valid_id(self):
        reply = self.c.request_raw('{"id":77}')
        self.err(reply, "E_ARG")
        self.assertEqual(reply.raw["id"], 77)

        reply = self.c.request_raw('{"id":78,"cmd":123}')
        self.err(reply, "E_ARG")
        self.assertEqual(reply.raw["id"], 78)

        reply = self.c.request_raw('{"id":79,"cmd":""}')
        self.err(reply, "E_ARG")
        self.assertEqual(reply.raw["id"], 79)

        reply = self.c.request_raw('{"id":80,"cmd":null}')
        self.err(reply, "E_ARG")
        self.assertEqual(reply.raw["id"], 80)

        for args_json in ("[]", "null", '"x"', "1", "true"):
            reply = self.c.request_raw('{"id":81,"cmd":"info","args":%s}' % args_json)
            self.err(reply, "E_ARG")
            self.assertEqual(reply.raw["id"], 81)

    def test_commands_without_required_args_fail_cleanly(self):
        reply = self.c.request("power.target.set")
        self.err(reply, "E_ARG")
        reply = self.c.request("power.target.set", {})
        self.err(reply, "E_ARG")
        reply = self.c.request("measure.read")
        self.err(reply, "E_ARG")
        reply = self.c.request("gpio.config")
        self.err(reply, "E_ARG")
        reply = self.c.request("telemetry.start")
        self.err(reply, "E_ARG")


class JsonParsingTests(UdbTestCase):
    def assert_raw_error(self, raw, code="E_ARG", expected_id=0):
        reply = self.c.request_raw(raw)
        self.err(reply, code)
        self.assertEqual(reply.raw.get("id"), expected_id, reply.raw)
        return reply

    def test_malformed_json_rejected_without_killing_stream(self):
        malformed = [
            "not json",
            "{",
            "}",
            '{"id":1,"cmd":"info",}',
            '{"id":1,"cmd":"info"}{"id":2,"cmd":"info"}',
            "{'id':1,'cmd':'info'}",
            '{"id":1,"cmd":"info","args":{"x":NaN}}',
            '{"id":1,"cmd":"info","args":{"x":Infinity}}',
            '{"id":1,"cmd":"info","args":{"x":01}}',
            '{"id":1,"cmd":"info","args":{"x":+1}}',
            '{"id":1,"cmd":"info","args":{"x":.5}}',
            '{"id":1,"cmd":"info","args":{"x":1.}}',
            '{"id":1,"cmd":"info","args":{"x":1e}}',
            '{"id":1,"cmd":"info","args":{"x":"line\tbreak"}}',
            '{"id":1,"cmd":"info","args":{"x":"bad \\q escape"}}',
            '{"id":1,"cmd":"info","args":{"x":"unterminated}}',
            '{"id":1,"cmd":"info","args":{"x":tru}}',
            '{"id":1,"cmd":"info"} trailing',
        ]
        for raw in malformed:
            with self.subTest(raw=raw):
                self.assert_raw_error(raw)
                # Every malformed line must leave the parser usable.
                reply = self.c.request("info")
                self.ok(reply)

    def test_non_object_root_rejected(self):
        for raw in ("[]", "null", "1", '"info"', "true", "[{\"id\":1,\"cmd\":\"info\"}]"):
            with self.subTest(raw=raw):
                self.assert_raw_error(raw)

    def test_id_validation(self):
        invalid = [
            '{"cmd":"info"}',
            '{"id":0,"cmd":"info"}',
            '{"id":-1,"cmd":"info"}',
            '{"id":4294967296,"cmd":"info"}',
            '{"id":"1","cmd":"info"}',
            '{"id":1.5,"cmd":"info"}',
            '{"id":true,"cmd":"info"}',
            '{"id":null,"cmd":"info"}',
            '{"id":[1],"cmd":"info"}',
        ]
        for raw in invalid:
            with self.subTest(raw=raw):
                self.assert_raw_error(raw)

        # Boundary ids are accepted and echoed exactly.
        reply = self.c.request_raw('{"id":4294967295,"cmd":"info"}')
        self.assertEqual(reply.raw["id"], 4294967295)
        self.ok(reply)
        reply = self.c.request_raw('{"id":1,"cmd":"info"}')
        self.assertEqual(reply.raw["id"], 1)
        self.ok(reply)

    def test_blank_lines_and_whitespace(self):
        self.c.send_raw("")
        self.c.send_raw("   \t  ")
        self.c.send_raw("\t")
        reply = self.c.request_raw('{"id":500,"cmd":"info"}')
        self.assertEqual(reply.raw["id"], 500)
        self.ok(reply)
        self.assertEqual(reply.events, [])
        # No stray error response was queued ahead of the info response.
        nxt = self.c.request("info")
        self.assertEqual(nxt.id, 1)
        self.ok(nxt)

    def test_crlf_and_surrounding_whitespace(self):
        self.c.send_raw('{"id":501,"cmd":"info"}\r')
        reply = self.c.read_object()
        self.assertEqual(reply["id"], 501)
        self.assertTrue(reply["ok"])

        reply = self.c.request_raw('  {"id": 502, "cmd": "info"}  ')
        self.assertEqual(reply.raw["id"], 502)
        self.ok(reply)

    def test_unicode_escapes_in_strings(self):
        # \u0066 = "f": the command is decoded before dispatch.
        reply = self.c.request_raw('{"id":503,"cmd":"in\\u0066o"}')
        self.assertEqual(reply.raw["id"], 503)
        self.ok(reply)

        # Escaped channel name must be decoded for measure.read.
        reply = self.c.request_raw(
            '{"id":504,"cmd":"measure.read","args":{"channel":"targe\\u0074",'
            '"duration_ms":10}}'
        )
        self.ok(reply)
        self.assertEqual(reply.result["channel"], "target")

        # Unknown escapes and lone surrogates are invalid JSON.
        self.assert_raw_error(
            '{"id":505,"cmd":"info","args":{"x":"\\uD83D"}}'
        )
        self.assert_raw_error(
            '{"id":506,"cmd":"info","args":{"x":"\\uZZZZ"}}'
        )
        # A surrogate pair is valid and decodes to one code point.
        reply = self.c.request_raw(
            '{"id":507,"cmd":"info","args":{"x":"\\uD83D\\uDE00"}}'
        )
        self.ok(reply)
        # Raw U+0000 is rejected because stored strings are C strings.
        self.assert_raw_error('{"id":508,"cmd":"info","args":{"x":"\\u0000"}}')

    def test_line_too_long_rejected_and_stream_recovers(self):
        raw = '{"id":504,"cmd":"info","pad":"' + ("x" * 1100) + '"}'
        reply = self.assert_raw_error(raw)
        self.assertIn("too long", reply.error["message"])
        self.ok(self.c.request("info"))

    def test_parser_resource_limits_are_errors_not_crashes(self):
        deep = "[" * 12 + "1" + "]" * 12
        self.assert_raw_error('{"id":1,"cmd":"info","args":{"x":%s}}' % deep)
        self.ok(self.c.request("info"))

        many_nodes = ",".join(["0"] * 60)
        self.assert_raw_error('{"id":1,"cmd":"info","args":{"x":[%s]}}' % many_nodes)
        self.ok(self.c.request("info"))

        long_string = "a" * 500
        self.assert_raw_error('{"id":1,"cmd":"info","args":{"x":"%s"}}' % long_string)
        self.ok(self.c.request("info"))

    def test_oversized_integer_is_invalid_json(self):
        self.assert_raw_error('{"id":1,"cmd":"info","args":{"x":99999999999999999999999999}}')
        self.ok(self.c.request("info"))


class EventTests(UdbTestCase):
    def test_power_state_event_shape_on_source_change(self):
        reply = self.set_source("int")
        self.ok(reply)
        self.assertEqual(len(reply.events), 1, reply.events)
        event = reply.events[0]
        self.assertEqual(event["event"], "power.state")
        self.assertIsInstance(event["ts_ms"], int)
        self.assertNotIsInstance(event["ts_ms"], bool)
        data = event["data"]
        self.assertEqual(data["source"], "int")
        self.assertIs(data["target_on"], False)
        self.assertIs(data["ext_on"], False)
        self.assertEqual(data["target_mv"], 3300)
        self.assertEqual(data["target_ilim_ma"], 2000)
        self.assertEqual(data["ext_range_mode"], "auto")
        self.assertEqual(data["ext_range"], "high")

        # No state change => info emits no extra events.
        reply = self.c.request("info")
        self.ok(reply)
        self.assertEqual(reply.events, [])

    def test_event_json_objects_have_no_unknown_top_level_keys(self):
        reply = self.set_source("ext")
        self.ok(reply)
        for event in reply.events:
            self.assertIn("event", event)
            self.assertIn("ts_ms", event)
            self.assertIn("data", event)
            self.assertEqual(set(event), {"event", "ts_ms", "data"})
            self.assertIsInstance(event["data"], dict)


if __name__ == "__main__":
    unittest.main()
