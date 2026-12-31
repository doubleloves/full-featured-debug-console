"""Interop tests driving the committed firmware host harness.

The firmware core (``firmware/src/udb_core.c``) is canonical for the shared
UDB-CTL subset. These tests spawn ``firmware/build-host/udb_host`` and talk to
it through the same host client/transports/CLI code used for serial devices.

If the harness has not been built the tests are skipped with a clear build
hint. Build it with::

    make -C firmware host      # builds firmware/build-host/udb_host
    make -C firmware test      # builds it and runs the firmware suites

The harness link only reads the firmware tree; these tests never modify it.
Set ``UDB_HOST_BIN=/path/to/udb_host`` to use a harness in another location.
"""

from __future__ import annotations

import csv
import os
import shlex
import tempfile
import unittest
from pathlib import Path

from udbctl.client import UdbClient, UdbError
from udbctl.transport import SubprocessTransport

from tests.helpers import (
    EXAMPLES,
    PYTHON,
    parse_jsonl,
    require_firmware_harness,
    run_cli,
)

# A tiny filter process: inject harness-only @controls at startup, then proxy
# stdin to the harness. stdout/stderr are inherited, so protocol lines reach the
# CLI/transport unchanged. Used only to select SOURCE for CLI-level tests, since
# the firmware harness needs @source (no software command can move SOURCE).
_HARNESS_WRAPPER = """\
import subprocess
import sys

harness = sys.argv[1]
proc = subprocess.Popen([harness], stdin=subprocess.PIPE)
for line in sys.argv[2:]:
    proc.stdin.write((line + "\\n").encode("utf-8"))
proc.stdin.flush()
try:
    for line in sys.stdin.buffer:
        proc.stdin.write(line)
        proc.stdin.flush()
except BrokenPipeError:
    pass
finally:
    try:
        proc.stdin.close()
    except Exception:
        pass
sys.exit(proc.wait())
"""

CANONICAL_CAPABILITIES = {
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


class FirmwareClientInteropTests(unittest.TestCase):
    """``UdbClient`` + ``SubprocessTransport`` against the real firmware core."""

    def setUp(self) -> None:
        self.harness = require_firmware_harness(self)
        self.transport = SubprocessTransport([str(self.harness)])
        self.client = UdbClient(self.transport, default_timeout=10.0)
        self.client.start()
        self.addCleanup(self.client.close)

    def control(self, line: str) -> dict:
        """Send a harness control line and use ``info`` as an event barrier."""

        self.client.send_raw_line(line)
        return self.client.request("info")

    def test_info_shape_protocol_and_unknown_args(self) -> None:
        info = self.client.request("info")
        self.assertEqual(info["fw"], "0.1.0")
        self.assertEqual(info["protocol"], "UDB-CTL/1")
        self.assertEqual(info["hw"], "UDB-1")
        self.assertEqual(info["serial"], "UDB1-MOCK")
        self.assertEqual(info["source"], "off")
        self.assertEqual(info["target"], {"mv": 3300, "ilim_ma": 2000, "on": False})
        self.assertEqual(
            info["ext"], {"on": False, "range_mode": "auto", "range": "high"}
        )
        self.assertEqual(
            info["telemetry"], {"active": False, "interval_ms": 0, "channels": []}
        )
        self.assertTrue(CANONICAL_CAPABILITIES.issubset(set(info["capabilities"])))
        self.assertEqual(len(info["capabilities"]), len(set(info["capabilities"])))
        # Firmware info has no host-only input/simulated fields.
        self.assertNotIn("input", info)
        self.assertNotIn("simulated", info)
        self.assertEqual(self.client.drain_events(), [])

        # Unknown args (including nested JSON) are ignored by the firmware.
        self.assertTrue(
            self.client.call(
                "info",
                {"future": {"nested": [1, True, None, 1.25, {"x": "y"}]}},
            )["ok"]
        )

    def test_target_measure_cycle_and_pd_flow(self) -> None:
        self.control("@source int")
        events = self.client.drain_events()
        self.assertEqual([e["event"] for e in events], ["power.state"])
        self.assertEqual(events[0]["data"]["source"], "int")

        self.client.request("power.target.set", {"mv": 5000, "ilim_ma": 2500})
        self.client.request("power.target.on")
        events = self.client.drain_events()
        self.assertEqual(
            [e["data"]["target_on"] for e in events], [False, True]
        )

        measure = self.client.request(
            "measure.read",
            {"channel": "target", "duration_ms": 40, "interval_ms": 10},
        )
        self.assertEqual(measure["channel"], "target")
        self.assertEqual(measure["samples"], 4)  # ceil(40/10)
        self.assertEqual(measure["start_ms"], 0)
        self.assertEqual(measure["end_ms"], 40)
        self.assertEqual(measure["duration_ms"], 40)
        self.assertEqual(measure["interval_ms"], 10)
        self.assertEqual(
            measure["avg"], {"mv": 5000, "ma": 120, "mw": 600}
        )
        self.assertEqual(measure["last"], {"mv": 5000, "ma": 120, "mw": 600})
        self.assertEqual(measure["min"], measure["avg"])
        self.assertEqual(measure["max"], measure["avg"])
        # Canonical firmware shape: nested groups, no flat legacy fields.
        for legacy in ("avg_mv", "start_ts_ms", "range_switched", "active"):
            self.assertNotIn(legacy, measure)

        # default cycle timing from firmware: off_ms 100, settle_ms 0.
        cycle = self.client.request("power.target.cycle")
        self.assertEqual(cycle["off_ms"], 100)
        self.assertEqual(cycle["settle_ms"], 0)
        self.assertTrue(cycle["on"])
        events = self.client.drain_events()
        self.assertEqual([e["data"]["target_on"] for e in events], [False, True])
        self.assertEqual(events[1]["ts_ms"] - events[0]["ts_ms"], 100)

        self.client.request("power.target.off")
        self.client.drain_events()

        # PD channel canonical name works and returns 15 V / 500 mA defaults.
        pd = self.client.request(
            "measure.read", {"channel": "pd", "duration_ms": 10, "interval_ms": 10}
        )
        self.assertEqual(pd["channel"], "pd")
        self.assertEqual(pd["samples"], 1)
        self.assertEqual(pd["avg"], {"mv": 15000, "ma": 500, "mw": 7500})
        self.assertNotIn("active", pd)

        # Host alias "input" is NOT understood by firmware (E_ARG); the CLI maps
        # it to "pd" before sending. That mapping is verified at CLI level below.
        # Unknown args on a shared command are ignored.
        alias_measure = self.client.request(
            "measure.read",
            {"channel": "target", "duration_ms": 10, "future": {"x": 1}},
        )
        self.assertEqual(alias_measure["samples"], 1)

    def test_ext_autorange_and_telemetry_events(self) -> None:
        self.control("@source ext")
        self.control("@load ext 10")
        self.control("@extmv 5000")
        self.client.drain_events()
        self.client.request("power.ext.on")
        events = self.client.drain_events()
        self.assertEqual(len(events), 1)
        self.assertTrue(events[0]["data"]["ext_on"])

        measure = self.client.request(
            "measure.read",
            {"channel": "ext", "duration_ms": 40, "interval_ms": 10},
        )
        # Firmware: first sample HIGH (10 mA), switch to LOW after it; 1 switch.
        self.assertEqual(measure["samples"], 4)
        self.assertEqual(measure["avg"], {"mv": 5000, "ma": 10, "mw": 50})
        self.assertEqual(measure["range"], "low")
        self.assertEqual(measure["range_mode"], "auto")
        self.assertEqual(measure["range_switches"], 1)
        events = self.client.drain_events()
        state_events = [e for e in events if e["event"] == "power.state"]
        self.assertEqual(len(state_events), 1)
        self.assertEqual(state_events[0]["data"]["ext_range"], "low")

        start = self.client.request(
            "telemetry.start", {"channels": ["ext", "pd"], "interval_ms": 50}
        )
        self.assertEqual(
            start, {"active": True, "channels": ["ext", "pd"], "interval_ms": 50}
        )
        # Advance the harness virtual clock 200 ms: samples at t=90/140/190/240
        # (telemetry.start was at t=40 after the 40 ms measure).
        self.client.send_raw_line("@advance 200")
        barrier = self.client.request("info")  # event barrier
        self.assertEqual(barrier["telemetry"]["active"], True)
        events = self.client.drain_events()
        samples = [e for e in events if e["event"] == "telemetry.sample"]
        self.assertEqual([e["ts_ms"] for e in samples], [90, 140, 190, 240])
        for event in samples:
            self.assertEqual(set(event), {"event", "ts_ms", "data"})
            self.assertEqual(set(event["data"]), {"target", "ext", "pd"})
            self.assertIsNone(event["data"]["target"])
            self.assertEqual(
                event["data"]["ext"],
                {"mv": 5000, "ma": 10, "mw": 50, "range": "low"},
            )
            self.assertEqual(
                event["data"]["pd"], {"mv": 15000, "ma": 500, "mw": 7500}
            )
            self.assertNotIn("input", event["data"])

        stop = self.client.request("telemetry.stop")
        self.assertEqual(stop, {"active": False})
        self.assertEqual(
            self.client.request("info")["telemetry"],
            {"active": False, "interval_ms": 0, "channels": []},
        )

    def test_sim_only_extensions_are_unknown_and_fault_clear_is_implemented(self) -> None:
        # fault.clear is now shared firmware behavior; sim.set remains a
        # simulator-only extension and must fail cleanly (E_UNKNOWN).
        self.assertEqual(
            self.client.request("fault.clear"), {"cleared": False, "faults": []}
        )
        with self.assertRaises(UdbError) as caught:
            self.client.request("sim.set", {"source": "ext"})
        self.assertEqual(caught.exception.code, "E_UNKNOWN")
        self.assertIsNotNone(caught.exception.request_id)
        # No fault fields are present when nothing has latched, and the session
        # still works afterwards.
        info = self.client.request("info")
        self.assertNotIn("fault", info["target"])
        self.assertNotIn("fault", info["ext"])
        self.assertEqual(info["source"], "off")
        self.assertEqual(self.client.drain_events(), [])
        self.assertTrue(self.client.request("info")["capabilities"])

    def test_gpio_shapes_and_readback(self) -> None:
        self.client.request(
            "gpio.config", {"port": "exp", "channel": 0, "dir": "out"}
        )
        self.assertEqual(self.client.request("gpio.read")["ports"]["exp"], [0, 0, 0, 0])
        self.client.request("gpio.write", {"port": "exp", "channel": 0, "value": 1})
        both = self.client.request("gpio.read")
        self.assertEqual(
            both, {"ports": {"ctrl": [0, 0, 0, 0], "exp": [1, 0, 0, 0]}}
        )
        one = self.client.request("gpio.read", {"port": "exp"})
        self.assertEqual(one, {"port": "exp", "values": [1, 0, 0, 0]})
        # Unknown args ignored, including on no-arg-ish GPIO read.
        self.assertEqual(
            self.client.request("gpio.read", {"port": "exp", "future": 1}),
            {"port": "exp", "values": [1, 0, 0, 0]},
        )
        # in -> out clears the latch before driving the output.
        self.client.request(
            "gpio.config", {"port": "ctrl", "channel": 0, "dir": "out"}
        )
        self.client.request("gpio.write", {"port": "ctrl", "channel": 0, "value": 1})
        self.client.request(
            "gpio.config", {"port": "ctrl", "channel": 0, "dir": "in"}
        )
        self.client.request(
            "gpio.config", {"port": "ctrl", "channel": 0, "dir": "out"}
        )
        self.assertEqual(
            self.client.request("gpio.read", {"port": "ctrl"})["values"],
            [0, 0, 0, 0],
        )


class FirmwareCliInteropTests(unittest.TestCase):
    """The CLI's external-process backend (same code path as serial) vs firmware."""

    def setUp(self) -> None:
        self.harness = require_firmware_harness(self)
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmpdir = self._tmp.name
        self.wrapper = os.path.join(self.tmpdir, "harness_wrapper.py")
        Path(self.wrapper).write_text(_HARNESS_WRAPPER, encoding="utf-8")

    def process_cmd(self, *controls: str) -> str:
        return shlex.join(
            [PYTHON, self.wrapper, str(self.harness), *controls]
        )

    def test_info_and_measure_csv_human_shapes(self) -> None:
        result = run_cli(
            "--device", "process", "--process-cmd", str(self.harness), "info"
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertIn("fw 0.1.0", result.stdout)
        self.assertIn("hw UDB-1", result.stdout)
        self.assertIn("protocol UDB-CTL/1", result.stdout)
        self.assertIn("serial UDB1-MOCK", result.stdout)
        self.assertIn("source: OFF", result.stdout)
        self.assertNotIn("SIMULATED", result.stdout)
        self.assertNotIn("input:", result.stdout)  # firmware info has no input object

        result = run_cli(
            "--device",
            "process",
            "--process-cmd",
            str(self.harness),
            "info",
            "--json",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        frame = parse_jsonl(result.stdout)[0]
        self.assertEqual(frame["id"], 1)
        self.assertEqual(frame["result"]["fw"], "0.1.0")
        self.assertEqual(frame["result"]["protocol"], "UDB-CTL/1")

        # Firmware measure.read: nested result consumed by CLI human/CSV paths.
        csv_path = os.path.join(self.tmpdir, "pd.csv")
        result = run_cli(
            "--device",
            "process",
            "--process-cmd",
            str(self.harness),
            "measure",
            "--channel",
            "pd",
            "--duration",
            "10ms",
            "--interval-ms",
            "10",
            "--csv",
            csv_path,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("channel: pd | samples: 1", result.stdout)
        self.assertIn("avg: 15000 mV, 500 mA, 7500 mW", result.stdout)
        self.assertIn("csv file:", result.stdout)
        with open(csv_path, newline="", encoding="utf-8") as handle:
            row = next(csv.DictReader(handle))
        self.assertEqual(row["channel"], "pd")
        self.assertEqual(row["samples"], "1")
        self.assertEqual(row["avg_mv"], "15000")
        self.assertEqual(row["avg_ma"], "500")
        self.assertEqual(row["avg_mw"], "7500")
        self.assertEqual(row["start_ms"], "0")
        self.assertEqual(row["end_ms"], "10")
        self.assertIn("range_switches", row)
        self.assertNotIn("active", row)

        # CLI host alias --channel input is mapped to wire-canonical pd.
        result = run_cli(
            "--device",
            "process",
            "--process-cmd",
            str(self.harness),
            "measure",
            "--channel",
            "input",
            "--duration",
            "10ms",
            "--interval-ms",
            "10",
            "--json",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        alias_frame = parse_jsonl(result.stdout)[0]
        self.assertEqual(alias_frame["result"]["channel"], "pd")
        self.assertEqual(
            alias_frame["result"]["avg"], {"mv": 15000, "ma": 500, "mw": 7500}
        )

    def test_raw_target_flow_through_process_backend(self) -> None:
        result = run_cli(
            "--device",
            "process",
            "--process-cmd",
            self.process_cmd("@source int"),
            "raw",
            '{"id":1,"cmd":"power.target.set","args":{"mv":5000,"ilim_ma":2500}}',
            '{"id":2,"cmd":"power.target.on"}',
            '{"id":3,"cmd":"measure.read","args":{"channel":"target","duration_ms":40,"interval_ms":10}}',
            '{"id":4,"cmd":"power.target.off"}',
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        frames = parse_jsonl(result.stdout)
        responses = [f for f in frames if "id" in f and "ok" in f]
        self.assertEqual([r["id"] for r in responses], [1, 2, 3, 4])
        self.assertTrue(all(r["ok"] for r in responses))
        measure = responses[2]["result"]
        self.assertEqual(measure["samples"], 4)
        self.assertEqual(measure["avg"], {"mv": 5000, "ma": 120, "mw": 600})
        self.assertEqual(measure["start_ms"], 0)
        self.assertEqual(measure["end_ms"], 40)
        # Firmware emits events before/around blocking responses; raw mode must
        # print them all and keep ids matched.
        events = [f for f in frames if "event" in f]
        self.assertGreaterEqual(len(events), 4)
        self.assertTrue(all(e["event"] == "power.state" for e in events))
        self.assertEqual(
            [e["data"]["target_on"] for e in events],
            [False, False, True, False],
        )

    def test_gpio_and_unknown_args_through_raw(self) -> None:
        result = run_cli(
            "--device",
            "process",
            "--process-cmd",
            self.process_cmd("@source int"),
            "raw",
            '{"id":1,"cmd":"gpio.config","args":{"port":"exp","channel":0,"dir":"out"}}',
            '{"id":2,"cmd":"gpio.write","args":{"port":"exp","channel":0,"value":1}}',
            '{"id":3,"cmd":"gpio.read","args":{"future":{"nested":[1,2]}}}',
            '{"id":4,"cmd":"gpio.read","args":{"port":"exp","future":1}}',
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        frames = parse_jsonl(result.stdout)
        responses = {f["id"]: f for f in frames if "id" in f and "ok" in f}
        self.assertEqual(
            responses[3]["result"],
            {"ports": {"ctrl": [0, 0, 0, 0], "exp": [1, 0, 0, 0]}},
        )
        self.assertEqual(
            responses[4]["result"], {"port": "exp", "values": [1, 0, 0, 0]}
        )

    def test_cli_gpio_read_human_both_ports(self) -> None:
        # One CLI invocation = one harness process; config+write+read are done
        # through raw above. Human rendering is checked via a single read of a
        # freshly booted harness (all inputs low).
        result = run_cli(
            "--device",
            "process",
            "--process-cmd",
            self.process_cmd("@source int"),
            "gpio",
            "read",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("gpio ctrl: [0, 0, 0, 0]", result.stdout)
        self.assertIn("gpio exp: [0, 0, 0, 0]", result.stdout)

    def test_telemetry_start_stop_frames_from_firmware(self) -> None:
        # The host harness virtual clock only advances on controls/blocking
        # commands, so a plain CLI telemetry window yields no samples. This
        # still verifies the CLI tolerates firmware's minimal stop result and
        # canonical channel echo. Event/sample shape is covered at client level.
        result = run_cli(
            "--device",
            "process",
            "--process-cmd",
            str(self.harness),
            "telemetry",
            "--channels",
            "pd",
            "--interval-ms",
            "50",
            "--duration",
            "30ms",
            "--json",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        frames = parse_jsonl(result.stdout)
        self.assertEqual(len(frames), 2)
        self.assertEqual(
            frames[0]["result"],
            {"active": True, "channels": ["pd"], "interval_ms": 50},
        )
        self.assertEqual(frames[1]["result"], {"active": False})

    def test_cli_fault_clear_works_against_firmware(self) -> None:
        result = run_cli(
            "--device",
            "process",
            "--process-cmd",
            str(self.harness),
            "fault",
            "clear",
            "--json",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        frames = parse_jsonl(result.stdout)
        self.assertEqual(len(frames), 1)
        self.assertTrue(frames[0]["ok"])
        self.assertEqual(frames[0]["result"], {"cleared": False, "faults": []})
        self.assertEqual(result.stderr, "")

        result = run_cli(
            "--device",
            "process",
            "--process-cmd",
            str(self.harness),
            "fault",
            "clear",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("fault clear: cleared=no | faults: none", result.stdout)
        self.assertEqual(result.stderr, "")

    def test_sequence_recipe_runs_against_firmware(self) -> None:
        result = run_cli(
            "--device",
            "process",
            "--process-cmd",
            self.process_cmd("@source int"),
            "sequence",
            "run",
            str(EXAMPLES / "boot_current.yaml"),
            cwd=self.tmpdir,
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertIn("sequence 'boot_current': ok (10 steps)", result.stdout)
        measure_csv = os.path.join(self.tmpdir, "boot_current.csv")
        telemetry_csv = os.path.join(self.tmpdir, "telemetry.csv")
        self.assertTrue(os.path.exists(measure_csv))
        self.assertTrue(os.path.exists(telemetry_csv))
        with open(measure_csv, newline="", encoding="utf-8") as handle:
            row = next(csv.DictReader(handle))
        # Firmware rule for 600 ms / 50 ms: ceil(12) = 12 samples.
        self.assertEqual(row["samples"], "12")
        self.assertEqual(row["avg_mv"], "3300")
        self.assertEqual(row["avg_ma"], "120")
        self.assertEqual(row["avg_mw"], "396")
        # Harness virtual clock does not advance during host-side telemetry
        # polling, so the telemetry file contains the canonical header.
        with open(telemetry_csv, encoding="utf-8") as handle:
            header = handle.readline().strip()
        self.assertEqual(
            header,
            "ts_ms,target_mv,target_ma,target_mw,ext_mv,ext_ma,ext_mw,ext_range,"
            "pd_mv,pd_ma,pd_mw",
        )


if __name__ == "__main__":
    unittest.main()
