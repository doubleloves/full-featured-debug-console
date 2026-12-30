"""Tests for duration/channel parsing, measure flattening and CSV writers."""

from __future__ import annotations

import csv
import os
import tempfile
import unittest

from udbctl.reporting import (
    MEASURE_CSV_COLUMNS,
    TELEMETRY_CSV_COLUMNS,
    flatten_measure_result,
    parse_channels_arg,
    parse_duration_ms,
    write_measure_csv,
    write_telemetry_csv,
)

from tests.helpers import make_sim, ok, tick_events


class DurationParsingTests(unittest.TestCase):
    def test_valid_durations(self) -> None:
        cases = {
            "2s": 2000,
            "250ms": 250,
            "500": 500,
            "1.5s": 1500,
            "0.25s": 250,
            " 2 S ": 2000,
            "10MS": 10,
            "0": 0,
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(parse_duration_ms(text), expected)

    def test_numeric_durations(self) -> None:
        self.assertEqual(parse_duration_ms(250), 250)
        self.assertEqual(parse_duration_ms(250.4), 250)
        self.assertEqual(parse_duration_ms(2.5), 2)  # round half to even via round()
        with self.assertRaises(ValueError):
            parse_duration_ms(-5)
        with self.assertRaises(ValueError):
            parse_duration_ms(True)  # type: ignore[arg-type]

    def test_invalid_durations(self) -> None:
        for text in ("", "abc", "-5s", "5m", "1e3", "s", "1.2.3s", "10ss"):
            with self.subTest(text=text):
                with self.assertRaises(ValueError):
                    parse_duration_ms(text)


class ChannelParsingTests(unittest.TestCase):
    def test_valid_lists_and_aliases(self) -> None:
        # Wire-canonical channel order: input is mapped to pd.
        self.assertEqual(
            parse_channels_arg("target,ext,pd"), ["target", "ext", "pd"]
        )
        self.assertEqual(
            parse_channels_arg(" pd , input ,target "), ["pd", "target"]
        )
        self.assertEqual(
            parse_channels_arg(["ext", "ext", "input"]), ["ext", "pd"]
        )

    def test_invalid(self) -> None:
        for value in ("", ",,", "bogus", "target,bogus", [], ["target", "nope"]):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    parse_channels_arg(value)


class FlattenMeasureTests(unittest.TestCase):
    def test_firmware_nested_shape(self) -> None:
        result = {
            "channel": "ext",
            "samples": 4,
            "start_ms": 10,
            "end_ms": 50,
            "duration_ms": 40,
            "interval_ms": 10,
            "avg": {"mv": 5000, "ma": 10, "mw": 50},
            "min": {"mv": 5000, "ma": 10, "mw": 50},
            "max": {"mv": 5000, "ma": 10, "mw": 50},
            "last": {"mv": 5000, "ma": 10, "mw": 50},
            "range": "low",
            "range_mode": "auto",
            "range_switches": 1,
        }
        flat = flatten_measure_result(result)
        self.assertEqual(flat["start_ms"], 10)
        self.assertEqual(flat["end_ms"], 50)
        self.assertEqual(flat["avg_ma"], 10)
        self.assertEqual(flat["min_mw"], 50)
        self.assertEqual(flat["max_mv"], 5000)
        self.assertEqual(flat["last_mw"], 50)
        self.assertEqual(flat["range_switches"], 1)

    def test_legacy_flat_shape_is_accepted(self) -> None:
        result = {
            "channel": "target",
            "samples": 3,
            "start_ts_ms": 0,
            "end_ts_ms": 60,
            "duration_ms": 60,
            "interval_ms": 20,
            "avg_mv": 3300,
            "avg_ma": 120,
            "avg_mw": 396,
            "min_ma": 120,
            "max_ma": 120,
            "last_ma": 120,
            "range_switched": True,
        }
        flat = flatten_measure_result(result)
        self.assertEqual(flat["start_ms"], 0)
        self.assertEqual(flat["end_ms"], 60)
        self.assertEqual(flat["avg_ma"], 120)
        self.assertEqual(flat["range_switches"], 1)

    def test_missing_fields_are_none(self) -> None:
        flat = flatten_measure_result({"channel": "target", "samples": 1})
        self.assertIsNone(flat["avg_mv"])
        self.assertIsNone(flat["range_switches"])
        self.assertIsNone(flat["duration_ms"])


class CsvTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmpdir = self._tmp.name

    def test_measure_csv(self) -> None:
        sim, _ = make_sim()
        ok(sim, "power.target.set", {"mv": 5000, "ilim_ma": 2500})
        ok(sim, "power.target.on")
        result = ok(
            sim,
            "measure.read",
            {"channel": "target", "duration_ms": 60, "interval_ms": 20},
        )
        # Firmware sampling: ceil(60/20) = 3 samples at 0/20/40, end at 60.
        self.assertEqual(result["samples"], 3)
        self.assertIn("avg", result)
        path = os.path.join(self.tmpdir, "m.csv")
        write_measure_csv(path, result)
        with open(path, newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            rows = list(reader)
            header = reader.fieldnames
        self.assertEqual(header, MEASURE_CSV_COLUMNS)
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["channel"], "target")
        self.assertEqual(row["samples"], "3")
        self.assertEqual(row["start_ms"], "0")
        self.assertEqual(row["end_ms"], "60")
        self.assertEqual(row["duration_ms"], "60")
        self.assertEqual(row["interval_ms"], "20")
        self.assertEqual(row["avg_mv"], "5000")
        self.assertEqual(row["avg_ma"], "120")
        self.assertEqual(row["avg_mw"], "600")
        self.assertEqual(row["last_mw"], "600")
        self.assertEqual(row["range"], "")
        self.assertEqual(row["range_mode"], "")
        self.assertEqual(row["range_switches"], "")
        self.assertNotIn("active", header)
        self.assertNotIn("start_ts_ms", header)

    def test_measure_csv_ext_fields(self) -> None:
        sim, _ = make_sim()
        ok(sim, "sim.set", {"source": "ext", "ext_load_ma": 15})
        ok(sim, "power.ext.on")
        result = ok(
            sim,
            "measure.read",
            {"channel": "ext", "duration_ms": 40, "interval_ms": 10},
        )
        # First sample is on HIGH, then auto-range switches to LOW.
        self.assertEqual(result["samples"], 4)
        self.assertEqual(result["range"], "low")
        self.assertEqual(result["range_switches"], 1)
        self.assertEqual(result["avg"], {"mv": 5000, "ma": 15, "mw": 75})
        path = os.path.join(self.tmpdir, "ext.csv")
        write_measure_csv(path, result)
        with open(path, newline="", encoding="utf-8") as handle:
            row = next(csv.DictReader(handle))
        self.assertEqual(row["channel"], "ext")
        self.assertEqual(row["range"], "low")
        self.assertEqual(row["range_mode"], "auto")
        self.assertEqual(row["range_switches"], "1")
        self.assertEqual(row["avg_mv"], "5000")
        self.assertEqual(row["avg_ma"], "15")
        self.assertEqual(row["avg_mw"], "75")

    def test_measure_csv_missing_fields_are_blank(self) -> None:
        path = os.path.join(self.tmpdir, "partial.csv")
        write_measure_csv(path, {"channel": "target", "samples": 1})
        with open(path, newline="", encoding="utf-8") as handle:
            row = next(csv.DictReader(handle))
        self.assertEqual(row["channel"], "target")
        self.assertEqual(row["samples"], "1")
        self.assertEqual(row["avg_mv"], "")
        self.assertEqual(row["duration_ms"], "")

    def test_telemetry_csv(self) -> None:
        sim, clock = make_sim()
        ok(sim, "power.target.on")
        ok(sim, "telemetry.start", {"channels": ["target", "pd"], "interval_ms": 100})
        events = tick_events(sim, clock, 250)
        samples = [e for e in events if e["event"] == "telemetry.sample"]
        self.assertEqual([e["ts_ms"] for e in samples], [100, 200])
        path = os.path.join(self.tmpdir, "t.csv")
        rows_written = write_telemetry_csv(path, samples)
        self.assertEqual(rows_written, 2)
        with open(path, newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            rows = list(reader)
            header = reader.fieldnames
        self.assertEqual(header, TELEMETRY_CSV_COLUMNS)
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertEqual(row["target_mv"], "3300")
            self.assertEqual(row["target_ma"], "120")
            self.assertEqual(row["target_mw"], "396")
            self.assertEqual(row["ext_mv"], "")  # not subscribed => null => blank
            self.assertEqual(row["ext_range"], "")
            self.assertEqual(row["pd_mv"], "15000")
            self.assertEqual(row["pd_ma"], "500")
            self.assertEqual(row["pd_mw"], "7500")
        self.assertEqual([row["ts_ms"] for row in rows], ["100", "200"])
        self.assertNotIn("input_mv", header)
        self.assertNotIn("input_active", header)

    def test_telemetry_csv_filters_non_sample_events(self) -> None:
        events = [
            {"event": "power.state", "ts_ms": 1, "data": {}},
            {
                "event": "telemetry.sample",
                "ts_ms": 2,
                "data": {
                    "target": None,
                    "ext": {"mv": 5000, "ma": 15, "mw": 75, "range": "low"},
                    "pd": None,
                },
            },
            {"event": "fault", "ts_ms": 3, "data": {}},
        ]
        path = os.path.join(self.tmpdir, "t2.csv")
        self.assertEqual(write_telemetry_csv(path, events), 1)
        with open(path, newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["ext_mv"], "5000")
        self.assertEqual(rows[0]["ext_range"], "low")
        self.assertEqual(rows[0]["target_mv"], "")
        self.assertEqual(rows[0]["pd_mv"], "")

    def test_legacy_input_key_fallback(self) -> None:
        events = [
            {
                "event": "telemetry.sample",
                "ts_ms": 5,
                "data": {
                    "target": None,
                    "ext": None,
                    "input": {"mv": 5000, "ma": 900, "mw": 4500},
                },
            }
        ]
        path = os.path.join(self.tmpdir, "t3.csv")
        self.assertEqual(write_telemetry_csv(path, events), 1)
        with open(path, newline="", encoding="utf-8") as handle:
            row = next(csv.DictReader(handle))
        self.assertEqual(row["pd_mv"], "5000")
        self.assertEqual(row["pd_ma"], "900")
        self.assertEqual(row["pd_mw"], "4500")
        # Only header when there are no samples.
        path_empty = os.path.join(self.tmpdir, "empty.csv")
        self.assertEqual(write_telemetry_csv(path_empty, []), 0)
        with open(path_empty, newline="", encoding="utf-8") as handle:
            self.assertEqual(len(list(csv.DictReader(handle))), 0)


if __name__ == "__main__":
    unittest.main()
