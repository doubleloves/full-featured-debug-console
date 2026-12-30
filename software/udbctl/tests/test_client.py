"""Tests for the host JSONL client, event buffering and transports."""

from __future__ import annotations

import json
import os
import tempfile
import threading
import time
import unittest
from collections import deque

from udbctl.client import UdbClient, UdbError
from udbctl.protocol import encode_message
from udbctl.transport import (
    SerialTransport,
    SubprocessTransport,
    Transport,
    TransportError,
    simulator_transport,
)


class ScriptedTransport(Transport):
    """In-memory transport preloaded with server-to-host lines."""

    def __init__(self, lines: list[str] | None = None, *, eof_after: bool = True):
        self._lines = deque(lines or [])
        self._eof_after = eof_after
        self._event = threading.Event()
        self.sent: list[str] = []
        self.opened = False
        self.closed = False

    def open(self) -> None:
        self.opened = True

    def send_line(self, line: str) -> None:
        self.sent.append(line)

    def readline(self) -> str | None:
        while True:
            if self._lines:
                return self._lines.popleft()
            if self.closed or self._eof_after:
                return None
            self._event.wait(0.02)

    def close(self) -> None:
        self.closed = True
        self._event.set()


class BlockingTransport(Transport):
    """Transport that accepts writes but never produces output or EOF."""

    def __init__(self) -> None:
        self._closed = threading.Event()
        self.opened = False
        self.closed = False
        self.sent: list[str] = []

    def open(self) -> None:
        self.opened = True

    def send_line(self, line: str) -> None:
        self.sent.append(line)

    def readline(self) -> str | None:
        self._closed.wait()
        return None

    def close(self) -> None:
        self.closed = True
        self._closed.set()


class ClientProtocolTests(unittest.TestCase):
    def test_request_response_and_event_buffering(self) -> None:
        transport = ScriptedTransport(
            [
                encode_message(
                    {
                        "event": "power.state",
                        "ts_ms": 10,
                        "data": {"source": "int", "target_on": True},
                    }
                ),
                '{"event":"future.event","ts_ms":11,"data":{"x":1}}',
                '{"id":1,"ok":true,"result":{"a":1},"future_field":true}',
                "not-json",
                '{"weird":true}',
            ]
        )
        client = UdbClient(transport)
        with client:
            self.assertTrue(transport.opened)
            result = client.request("info")
            self.assertEqual(result, {"a": 1})
            self.assertEqual(len(transport.sent), 1)
            sent = json.loads(transport.sent[0])
            self.assertEqual(sent, {"id": 1, "cmd": "info"})
            self.assertEqual(client.bad_lines, 2)
            events = client.drain_events()
            self.assertEqual([e["event"] for e in events], ["power.state", "future.event"])
            self.assertEqual(events[1]["data"], {"x": 1})
            self.assertEqual(client.drain_events(), [])
            self.assertIsNone(client.poll_event(0.01))
        self.assertTrue(transport.closed)
        self.assertTrue(client.closed)

    def test_error_envelope_becomes_udb_error(self) -> None:
        transport = ScriptedTransport(
            [
                '{"id":1,"ok":false,"error":{"code":"E_STATE","message":"nope"}}',
                '{"id":2,"ok":true,"result":{"ok":1}}',
            ]
        )
        client = UdbClient(transport)
        with client:
            with self.assertRaises(UdbError) as caught:
                client.call("power.target.on")
            error = caught.exception
            self.assertEqual(error.code, "E_STATE")
            self.assertEqual(error.message, "nope")
            self.assertEqual(error.request_id, 1)
            self.assertEqual(
                error.response,
                {
                    "id": 1,
                    "ok": False,
                    "error": {"code": "E_STATE", "message": "nope"},
                },
            )
            self.assertEqual(client.request("info"), {"ok": 1})
        self.assertEqual([json.loads(line)["id"] for line in transport.sent], [1, 2])

    def test_explicit_request_id_is_respected(self) -> None:
        transport = ScriptedTransport(
            [
                '{"id":42,"ok":true,"result":{"which":42}}',
                '{"id":43,"ok":true,"result":{"which":43}}',
            ]
        )
        with UdbClient(transport) as client:
            response = client.call("info", request_id=42)
            self.assertEqual(response["result"], {"which": 42})
            # Auto ids continue after the explicit one.
            self.assertEqual(client.request("info"), {"which": 43})
        self.assertEqual(
            [(json.loads(line)["id"], json.loads(line)["cmd"]) for line in transport.sent],
            [(42, "info"), (43, "info")],
        )

    def test_invalid_explicit_request_id_rejected_locally(self) -> None:
        transport = ScriptedTransport([])
        with UdbClient(transport) as client:
            for bad in (0, -1, 2**32, True, "1"):
                with self.subTest(bad=bad):
                    with self.assertRaises(ValueError):
                        client.call("info", request_id=bad)  # type: ignore[arg-type]
        self.assertEqual(transport.sent, [])

    def test_send_raw_line_for_harness_controls(self) -> None:
        transport = ScriptedTransport(
            ['{"id":1,"ok":true,"result":{}}']
        )
        with UdbClient(transport) as client:
            client.send_raw_line("@source int")
            self.assertEqual(client.request("info"), {})
        self.assertEqual(transport.sent[0], "@source int")
        self.assertEqual(json.loads(transport.sent[1]), {"id": 1, "cmd": "info"})
        with self.assertRaises(ValueError):
            UdbClient(ScriptedTransport([])).send_raw_line("two\nlines")

    def test_timeout_closes_connection(self) -> None:
        transport = BlockingTransport()
        client = UdbClient(transport, default_timeout=0.2)
        client.start()
        started = time.monotonic()
        with self.assertRaises(UdbError) as caught:
            client.call("info", timeout=0.05)
        elapsed = time.monotonic() - started
        self.assertEqual(caught.exception.code, "E_TIMEOUT")
        self.assertIsNone(caught.exception.response)
        self.assertLess(elapsed, 1.0)
        self.assertTrue(transport.closed)
        self.assertTrue(client.closed)
        with self.assertRaises(UdbError) as second:
            client.call("info", timeout=0.05)
        self.assertEqual(second.exception.code, "E_IO")
        client.close()

    def test_eof_without_response_raises_io_error(self) -> None:
        transport = ScriptedTransport([])
        client = UdbClient(transport)
        client.start()
        try:
            with self.assertRaises(UdbError) as caught:
                client.call("info", timeout=1.0)
            self.assertEqual(caught.exception.code, "E_IO")
            self.assertIn("closed", caught.exception.message)
        finally:
            client.close()

    def test_invalid_local_arguments(self) -> None:
        transport = ScriptedTransport([])
        with UdbClient(transport) as client:
            with self.assertRaises(ValueError):
                client.call("", {})
            with self.assertRaises(ValueError):
                client.call("info", ["x"])  # type: ignore[arg-type]
            with self.assertRaises(ValueError):
                client.call("info", timeout=0)
        self.assertEqual(transport.sent, [])

    def test_context_manager_starts_and_closes(self) -> None:
        transport = ScriptedTransport(
            ['{"id":1,"ok":true,"result":{}}']
        )
        with UdbClient(transport) as client:
            self.assertTrue(transport.opened)
            self.assertEqual(client.request("info"), {})
        self.assertTrue(transport.closed)


class TransportTests(unittest.TestCase):
    def test_subprocess_spawn_failure(self) -> None:
        transport = SubprocessTransport(["/definitely/not/a/udbctl-binary"])
        with self.assertRaises(TransportError):
            transport.open()
        self.assertEqual(transport.describe().split(":", 1)[0], "subprocess")

    def test_serial_open_failure(self) -> None:
        transport = SerialTransport("/dev/definitely-not-a-udbctl-port")
        with self.assertRaises(TransportError):
            transport.open()
        self.assertIn("serial:", transport.describe())

    def test_simulator_env_prepends_package_path(self) -> None:
        from udbctl.transport import simulator_env

        env = simulator_env()
        self.assertIn("PYTHONPATH", env)
        self.assertTrue(env["PYTHONPATH"].split(os.pathsep)[0].endswith("udbctl"))
        self.assertNotEqual(env["PYTHONPATH"], os.environ.get("PYTHONPATH", ""))


class SubprocessIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.state_path = os.path.join(self._tmp.name, "sim.json")

    def test_full_round_trip_and_telemetry(self) -> None:
        transport = simulator_transport(
            source="int", state_file=self.state_path, fresh=True
        )
        with UdbClient(transport) as client:
            info = client.request("info")
            self.assertEqual(info["source"], "int")
            self.assertTrue(info["simulated"])

            set_result = client.request(
                "power.target.set", {"mv": 5000, "ilim_ma": 2600}
            )
            self.assertEqual(set_result, {"mv": 5000, "ilim_ma": 2600, "on": False})
            on_result = client.request("power.target.on")
            self.assertTrue(on_result["on"])

            measure = client.request(
                "measure.read",
                {"channel": "target", "duration_ms": 80, "interval_ms": 20},
            )
            # Firmware rule: ceil(80/20) = 4 samples at 0/20/40/60.
            self.assertEqual(measure["samples"], 4)
            self.assertEqual(measure["avg"], {"mv": 5000, "ma": 120, "mw": 600})
            # Real-time host: timestamps are monotonic and may overshoot duration
            # slightly due to OS sleep granularity; the sample count is canonical.
            self.assertGreaterEqual(measure["end_ms"] - measure["start_ms"], 80)
            self.assertLess(measure["end_ms"] - measure["start_ms"], 500)
            # Events produced by earlier requests are buffered, not lost.
            buffered = client.drain_events()
            state_events = [e for e in buffered if e["event"] == "power.state"]
            self.assertEqual([e["data"]["target_on"] for e in state_events], [False, True])

            # request "input" alias is mapped to wire-canonical "pd"
            start = client.request(
                "telemetry.start", {"channels": ["target", "input"], "interval_ms": 50}
            )
            self.assertEqual(start["channels"], ["target", "pd"])
            telemetry = []
            deadline = time.monotonic() + 1.0
            while len(telemetry) < 2 and time.monotonic() < deadline:
                event = client.poll_event(timeout=0.2)
                if event is not None and event.get("event") == "telemetry.sample":
                    telemetry.append(event)
            self.assertGreaterEqual(len(telemetry), 2)
            for event in telemetry:
                data = event["data"]
                self.assertEqual(set(data), {"target", "ext", "pd"})
                self.assertEqual(data["target"], {"mv": 5000, "ma": 120, "mw": 600})
                self.assertEqual(data["pd"], {"mv": 15000, "ma": 500, "mw": 7500})
                self.assertIsNone(data["ext"])
                self.assertNotIn("input", data)
            stop = client.request("telemetry.stop")
            self.assertFalse(stop["active"])

            with self.assertRaises(UdbError) as caught:
                client.request("no.such.command")
            self.assertEqual(caught.exception.code, "E_UNKNOWN")
            self.assertEqual(caught.exception.response["id"], caught.exception.request_id)
        self.assertTrue(os.path.exists(self.state_path))
        # Persisted: a new simulator on the same file starts with the state.
        restored = simulator_transport(state_file=self.state_path, fresh=False)
        with UdbClient(restored) as client:
            info = client.request("info")
            self.assertTrue(info["target"]["on"])
            self.assertEqual(info["target"]["mv"], 5000)
            self.assertFalse(info["telemetry"]["active"])
            self.assertFalse(client.request("power.target.off")["on"])

    def test_source_gating_error_envelope(self) -> None:
        transport = simulator_transport(
            source="off", state_file=self.state_path, fresh=True
        )
        with UdbClient(transport) as client:
            info = client.request("info")
            self.assertEqual(info["source"], "off")
            with self.assertRaises(UdbError) as caught:
                client.request("power.target.on")
            self.assertEqual(caught.exception.code, "E_STATE")
            self.assertEqual(caught.exception.response["error"]["code"], "E_STATE")
            self.assertFalse(client.request("info")["target"]["on"])

    def test_simulator_only_extension_via_sim_set(self) -> None:
        transport = simulator_transport(state_file=self.state_path, fresh=True)
        with UdbClient(transport) as client:
            config = client.request(
                "sim.set", {"source": "ext", "ext_load_ma": 15}
            )
            self.assertEqual(config["source"], "ext")
            self.assertTrue(client.request("power.ext.on")["on"])
            measure = client.request(
                "measure.read",
                {"channel": "ext", "duration_ms": 250, "interval_ms": 50},
            )
            self.assertEqual(measure["range"], "low")
            self.assertEqual(measure["range_switches"], 1)
            self.assertEqual(measure["avg"]["ma"], 15)
            self.assertIn("fault.clear", client.request("info")["capabilities"])


if __name__ == "__main__":
    unittest.main()
