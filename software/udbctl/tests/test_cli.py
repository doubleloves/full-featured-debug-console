"""End-to-end CLI tests (subprocess against the built-in simulator)."""

from __future__ import annotations

import csv
import os
import tempfile
import unittest
from pathlib import Path

from tests.helpers import EXAMPLES, parse_jsonl, run_cli


class CliCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmpdir = self._tmp.name
        self.state = os.path.join(self.tmpdir, "sim.json")

    def run_ok(self, *args: str, **kwargs):
        result = run_cli(*args, **kwargs)
        self.assertEqual(
            result.returncode,
            0,
            f"cmd={args}\nstdout={result.stdout}\nstderr={result.stderr}",
        )
        return result

    def frames(self, result) -> list[dict]:
        return parse_jsonl(result.stdout)

    def response_by_id(self, result, request_id: int) -> dict:
        for frame in self.frames(result):
            if frame.get("id") == request_id and "ok" in frame:
                return frame
        self.fail(f"no response id {request_id} in {result.stdout!r}")

    def write_recipe(self, name: str, text: str) -> str:
        path = os.path.join(self.tmpdir, name)
        Path(path).write_text(text, encoding="utf-8")
        return path


class HelpAndInfoTests(CliCase):
    def test_help_version_and_no_command(self) -> None:
        result = run_cli("--help")
        self.assertEqual(result.returncode, 0)
        for token in (
            "info",
            "target",
            "ext",
            "measure",
            "telemetry",
            "gpio",
            "sequence",
            "raw",
            "demo",
            "serve",
            "--process-cmd",
            "--sim-state",
        ):
            self.assertIn(token, result.stdout)
        result = run_cli("--version")
        self.assertEqual(result.returncode, 0)
        self.assertIn("udbctl 0.1.0", result.stdout)
        result = run_cli()
        self.assertEqual(result.returncode, 0)
        self.assertIn("usage:", result.stdout)
        result = run_cli("target", "--help")
        self.assertEqual(result.returncode, 0)
        self.assertIn("cycle", result.stdout)
        self.assertIn("set", result.stdout)

    def test_info_human_and_json(self) -> None:
        result = self.run_ok("info", "--sim-fresh")
        self.assertIn("SIMULATED", result.stdout)
        self.assertIn("source: OFF", result.stdout)
        self.assertIn("target: off | 3300 mV | ilim 2000 mA", result.stdout)
        self.assertIn("input: data_hv", result.stdout)

        result = self.run_ok("info", "--json", "--sim-fresh")
        frames = self.frames(result)
        self.assertEqual(len(frames), 1)
        frame = frames[0]
        self.assertEqual(frame["id"], 1)
        self.assertTrue(frame["ok"])
        info = frame["result"]
        self.assertEqual(info["source"], "off")
        self.assertTrue(info["simulated"])
        self.assertIn("measure.read", info["capabilities"])
        self.assertEqual(info["target"]["ilim_ma"], 2000)

        # Global option before the subcommand also works.
        result = self.run_ok("--json", "info", "--sim-fresh")
        self.assertEqual(self.frames(result)[0]["result"]["source"], "off")

    def test_serial_usage_errors(self) -> None:
        result = run_cli("--device", "serial", "info")
        self.assertEqual(result.returncode, 2)
        self.assertIn("--serial-port is required", result.stderr)
        result = run_cli(
            "--device", "serial", "--serial-port", "/dev/null", "--sim-source", "ext", "info"
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("only valid with --device sim", result.stderr)
        result = run_cli("info", "--serial-port", "/dev/null")
        self.assertEqual(result.returncode, 2)
        self.assertIn("only valid with --device serial", result.stderr)

    def test_process_backend_usage_errors(self) -> None:
        result = run_cli("--device", "process", "info")
        self.assertEqual(result.returncode, 2)
        self.assertIn("--process-cmd is required with --device process", result.stderr)
        result = run_cli(
            "--device", "process", "--process-cmd", "/bin/false", "--sim-source", "ext", "info"
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("only valid with --device sim", result.stderr)
        result = run_cli("--process-cmd", "/bin/false", "info")
        self.assertEqual(result.returncode, 2)
        self.assertIn("--process-cmd is only valid with --device process", result.stderr)
        result = run_cli(
            "--device", "process", "--process-cmd", "/bin/false",
            "--serial-port", "/dev/null", "info",
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("--serial-port is only valid with --device serial", result.stderr)


class PersistentSimulatorCliTests(CliCase):
    def test_target_state_persists_across_invocations(self) -> None:
        result = self.run_ok(
            "target",
            "set",
            "--mv",
            "5000",
            "--ilim-ma",
            "2600",
            "--sim-state",
            self.state,
            "--json",
        )
        self.assertEqual(
            self.frames(result)[0]["result"], {"mv": 5000, "ilim_ma": 2600, "on": False}
        )
        result = self.run_ok(
            "target", "on", "--sim-source", "int", "--sim-state", self.state, "--json"
        )
        self.assertTrue(self.frames(result)[0]["result"]["on"])
        result = self.run_ok(
            "measure",
            "--channel",
            "target",
            "--duration",
            "60ms",
            "--interval-ms",
            "20",
            "--sim-state",
            self.state,
            "--json",
        )
        measure = self.frames(result)[-1]["result"]
        # Firmware rule: ceil(60/20) = 3 samples at 0/20/40.
        self.assertEqual(measure["samples"], 3)
        self.assertEqual(measure["avg"], {"mv": 5000, "ma": 120, "mw": 600})
        result = self.run_ok("info", "--sim-state", self.state, "--json")
        info = self.frames(result)[0]["result"]
        self.assertTrue(info["target"]["on"])
        self.assertEqual(info["target"]["mv"], 5000)
        self.assertEqual(info["target"]["ilim_ma"], 2600)
        self.assertTrue(os.path.exists(self.state))

        result = self.run_ok("target", "off", "--sim-state", self.state, "--json")
        self.assertFalse(self.frames(result)[0]["result"]["on"])

    def test_sim_fresh_ignores_saved_state(self) -> None:
        self.run_ok(
            "target", "set", "--mv", "5000", "--sim-state", self.state
        )
        self.run_ok(
            "target", "on", "--sim-source", "int", "--sim-state", self.state
        )
        result = self.run_ok("info", "--sim-fresh", "--sim-state", self.state, "--json")
        info = self.frames(result)[0]["result"]
        self.assertFalse(info["target"]["on"])
        self.assertEqual(info["target"]["mv"], 3300)
        # The fresh state was written back; the next normal invocation is fresh.
        result = self.run_ok("info", "--sim-state", self.state, "--json")
        self.assertEqual(self.frames(result)[0]["result"]["target"]["mv"], 3300)

    def test_gpio_persistent_flow_and_write_requires_config(self) -> None:
        result = run_cli(
            "gpio",
            "write",
            "--port",
            "exp",
            "--channel",
            "0",
            "--value",
            "1",
            "--sim-state",
            self.state,
            "--json",
        )
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr, "")
        frames = self.frames(result)
        self.assertEqual(len(frames), 1)
        self.assertFalse(frames[0]["ok"])
        self.assertEqual(frames[0]["error"]["code"], "E_STATE")

        result = self.run_ok(
            "gpio",
            "config",
            "--port",
            "exp",
            "--channel",
            "0",
            "--dir",
            "out",
            "--sim-state",
            self.state,
            "--json",
        )
        self.assertEqual(
            self.frames(result)[0]["result"], {"port": "exp", "channel": 0, "dir": "out"}
        )
        result = self.run_ok(
            "gpio",
            "write",
            "--port",
            "exp",
            "--channel",
            "0",
            "--value",
            "1",
            "--sim-state",
            self.state,
            "--json",
        )
        self.assertEqual(
            self.frames(result)[0]["result"], {"port": "exp", "channel": 0, "value": 1}
        )
        result = self.run_ok("gpio", "read", "--port", "exp", "--sim-state", self.state)
        self.assertIn("gpio exp: [1, 0, 0, 0]", result.stdout)
        result = self.run_ok("gpio", "read", "--sim-state", self.state, "--json")
        self.assertEqual(
            self.frames(result)[0]["result"],
            {"ports": {"ctrl": [0, 0, 0, 0], "exp": [1, 0, 0, 0]}},
        )
        result = self.run_ok("gpio", "read", "--port", "ctrl", "--sim-state", self.state)
        self.assertIn("gpio ctrl: [0, 0, 0, 0]", result.stdout)

    def test_measure_csv_aggregate(self) -> None:
        csv_path = os.path.join(self.tmpdir, "measure.csv")
        self.run_ok(
            "target", "on", "--sim-source", "int", "--sim-state", self.state
        )
        result = self.run_ok(
            "measure",
            "--channel",
            "target",
            "--duration",
            "80ms",
            "--interval-ms",
            "20",
            "--csv",
            csv_path,
            "--sim-state",
            self.state,
            "--json",
        )
        frames = self.frames(result)
        self.assertEqual(len(frames), 1)
        measure = frames[0]["result"]
        self.assertEqual(measure["samples"], 4)  # ceil(80/20)
        self.assertEqual(measure["avg"]["mv"], 3300)
        # The human "csv file:" notice is not emitted in JSON mode.
        self.assertNotIn("csv file:", result.stdout)
        with open(csv_path, newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["channel"], "target")
        self.assertEqual(row["samples"], "4")
        self.assertEqual(row["duration_ms"], "80")
        self.assertEqual(row["interval_ms"], "20")
        self.assertEqual(row["avg_mv"], "3300")
        self.assertEqual(row["avg_ma"], "120")
        self.assertEqual(row["avg_mw"], "396")
        self.assertEqual(row["range"], "")
        self.assertEqual(row["range_switches"], "")
        self.assertIn("start_ms", row)
        self.assertNotIn("start_ts_ms", row)

    def test_measure_human_and_validation_errors(self) -> None:
        result = self.run_ok(
            "measure",
            "--channel",
            "target",
            "--duration",
            "50ms",
            "--interval-ms",
            "25",
        )
        self.assertIn("channel: target | samples: 2", result.stdout)
        self.assertIn("avg: 0 mV, 0 mA, 0 mW", result.stdout)
        for args, message in (
            (("--duration", "5ms"), "--duration must be in 10..60000"),
            (("--duration", "nonsense"), "invalid duration"),
            (("--interval-ms", "5000"), "--interval-ms must be in 10..1000"),
            (("--range", "auto"), "--range is only valid with --channel ext"),
        ):
            with self.subTest(args=args):
                result = run_cli(
                    "measure", "--channel", "target", "--json", *args
                )
                self.assertEqual(result.returncode, 2)
                self.assertIn(message, result.stderr)
                self.assertEqual(result.stdout, "")
        result = run_cli("measure", "--channel", "bogus")
        self.assertEqual(result.returncode, 2)
        result = run_cli("measure", "--channel", "target", "--range", "high")
        self.assertEqual(result.returncode, 2)


class TelemetryCliTests(CliCase):
    def test_telemetry_json_and_csv(self) -> None:
        csv_path = os.path.join(self.tmpdir, "telemetry.csv")
        self.run_ok(
            "target", "on", "--sim-source", "int", "--sim-state", self.state
        )
        result = self.run_ok(
            "telemetry",
            "--channels",
            "target,pd",
            "--interval-ms",
            "50",
            "--duration",
            "220ms",
            "--csv",
            csv_path,
            "--sim-state",
            self.state,
            "--json",
        )
        frames = self.frames(result)
        responses = [f for f in frames if "id" in f and "ok" in f]
        self.assertEqual(len(responses), 2)
        self.assertTrue(responses[0]["result"]["active"])
        self.assertEqual(responses[0]["result"]["channels"], ["target", "pd"])
        self.assertEqual(responses[1]["result"], {"active": False})
        telemetry = [f for f in frames if f.get("event") == "telemetry.sample"]
        self.assertGreaterEqual(len(telemetry), 3)
        self.assertLessEqual(len(telemetry), 6)
        for event in telemetry:
            data = event["data"]
            self.assertEqual(set(data), {"target", "ext", "pd"})
            self.assertEqual(data["target"], {"mv": 3300, "ma": 120, "mw": 396})
            self.assertEqual(data["pd"], {"mv": 15000, "ma": 500, "mw": 7500})
            self.assertIsNone(data["ext"])
            self.assertNotIn("input", data)
        with open(csv_path, newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            rows = list(reader)
            header = reader.fieldnames
        self.assertEqual(len(rows), len(telemetry))
        self.assertEqual(rows[0]["target_mv"], "3300")
        self.assertEqual(rows[0]["target_ma"], "120")
        self.assertEqual(rows[0]["pd_mv"], "15000")
        self.assertEqual(rows[0]["pd_ma"], "500")
        self.assertEqual(rows[0]["pd_mw"], "7500")
        self.assertIn("ext_range", header)
        self.assertIn("pd_mv", header)
        self.assertNotIn("input_mv", header)

    def test_telemetry_input_alias_maps_to_pd(self) -> None:
        result = self.run_ok(
            "telemetry",
            "--channels",
            "input",
            "--interval-ms",
            "50",
            "--duration",
            "60ms",
            "--json",
        )
        frames = self.frames(result)
        responses = [f for f in frames if "id" in f and "ok" in f]
        self.assertEqual(responses[0]["result"]["channels"], ["pd"])
        self.assertEqual(responses[1]["result"], {"active": False})
        for event in frames:
            if event.get("event") == "telemetry.sample":
                self.assertEqual(set(event["data"]), {"target", "ext", "pd"})
                self.assertEqual(
                    event["data"]["pd"], {"mv": 15000, "ma": 500, "mw": 7500}
                )

    def test_telemetry_human_stream(self) -> None:
        result = self.run_ok(
            "telemetry",
            "--channels",
            "target",
            "--interval-ms",
            "50",
            "--duration",
            "130ms",
        )
        sample_lines = [
            line for line in result.stdout.splitlines() if line.startswith("[")
        ]
        self.assertGreaterEqual(len(sample_lines), 1)
        self.assertIn("target=0 mV/0 mA/0 mW", sample_lines[0])
        self.assertIn("captured", result.stdout)
        self.assertRegex(result.stdout, r"captured \d+ telemetry\.sample events")
        # No CSV requested: no csv file line.
        self.assertNotIn("->", result.stdout)

    def test_telemetry_validation_errors(self) -> None:
        for args, message in (
            (("--channels", "bogus"), "channel must be one of"),
            (("--channels", ""), "at least one channel"),
            (("--interval-ms", "10"), "--interval-ms must be in 50..1000"),
            (("--duration", "1ms"), "--duration must be at least 10 ms"),
            (("--duration", "nope"), "invalid duration"),
        ):
            with self.subTest(args=args):
                result = run_cli(
                    "telemetry", "--json", *args
                )
                self.assertEqual(result.returncode, 2)
                self.assertIn(message, result.stderr)
                self.assertEqual(result.stdout, "")


class RawCliTests(CliCase):
    def test_positional_requests_and_events(self) -> None:
        result = self.run_ok(
            "raw",
            "--sim-source",
            "int",
            '{"id":1,"cmd":"info"}',
            '{"id":2,"cmd":"power.target.set","args":{"mv":5000,"ilim_ma":2500}}',
            '{"id":3,"cmd":"power.target.on"}',
            '{"id":4,"cmd":"measure.read","args":{"channel":"target","duration_ms":60,"interval_ms":20}}',
            '{"id":5,"cmd":"power.target.off"}',
        )
        self.assertEqual(result.stderr, "")
        frames = self.frames(result)
        responses = [f for f in frames if "id" in f and "ok" in f]
        self.assertEqual([r["id"] for r in responses], [1, 2, 3, 4, 5])
        self.assertTrue(all(r["ok"] for r in responses))
        measure = responses[3]["result"]
        self.assertEqual(measure["avg"], {"mv": 5000, "ma": 120, "mw": 600})
        self.assertEqual(measure["samples"], 3)  # ceil(60/20)
        events = [f for f in frames if f.get("event") == "power.state"]
        # --sim-source int presets the mechanical switch (one event), then the
        # target set / on / off transitions each emit an event.
        self.assertEqual(len(events), 4)
        self.assertEqual(
            [e["data"]["target_on"] for e in events],
            [False, False, True, False],
        )
        self.assertEqual(events[0]["data"]["source"], "int")

    def test_stdin_auto_id_and_device_error_continues(self) -> None:
        result = run_cli(
            "raw",
            input=(
                '{"cmd":"info"}\n'
                '{"id":5,"cmd":"no.such"}\n'
                '{"cmd":"power.target.off"}\n'
            ),
        )
        self.assertEqual(result.returncode, 1)  # one request returned an error
        frames = self.frames(result)
        responses = [f for f in frames if "id" in f and "ok" in f]
        # Explicit id 5 advances the host's auto-id counter to 6.
        self.assertEqual([r["id"] for r in responses], [1, 5, 6])
        self.assertTrue(responses[0]["ok"])
        self.assertFalse(responses[1]["ok"])
        self.assertEqual(responses[1]["error"]["code"], "E_UNKNOWN")
        self.assertTrue(responses[2]["ok"])
        self.assertEqual(result.stderr, "")

    def test_invalid_input_is_usage_error(self) -> None:
        for input_text, message in (
            ("not json\n", "invalid JSON"),
            ('{"id":1}\n', "'cmd' must be a non-empty string"),
            ('{"cmd":"info","args":[]}\n', "'args' must be a JSON object"),
            ('{"cmd":"info","args":null}\n', "'args' must be a JSON object"),
            ('{"id":0,"cmd":"info"}\n', "'id' must be an integer"),
            ("", "no JSONL requests supplied"),
            ("   \n\n", "no JSONL requests supplied"),
        ):
            with self.subTest(input_text=input_text):
                result = run_cli("raw", input=input_text)
                self.assertEqual(result.returncode, 2)
                self.assertIn(message, result.stderr)
                self.assertEqual(result.stdout, "")

    def test_follow_ms_streams_telemetry_events(self) -> None:
        result = self.run_ok(
            "raw",
            "--follow-ms",
            "170",
            '{"id":10,"cmd":"telemetry.start","args":{"channels":["target","pd"],"interval_ms":50}}',
        )
        frames = self.frames(result)
        self.assertEqual(frames[0]["id"], 10)
        self.assertTrue(frames[0]["ok"])
        telemetry = [f for f in frames if f.get("event") == "telemetry.sample"]
        self.assertGreaterEqual(len(telemetry), 2)
        self.assertEqual(set(telemetry[0]["data"]), {"target", "ext", "pd"})
        self.assertIsNone(telemetry[0]["data"]["ext"])
        self.assertEqual(
            telemetry[0]["data"]["pd"], {"mv": 15000, "ma": 500, "mw": 7500}
        )
        self.assertNotIn("input", telemetry[0]["data"])


class SequenceCliTests(CliCase):
    def test_validate_human_and_json(self) -> None:
        path = str(EXAMPLES / "boot_current.yaml")
        result = self.run_ok("sequence", "validate", path)
        self.assertIn("recipe: boot_current", result.stdout)
        self.assertIn("steps: 10 | on_error: safe_off", result.stdout)
        self.assertIn("status: valid", result.stdout)
        result = self.run_ok("sequence", "validate", path, "--json")
        document = self.frames(result)[0]
        self.assertTrue(document["ok"])
        self.assertEqual(document["name"], "boot_current")
        self.assertEqual(document["step_count"], 10)
        self.assertEqual(document["steps"][0]["action"], "power_target")

    def test_validate_errors(self) -> None:
        bad = self.write_recipe(
            "bad.yaml", "name: bad\nsteps:\n  - run: {cmd: echo hi}\n"
        )
        result = run_cli("sequence", "validate", bad)
        self.assertEqual(result.returncode, 2)
        self.assertIn("documented but not implemented", result.stderr)
        self.assertIn("run", result.stderr)
        broken = self.write_recipe("broken.yaml", "steps: [\n")
        result = run_cli("sequence", "validate", broken)
        self.assertEqual(result.returncode, 2)
        self.assertIn("invalid YAML", result.stderr)
        result = run_cli("sequence", "validate", os.path.join(self.tmpdir, "missing.yaml"))
        self.assertEqual(result.returncode, 2)
        self.assertIn("cannot read recipe", result.stderr)

    def test_run_boot_example_human(self) -> None:
        path = str(EXAMPLES / "boot_current.yaml")
        result = self.run_ok(
            "sequence",
            "run",
            path,
            "--sim-state",
            self.state,
            "--sim-fresh",
            "--sim-source",
            "int",
            cwd=self.tmpdir,
        )
        self.assertIn("sequence 'boot_current': ok (10 steps)", result.stdout)
        self.assertEqual(result.stderr, "")
        for name in ("boot_current.csv", "telemetry.csv"):
            self.assertTrue(os.path.exists(os.path.join(self.tmpdir, name)), name)
        with open(os.path.join(self.tmpdir, "boot_current.csv"), newline="", encoding="utf-8") as handle:
            measure_rows = list(csv.DictReader(handle))
        self.assertEqual(len(measure_rows), 1)
        self.assertEqual(measure_rows[0]["avg_mv"], "3300")
        self.assertEqual(measure_rows[0]["avg_ma"], "120")
        with open(os.path.join(self.tmpdir, "telemetry.csv"), newline="", encoding="utf-8") as handle:
            telemetry_rows = list(csv.DictReader(handle))
        self.assertGreaterEqual(len(telemetry_rows), 2)
        self.assertEqual(telemetry_rows[0]["target_mv"], "3300")
        self.assertEqual(telemetry_rows[0]["pd_mv"], "15000")
        self.assertEqual(telemetry_rows[0]["pd_ma"], "500")
        self.assertEqual(telemetry_rows[0]["pd_mw"], "7500")

        info = self.run_ok("info", "--sim-state", self.state, "--json")
        self.assertFalse(self.frames(info)[0]["result"]["target"]["on"])

    def test_run_boot_example_json(self) -> None:
        path = str(EXAMPLES / "boot_current.yaml")
        result = self.run_ok(
            "sequence",
            "run",
            path,
            "--sim-state",
            self.state,
            "--sim-fresh",
            "--sim-source",
            "int",
            "--json",
            cwd=self.tmpdir,
        )
        frames = self.frames(result)
        self.assertEqual(len(frames), 11)  # 10 step records + final summary
        step_records = frames[:-1]
        self.assertEqual([r["step"] for r in step_records], list(range(1, 11)))
        self.assertTrue(all(r["ok"] for r in step_records))
        self.assertEqual(step_records[1]["action"], "power_target")
        # Step 4 is measure, step 5 is telemetry, step 8 is gpio read.
        self.assertEqual(step_records[3]["result"]["avg"]["ma"], 120)
        self.assertEqual(step_records[3]["result"]["samples"], 12)  # ceil(600/50)
        self.assertEqual(step_records[3]["file"], "boot_current.csv")
        self.assertIn("count", step_records[4]["result"])
        self.assertNotIn("samples", step_records[4]["result"])
        self.assertEqual(step_records[7]["result"], {"port": "exp", "values": [1, 0, 0, 0]})
        summary = frames[-1]
        self.assertEqual(
            summary, {"sequence": "boot_current", "ok": True, "steps": 10, "completed": 10}
        )

    def test_run_ext_example_json(self) -> None:
        path = str(EXAMPLES / "ext_auto_range.yaml")
        result = self.run_ok(
            "sequence",
            "run",
            path,
            "--sim-state",
            self.state,
            "--sim-fresh",
            "--sim-source",
            "ext",
            "--json",
            cwd=self.tmpdir,
        )
        frames = self.frames(result)
        self.assertEqual(len(frames), 9)  # 8 steps + summary
        self.assertTrue(all(r["ok"] for r in frames[:-1]))
        self.assertEqual(frames[-1]["ok"], True)
        self.assertTrue(os.path.exists(os.path.join(self.tmpdir, "ext_auto_range.csv")))
        info = self.run_ok("info", "--sim-state", self.state, "--json")
        info_result = self.frames(info)[0]["result"]
        self.assertEqual(info_result["source"], "ext")
        self.assertFalse(info_result["ext"]["on"])
        self.assertFalse(info_result["target"]["on"])

    def test_failure_safe_off_and_keep_flag(self) -> None:
        failing = self.write_recipe(
            "failing.yaml",
            "name: failing\nsteps:\n"
            "  - power_target: {state: on}\n"
            "  - assert: {target_mv: 5000}\n",
        )
        result = run_cli(
            "sequence",
            "run",
            failing,
            "--sim-state",
            self.state,
            "--sim-fresh",
            "--sim-source",
            "int",
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("error: E_ASSERT", result.stdout)
        self.assertIn("sequence 'failing': FAILED at step 2 (assert)", result.stderr)
        self.assertIn("safe state: target and ext outputs turned off", result.stderr)
        info = self.run_ok("info", "--sim-state", self.state, "--json")
        self.assertFalse(self.frames(info)[0]["result"]["target"]["on"])

        result = run_cli(
            "sequence",
            "run",
            failing,
            "--sim-state",
            self.state,
            "--sim-fresh",
            "--sim-source",
            "int",
            "--keep-power-on-error",
            "--json",
        )
        self.assertEqual(result.returncode, 1)
        frames = self.frames(result)
        self.assertEqual(frames[1]["action"], "assert")
        self.assertFalse(frames[1]["ok"])
        self.assertEqual(frames[1]["error"]["code"], "E_ASSERT")
        summary = frames[-1]
        self.assertFalse(summary["ok"])
        self.assertEqual(summary["failed_step"], 2)
        self.assertFalse(summary["safe_off_attempted"])
        info = self.run_ok("info", "--sim-state", self.state, "--json")
        self.assertTrue(self.frames(info)[0]["result"]["target"]["on"])
        # Leave the persisted simulator clean for other runs (temp dir anyway).
        self.run_ok("target", "off", "--sim-state", self.state)


class SimulatorCliTests(CliCase):
    def test_sim_set_ext_range_measure_flow(self) -> None:
        result = self.run_ok(
            "sim",
            "set",
            "--source",
            "ext",
            "--ext-load-ma",
            "15",
            "--sim-state",
            self.state,
            "--json",
        )
        config = self.frames(result)[0]["result"]
        self.assertEqual(config["source"], "ext")
        self.assertEqual(config["ext_load_ma"], 15)
        result = self.run_ok(
            "ext", "on", "--sim-state", self.state, "--json"
        )
        self.assertEqual(
            self.frames(result)[0]["result"],
            {"on": True, "range": "high", "range_mode": "auto"},
        )
        result = self.run_ok(
            "measure",
            "--channel",
            "ext",
            "--range",
            "auto",
            "--duration",
            "250ms",
            "--interval-ms",
            "50",
            "--sim-state",
            self.state,
            "--json",
        )
        frames = self.frames(result)
        self.assertEqual(len(frames), 2)
        self.assertEqual(frames[0]["result"], {"mode": "auto", "range": "high"})
        measure = frames[1]["result"]
        self.assertEqual(measure["avg"], {"mv": 5000, "ma": 15, "mw": 75})
        self.assertEqual(measure["samples"], 5)  # ceil(250/50)
        self.assertEqual(measure["range"], "low")
        self.assertEqual(measure["range_switches"], 1)
        result = self.run_ok("ext", "off", "--sim-state", self.state, "--json")
        self.assertFalse(self.frames(result)[0]["result"]["on"])

        result = self.run_ok("sim", "show", "--sim-state", self.state)
        self.assertIn("sim source: EXT", result.stdout)
        self.assertIn("ext 15 mA", result.stdout)

        result = self.run_ok("sim", "reset", "--sim-state", self.state, "--json")
        config = self.frames(result)[0]["result"]
        # Factory default SOURCE is OFF (mechanical switch per v0.5).
        self.assertEqual(config["source"], "off")
        self.assertEqual(config["ext_load_ma"], 100)
        self.assertEqual(config["ext_supply_mv"], 5000)
        info = self.run_ok("info", "--sim-state", self.state, "--json")
        info_result = self.frames(info)[0]["result"]
        self.assertEqual(info_result["source"], "off")
        self.assertEqual(info_result["target"]["mv"], 3300)

    def test_sim_set_invalid_option_reports_device_error(self) -> None:
        result = run_cli(
            "sim",
            "set",
            "--ext-load-ma",
            "9000",
            "--sim-state",
            self.state,
            "--json",
        )
        self.assertEqual(result.returncode, 1)
        frames = self.frames(result)
        self.assertEqual(len(frames), 1)
        self.assertFalse(frames[0]["ok"])
        self.assertEqual(frames[0]["error"]["code"], "E_RANGE")

    def test_fault_flow(self) -> None:
        self.run_ok(
            "sim", "set", "--target-load-ma", "2500", "--sim-state", self.state
        )
        result = run_cli(
            "target",
            "on",
            "--sim-source",
            "int",
            "--sim-state",
            self.state,
            "--json",
        )
        self.assertEqual(result.returncode, 1)
        error = self.frames(result)[0]
        self.assertEqual(error["error"]["code"], "E_SAFETY")
        info = self.run_ok("info", "--sim-state", self.state, "--json")
        target = self.frames(info)[0]["result"]["target"]
        self.assertFalse(target["on"])
        self.assertEqual(target["fault"]["code"], "E_OVERCURRENT")
        result = run_cli("fault", "clear", "--sim-state", self.state, "--json")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.frames(result)[0]["error"]["code"], "E_STATE")
        self.run_ok(
            "sim", "set", "--target-load-ma", "1000", "--sim-state", self.state
        )
        result = self.run_ok("fault", "clear", "--sim-state", self.state, "--json")
        self.assertEqual(self.frames(result)[0]["result"], {"cleared": True, "faults": []})
        result = self.run_ok("target", "on", "--sim-state", self.state, "--json")
        self.assertTrue(self.frames(result)[0]["result"]["on"])
        self.run_ok("target", "off", "--sim-state", self.state)

    def test_sim_commands_reject_serial_device(self) -> None:
        result = run_cli("sim", "show", "--device", "serial", "--serial-port", "/dev/null")
        self.assertEqual(result.returncode, 2)
        self.assertIn("sim commands require", result.stderr)

    def test_target_cycle_with_persisted_state_and_errors(self) -> None:
        self.run_ok(
            "target", "on", "--sim-source", "int", "--sim-state", self.state
        )
        result = self.run_ok(
            "target",
            "cycle",
            "--off-ms",
            "60",
            "--settle-ms",
            "10",
            "--sim-state",
            self.state,
            "--json",
        )
        cycle = self.frames(result)[0]["result"]
        # Firmware reports actual elapsed timings; host real sleeps can overshoot.
        self.assertGreaterEqual(cycle["off_ms"], 60)
        self.assertLess(cycle["off_ms"], 500)
        self.assertGreaterEqual(cycle["settle_ms"], 10)
        self.assertLess(cycle["settle_ms"], 500)
        self.assertTrue(cycle["on"])
        info = self.run_ok("info", "--sim-state", self.state, "--json")
        self.assertTrue(self.frames(info)[0]["result"]["target"]["on"])
        result = run_cli(
            "target", "on", "--sim-source", "off", "--sim-state", self.state, "--json"
        )
        self.assertEqual(result.returncode, 1)
        error = self.frames(result)[0]
        self.assertEqual(error["error"]["code"], "E_STATE")
        result = run_cli(
            "target", "on", "--sim-source", "off", "--sim-state", self.state
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("E_STATE", result.stderr)

    def test_ext_on_source_int_error(self) -> None:
        result = self.run_ok("sim", "set", "--source", "int", "--sim-state", self.state)
        result = run_cli("ext", "on", "--sim-state", self.state, "--json")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.frames(result)[0]["error"]["code"], "E_STATE")


class ServeAndDemoTests(CliCase):
    def test_serve_stdio_session(self) -> None:
        input_text = "\n".join(
            [
                '{"id":1,"cmd":"info"}',
                '{"id":2,"cmd":"power.ext.on"}',
                '{"id":3,"cmd":"measure.read","args":{"channel":"ext","duration_ms":10,"interval_ms":10}}',
                '{"id":4,"cmd":"power.ext.off"}',
            ]
        ) + "\n"
        result = self.run_ok("serve", "--source", "ext", input=input_text, timeout=20)
        self.assertEqual(result.stderr, "")
        frames = self.frames(result)
        responses = [f for f in frames if "id" in f and "ok" in f]
        self.assertEqual([r["id"] for r in responses], [1, 2, 3, 4])
        self.assertEqual(responses[0]["result"]["source"], "ext")
        self.assertTrue(responses[1]["result"]["on"])
        self.assertEqual(
            responses[2]["result"]["avg"], {"mv": 5000, "ma": 100, "mw": 500}
        )
        self.assertEqual(responses[2]["result"]["samples"], 1)
        self.assertFalse(responses[3]["result"]["on"])
        self.assertTrue(all(r["ok"] for r in responses))
        events = [f for f in frames if f.get("event") == "power.state"]
        self.assertEqual(len(events), 2)

    def test_serve_state_file_persistence(self) -> None:
        first = self.run_ok(
            "serve",
            "--source",
            "int",
            "--state-file",
            self.state,
            input=(
                '{"id":1,"cmd":"power.target.set","args":{"mv":5000,"ilim_ma":2500}}\n'
                '{"id":2,"cmd":"power.target.on"}\n'
            ),
        )
        self.assertTrue(all(f["ok"] for f in self.frames(first) if "ok" in f))
        second = self.run_ok(
            "serve",
            "--state-file",
            self.state,
            input=(
                '{"id":1,"cmd":"info"}\n'
                '{"id":2,"cmd":"power.target.off"}\n'
            ),
        )
        frames = self.frames(second)
        info = frames[0]["result"]
        self.assertTrue(info["target"]["on"])
        self.assertEqual(info["target"]["mv"], 5000)
        self.assertEqual(info["target"]["ilim_ma"], 2500)

    def test_serve_state_error_exit_code(self) -> None:
        Path(self.state).write_text("{broken", encoding="utf-8")
        result = run_cli("serve", "--state-file", self.state, input="")
        self.assertEqual(result.returncode, 2)
        self.assertIn("cannot use simulator state file", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_demo_human(self) -> None:
        result = self.run_ok("demo", timeout=30)
        self.assertIn("UDB-CTL simulator demo", result.stdout)
        self.assertIn("sequence 'udbctl-sim-demo': ok (15 steps)", result.stdout)
        self.assertIn("range: low (auto), switches=1", result.stdout)
        self.assertIn("pd=15000 mV/500 mA/7500 mW", result.stdout)
        self.assertIn("gpio exp: [1, 0, 0, 0]", result.stdout)
        self.assertIn("captured", result.stdout)
        self.assertEqual(result.stderr, "")

    def test_demo_json(self) -> None:
        result = self.run_ok("demo", "--json", timeout=30)
        frames = self.frames(result)
        self.assertEqual(len(frames), 16)
        step_records = frames[:-1]
        self.assertEqual([r["step"] for r in step_records], list(range(1, 16)))
        self.assertTrue(all(r["ok"] for r in step_records))
        self.assertEqual(frames[-1]["ok"], True)
        self.assertEqual(frames[-1]["steps"], 15)
        telemetry_step = next(r for r in step_records if r["action"] == "telemetry")
        self.assertIn("samples", telemetry_step["result"])
        self.assertEqual(
            telemetry_step["result"]["count"], len(telemetry_step["result"]["samples"])
        )
        ext_measure = [
            r
            for r in step_records
            if r["action"] == "measure" and r["result"].get("channel") == "ext"
        ][0]
        self.assertEqual(ext_measure["result"]["range"], "low")
        self.assertEqual(ext_measure["result"]["range_switches"], 1)
        self.assertEqual(
            ext_measure["result"]["avg"], {"mv": 5000, "ma": 15, "mw": 75}
        )

    def test_demo_rejects_serial(self) -> None:
        result = run_cli("demo", "--device", "serial", "--serial-port", "/dev/null")
        self.assertEqual(result.returncode, 2)
        self.assertIn("demo uses the built-in simulator", result.stderr)


if __name__ == "__main__":
    unittest.main()
