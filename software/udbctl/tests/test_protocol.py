"""Tests for UDB-CTL envelope encoding, request validation and helpers."""

from __future__ import annotations

import json
import unittest

from udbctl.protocol import (
    DEVICE_ERROR_CODES,
    E_ARG,
    E_RANGE,
    E_STATE,
    MAX_REQUEST_ID,
    ProtocolError,
    encode_message,
    error_response,
    event_message,
    is_valid_request_id,
    mean_int,
    milliwatts,
    normalize_channel,
    normalize_channels,
    ok_response,
    parse_request_line,
    reject_unknown_keys,
    require_enum,
    require_int,
    require_str,
    validate_request,
)


class EnvelopeTests(unittest.TestCase):
    def test_encode_message_is_single_line_json(self) -> None:
        message = {
            "id": 1,
            "ok": True,
            "result": {"note": "line1\nline2", "unicode": "调试台", "quote": '"'},
        }
        encoded = encode_message(message)
        self.assertNotIn("\n", encoded)
        self.assertNotIn("\r", encoded)
        self.assertEqual(json.loads(encoded), message)
        # Compact separators, no trailing newline.
        self.assertTrue(encoded.startswith('{"id":1,"ok":true,'))
        self.assertFalse(encoded.endswith("\n"))

    def test_encode_rejects_non_mapping(self) -> None:
        with self.assertRaises(TypeError):
            encode_message(["not", "a", "frame"])  # type: ignore[arg-type]

    def test_ok_response_shape(self) -> None:
        response = ok_response(7, {"mv": 3300})
        self.assertEqual(response, {"id": 7, "ok": True, "result": {"mv": 3300}})
        self.assertNotIn("error", response)

    def test_error_response_shape(self) -> None:
        response = error_response(9, E_STATE, "not now")
        self.assertEqual(
            response,
            {"id": 9, "ok": False, "error": {"code": E_STATE, "message": "not now"}},
        )
        self.assertNotIn("result", response)
        # Uncorrelatable requests use id 0 (firmware convention).
        self.assertEqual(error_response(0, E_ARG, "bad")["id"], 0)

    def test_event_message_shape(self) -> None:
        event = event_message("telemetry.sample", 123.9, {"target": None})
        self.assertEqual(
            event,
            {"event": "telemetry.sample", "ts_ms": 123, "data": {"target": None}},
        )

    def test_documented_error_codes_present(self) -> None:
        for code in ("E_ARG", "E_RANGE", "E_STATE", "E_BUSY", "E_HW", "E_TIMEOUT", "E_SAFETY", "E_UNKNOWN"):
            self.assertIn(code, DEVICE_ERROR_CODES)


class RequestValidationTests(unittest.TestCase):
    def test_valid_request_minimal(self) -> None:
        parsed = parse_request_line('{"id":1,"cmd":"info"}')
        self.assertEqual(parsed, {"id": 1, "cmd": "info", "args": {}})

    def test_valid_request_args_and_unknown_fields_ignored(self) -> None:
        parsed = parse_request_line(
            '{"id":42,"cmd":"measure.read","args":{"channel":"target"},'
            '"future_field":true}'
        )
        self.assertEqual(parsed["id"], 42)
        self.assertEqual(parsed["args"], {"channel": "target"})
        self.assertNotIn("future_field", parsed)

    def test_args_null_is_rejected_like_firmware(self) -> None:
        with self.assertRaises(ProtocolError) as caught:
            validate_request({"id": 1, "cmd": "info", "args": None})
        self.assertEqual(caught.exception.code, E_ARG)
        self.assertEqual(caught.exception.request_id, 1)

    def test_id_boundaries(self) -> None:
        self.assertEqual(validate_request({"id": 1, "cmd": "info"})["id"], 1)
        self.assertEqual(
            validate_request({"id": MAX_REQUEST_ID, "cmd": "info"})["id"],
            MAX_REQUEST_ID,
        )
        self.assertTrue(is_valid_request_id(1))
        self.assertTrue(is_valid_request_id(MAX_REQUEST_ID))
        self.assertFalse(is_valid_request_id(0))
        self.assertFalse(is_valid_request_id(-1))
        self.assertFalse(is_valid_request_id(MAX_REQUEST_ID + 1))
        self.assertFalse(is_valid_request_id(True))
        self.assertFalse(is_valid_request_id(1.0))
        self.assertFalse(is_valid_request_id("1"))

    def test_missing_or_invalid_id_gives_id_zero(self) -> None:
        for payload in (
            {"cmd": "info"},
            {"id": 0, "cmd": "info"},
            {"id": True, "cmd": "info"},
            {"id": "1", "cmd": "info"},
            {"id": 1.5, "cmd": "info"},
            {"id": MAX_REQUEST_ID + 1, "cmd": "info"},
            {"id": None, "cmd": "info"},
            {"id": [1], "cmd": "info"},
        ):
            with self.subTest(payload=payload):
                with self.assertRaises(ProtocolError) as caught:
                    validate_request(payload)
                self.assertEqual(caught.exception.code, E_ARG)
                self.assertEqual(caught.exception.request_id, 0)

    def test_invalid_cmd_echoes_valid_id(self) -> None:
        for payload in (
            {"id": 7},
            {"id": 7, "cmd": ""},
            {"id": 7, "cmd": 123},
            {"id": 7, "cmd": None},
        ):
            with self.subTest(payload=payload):
                with self.assertRaises(ProtocolError) as caught:
                    validate_request(payload)
                self.assertEqual(caught.exception.code, E_ARG)
                self.assertEqual(caught.exception.request_id, 7)

    def test_args_must_be_object(self) -> None:
        with self.assertRaises(ProtocolError) as caught:
            validate_request({"id": 5, "cmd": "info", "args": [1, 2]})
        self.assertEqual(caught.exception.code, E_ARG)
        self.assertEqual(caught.exception.request_id, 5)

    def test_malformed_json(self) -> None:
        for line in ("{", "not json", '{"id":1,"cmd":}', "", "   ", '{"id":1,"cmd":"info"} trailing'):
            with self.subTest(line=line):
                with self.assertRaises(ProtocolError) as caught:
                    parse_request_line(line)
                self.assertEqual(caught.exception.code, E_ARG)
                self.assertEqual(caught.exception.request_id, 0)

    def test_nan_and_infinity_are_rejected(self) -> None:
        for line in (
            '{"id":1,"cmd":"info","args":{"x":NaN}}',
            '{"id":1,"cmd":"info","args":{"x":Infinity}}',
            '{"id":1,"cmd":"info","args":{"x":-Infinity}}',
        ):
            with self.subTest(line=line):
                with self.assertRaises(ProtocolError) as caught:
                    parse_request_line(line)
                self.assertEqual(caught.exception.code, E_ARG)
                self.assertEqual(caught.exception.request_id, 0)

    def test_non_object_json(self) -> None:
        for line in ("[]", '"info"', "123", "null", "true"):
            with self.subTest(line=line):
                with self.assertRaises(ProtocolError) as caught:
                    parse_request_line(line)
                self.assertEqual(caught.exception.code, E_ARG)
                self.assertEqual(caught.exception.request_id, 0)

    def test_whitespace_only_command_is_valid_json_then_unknown(self) -> None:
        # Firmware only rejects the empty string; "   " dispatches and yields
        # E_UNKNOWN from the command table.
        parsed = parse_request_line('{"id":1,"cmd":"   "}')
        self.assertEqual(parsed["cmd"], "   ")

    def test_line_length_limit_1024_bytes(self) -> None:
        base = '{"id":1,"cmd":"info"}'
        exact = base + " " * (1024 - len(base))
        self.assertEqual(len(exact.encode("utf-8")), 1024)
        self.assertEqual(parse_request_line(exact)["id"], 1)
        too_long = base + " " * (1025 - len(base))
        with self.assertRaises(ProtocolError) as caught:
            parse_request_line(too_long)
        self.assertEqual(caught.exception.code, E_ARG)
        self.assertEqual(caught.exception.request_id, 0)
        self.assertIn("too long", caught.exception.message)
        # Trailing CR/LF is not counted against the limit.
        self.assertEqual(parse_request_line(base + " " * (1024 - len(base)) + "\r\n")["id"], 1)
        # Multi-byte UTF-8 counts as bytes, not characters.
        unicode_pad = "é" * 510  # 1020 bytes + JSON overhead > 1024
        with self.assertRaises(ProtocolError):
            parse_request_line('{"id":1,"cmd":"info","x":"%s"}' % unicode_pad)

    def test_non_string_line(self) -> None:
        with self.assertRaises(ProtocolError) as caught:
            parse_request_line(b'{"id":1,"cmd":"info"}')  # type: ignore[arg-type]
        self.assertEqual(caught.exception.request_id, 0)


class ValidationHelperTests(unittest.TestCase):
    def test_require_int(self) -> None:
        self.assertEqual(require_int({"x": 5}, "x"), 5)
        self.assertEqual(require_int({}, "x", default=9), 9)
        with self.assertRaises(ProtocolError) as caught:
            require_int({}, "x")
        self.assertEqual(caught.exception.code, E_ARG)
        for bad in (True, False, 1.0, "1", None, [1]):
            with self.subTest(bad=bad):
                with self.assertRaises(ProtocolError) as caught:
                    require_int({"x": bad}, "x")
                self.assertEqual(caught.exception.code, E_ARG)
        with self.assertRaises(ProtocolError) as caught:
            require_int({"x": 4}, "x", minimum=5, maximum=10)
        self.assertEqual(caught.exception.code, E_RANGE)
        with self.assertRaises(ProtocolError) as caught:
            require_int({"x": 11}, "x", minimum=5, maximum=10)
        self.assertEqual(caught.exception.code, E_RANGE)
        self.assertEqual(require_int({"x": 5}, "x", minimum=5, maximum=10), 5)
        self.assertEqual(require_int({"x": 10}, "x", minimum=5, maximum=10), 10)

    def test_require_enum(self) -> None:
        self.assertEqual(require_enum({"m": "auto"}, "m", ("auto", "high")), "auto")
        with self.assertRaises(ProtocolError) as caught:
            require_enum({"m": "low"}, "m", ("auto", "high"))
        self.assertEqual(caught.exception.code, E_ARG)
        with self.assertRaises(ProtocolError):
            require_enum({}, "m", ("auto", "high"))
        self.assertEqual(require_enum({}, "m", ("auto", "high"), default="high"), "high")

    def test_require_str(self) -> None:
        self.assertEqual(require_str({"f": "a.csv"}, "f"), "a.csv")
        with self.assertRaises(ProtocolError):
            require_str({"f": ""}, "f")
        with self.assertRaises(ProtocolError):
            require_str({"f": 3}, "f")
        with self.assertRaises(ProtocolError):
            require_str({}, "f")

    def test_reject_unknown_keys(self) -> None:
        reject_unknown_keys({"a": 1, "b": 2}, ("a", "b", "c"))
        with self.assertRaises(ProtocolError) as caught:
            reject_unknown_keys({"a": 1, "oops": 2}, ("a",))
        self.assertEqual(caught.exception.code, E_ARG)
        self.assertIn("oops", caught.exception.message)

    def test_channel_normalization(self) -> None:
        self.assertEqual(normalize_channel("target"), "target")
        self.assertEqual(normalize_channel("ext"), "ext")
        self.assertEqual(normalize_channel("pd"), "pd")
        # The host accepts "input" as a local alias and maps it to wire "pd".
        self.assertEqual(normalize_channel("input"), "pd")
        for bad in ("bogus", "", 3, None, "TARGET", "PD"):
            with self.subTest(bad=bad):
                with self.assertRaises(ProtocolError):
                    normalize_channel(bad)

    def test_normalize_channels_firmware_rules(self) -> None:
        self.assertEqual(
            normalize_channels(["target", "ext", "pd"]), ["target", "ext", "pd"]
        )
        self.assertEqual(
            normalize_channels(["pd", "ext"]), ["pd", "ext"]
        )
        self.assertEqual(normalize_channels(["input"]), ["pd"])
        # Duplicates are rejected on the wire (firmware rule); the CLI removes
        # duplicates before sending, but this validator mirrors the device.
        for bad in (
            [],
            "target",
            None,
            ["target", "bogus"],
            [1],
            ["target", "target"],
            ["pd", "input"],  # same canonical channel
            ["target", "ext", "pd", "target"],  # more than 3 entries
            ["target", "ext", "pd", "pd"],
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ProtocolError):
                    normalize_channels(bad)


class UnitHelperTests(unittest.TestCase):
    def test_milliwatts(self) -> None:
        self.assertEqual(milliwatts(3300, 120), 396)
        self.assertEqual(milliwatts(15000, 600), 9000)
        self.assertEqual(milliwatts(12000, 15), 180)
        self.assertEqual(milliwatts(3300, 1), 3)  # 3.3 -> 3
        self.assertEqual(milliwatts(5000, 1), 5)  # 5.0 -> 5
        self.assertEqual(milliwatts(1500, 1), 2)  # 1.5 -> 2 (half up)
        self.assertEqual(milliwatts(0, 0), 0)

    def test_mean_int_rounds_half_up(self) -> None:
        self.assertEqual(mean_int([]), 0)
        self.assertEqual(mean_int([3300, 3300, 3300]), 3300)
        self.assertEqual(mean_int([1, 2]), 2)  # 1.5 -> 2
        self.assertEqual(mean_int([0, 1]), 1)  # 0.5 -> 1
        self.assertEqual(mean_int([1, 1, 2]), 1)  # 1.33 -> 1
        self.assertEqual(mean_int([1, 2, 2]), 2)  # 1.67 -> 2


if __name__ == "__main__":
    unittest.main()
