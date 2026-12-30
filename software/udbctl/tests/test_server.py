"""Tests for the JSONL stdin/stdout server loop."""

from __future__ import annotations

import io
import json
import time
import unittest

from udbctl.server import JsonlServer, serve
from udbctl.simulator import Simulator

from tests.helpers import make_sim


def run_server(simulator, lines: list[str]):
    input_stream = io.StringIO("\n".join(lines) + ("\n" if lines else ""))
    output_stream = io.StringIO()
    server = JsonlServer(simulator, in_stream=input_stream, out_stream=output_stream)
    code = server.run()
    text = output_stream.getvalue()
    frames = [json.loads(line) for line in text.splitlines() if line.strip()]
    return code, frames, text


class SnapshotServerTests(unittest.TestCase):
    def test_documented_session_and_framing(self) -> None:
        sim, _ = make_sim()
        code, frames, text = run_server(
            sim,
            [
                '{"id":1,"cmd":"info"}',
                "",
                '{"id":2,"cmd":"power.target.set","args":{"mv":5000,"ilim_ma":2500}}',
                '{"id":3,"cmd":"power.target.on"}',
                '{"id":4,"cmd":"measure.read","args":{"channel":"target","duration_ms":100,"interval_ms":50}}',
                '{"id":5,"cmd":"info"}',
                '{"id":6,"cmd":"nope"}',
                "not json at all",
                '{"cmd":"info"}',
                "   ",
                '{"id":7,"cmd":"power.target.off"}',
            ],
        )
        self.assertEqual(code, 0)
        self.assertTrue(text.endswith("\n"))
        self.assertEqual(len(frames), len(text.splitlines()))
        self.assertTrue(all(isinstance(frame, dict) for frame in frames))

        id_frames = [frame for frame in frames if "id" in frame]
        self.assertEqual([f["id"] for f in id_frames], [1, 2, 3, 4, 5, 6, 0, 0, 7])
        by_id = {f["id"]: f for f in id_frames if f["id"] is not None}
        for request_id in (1, 2, 3, 4, 5, 7):
            self.assertTrue(by_id[request_id]["ok"], by_id[request_id])
        # 100 ms / 50 ms -> firmware rule: 2 samples at 0/50, ending at 100.
        self.assertEqual(by_id[4]["result"]["samples"], 2)
        self.assertEqual(by_id[4]["result"]["avg"], {"mv": 5000, "ma": 120, "mw": 600})
        self.assertEqual(by_id[4]["result"]["start_ms"], 0)
        self.assertEqual(by_id[4]["result"]["end_ms"], 100)
        self.assertTrue(by_id[5]["result"]["target"]["on"])
        self.assertEqual(by_id[5]["result"]["target"]["mv"], 5000)
        self.assertFalse(by_id[7]["result"]["on"])
        # Unknown command: id echoed, E_UNKNOWN.
        self.assertEqual(
            by_id[6]["error"]["code"], "E_UNKNOWN"
        )
        self.assertNotIn("result", by_id[6])
        # Correlatable JSON error vs uncorrelatable envelope/id errors.
        self.assertEqual(id_frames[6]["error"]["code"], "E_ARG")
        self.assertEqual(id_frames[7]["error"]["code"], "E_ARG")
        self.assertEqual(id_frames[7]["id"], 0)

        events = [frame for frame in frames if "event" in frame]
        self.assertEqual([e["event"] for e in events], ["power.state"] * 3)
        self.assertEqual(
            [e["data"]["target_on"] for e in events], [False, True, False]
        )
        # Responses precede the events they caused; ids stay matched.
        self.assertEqual(frames[0]["id"], 1)
        self.assertEqual(frames[1]["id"], 2)
        self.assertEqual(frames[2]["event"], "power.state")
        self.assertEqual(frames[-1]["event"], "power.state")

    def test_bad_requests_do_not_kill_the_server(self) -> None:
        sim, _ = make_sim()
        code, frames, _ = run_server(
            sim,
            [
                "[]",
                '"just a string"',
                '{"id":1,"cmd":""}',
                '{"id":2,"cmd":7}',
                '{"id":3,"cmd":"measure.read","args":[]}',
                '{"id":4,"cmd":"info"}',
            ],
        )
        self.assertEqual(code, 0)
        responses = [f for f in frames if "id" in f and "ok" in f]
        self.assertEqual([r["id"] for r in responses], [0, 0, 1, 2, 3, 4])
        self.assertTrue(all(not r["ok"] for r in responses[:-1]))
        self.assertTrue(all(r["error"]["code"] == "E_ARG" for r in responses[:-1]))
        self.assertTrue(responses[-1]["ok"])

    def test_line_too_long_is_e_arg_id_zero_and_stream_recovers(self) -> None:
        sim, _ = make_sim()
        long_line = '{"id":9,"cmd":"info","pad":"' + ("x" * 1100) + '"}'
        code, frames, _ = run_server(
            sim, [long_line, '{"id":10,"cmd":"info"}']
        )
        self.assertEqual(code, 0)
        responses = [f for f in frames if "id" in f and "ok" in f]
        self.assertEqual([r["id"] for r in responses], [0, 10])
        self.assertEqual(responses[0]["error"]["code"], "E_ARG")
        self.assertIn("too long", responses[0]["error"]["message"])
        self.assertTrue(responses[1]["ok"])

    def test_telemetry_start_and_stop_round_trip_without_elapsed_time(self) -> None:
        sim, _ = make_sim()
        code, frames, _ = run_server(
            sim,
            [
                '{"id":1,"cmd":"telemetry.start","args":{"channels":["target"],"interval_ms":50}}',
                '{"id":2,"cmd":"telemetry.stop"}',
                '{"id":3,"cmd":"info"}',
            ],
        )
        self.assertEqual(code, 0)
        responses = [f for f in frames if "id" in f]
        self.assertEqual([r["id"] for r in responses], [1, 2, 3])
        self.assertTrue(responses[0]["result"]["active"])
        self.assertFalse(responses[1]["result"]["active"])
        self.assertFalse(responses[2]["result"]["telemetry"]["active"])
        # Fake clock never advanced, so no samples were due.
        self.assertEqual([f for f in frames if "event" in f], [])

    def test_serve_wrapper_returns_zero(self) -> None:
        sim, _ = make_sim()
        input_stream = io.StringIO('{"id":1,"cmd":"info"}\n')
        output_stream = io.StringIO()
        self.assertEqual(serve(sim, input_stream, output_stream), 0)
        frames = [json.loads(line) for line in output_stream.getvalue().splitlines()]
        self.assertEqual(len(frames), 1)
        self.assertTrue(frames[0]["ok"])


class TimedInput:
    """Input stream that sleeps before reporting EOF (lets telemetry elapse)."""

    def __init__(self, lines: list[str], tail_delay: float) -> None:
        self._lines = list(lines)
        self._index = 0
        self._tail_delay = tail_delay

    def readline(self) -> str:
        if self._index < len(self._lines):
            line = self._lines[self._index]
            self._index += 1
            return line + "\n"
        if self._tail_delay > 0:
            time.sleep(self._tail_delay)
            self._tail_delay = 0.0
        return ""


class RealTimeServerTests(unittest.TestCase):
    def test_telemetry_events_are_pushed_while_idle(self) -> None:
        sim = Simulator()  # real clock/sleep
        input_stream = TimedInput(
            [
                '{"id":1,"cmd":"telemetry.start","args":{"channels":["target","pd"],"interval_ms":50}}'
            ],
            tail_delay=0.22,
        )
        output_stream = io.StringIO()
        code = JsonlServer(sim, in_stream=input_stream, out_stream=output_stream).run()
        self.assertEqual(code, 0)
        frames = [
            json.loads(line)
            for line in output_stream.getvalue().splitlines()
            if line.strip()
        ]
        self.assertEqual(frames[0], {
            "id": 1,
            "ok": True,
            "result": {"active": True, "channels": ["target", "pd"], "interval_ms": 50},
        })
        telemetry = [f for f in frames if f.get("event") == "telemetry.sample"]
        self.assertGreaterEqual(len(telemetry), 2)
        timestamps = [event["ts_ms"] for event in telemetry]
        self.assertEqual(timestamps, sorted(timestamps))
        for event in telemetry:
            data = event["data"]
            self.assertEqual(set(data), {"target", "ext", "pd"})
            self.assertEqual(data["target"], {"mv": 0, "ma": 0, "mw": 0})
            self.assertIsNone(data["ext"])
            self.assertEqual(data["pd"], {"mv": 15000, "ma": 500, "mw": 7500})
        self.assertEqual(frames[-1].get("event"), "telemetry.sample")

    def test_events_triggered_by_request_are_flushed_after_response(self) -> None:
        sim = Simulator(source="int")
        input_stream = io.StringIO(
            '{"id":1,"cmd":"power.target.on"}\n'
            '{"id":2,"cmd":"power.target.off"}\n'
        )
        output_stream = io.StringIO()
        self.assertEqual(
            JsonlServer(sim, in_stream=input_stream, out_stream=output_stream).run(),
            0,
        )
        frames = [
            json.loads(line)
            for line in output_stream.getvalue().splitlines()
            if line.strip()
        ]
        self.assertEqual(
            [f.get("event") or f.get("id") for f in frames],
            [1, "power.state", 2, "power.state"],
        )
        self.assertTrue(frames[1]["data"]["target_on"])
        self.assertFalse(frames[3]["data"]["target_on"])


if __name__ == "__main__":
    unittest.main()
