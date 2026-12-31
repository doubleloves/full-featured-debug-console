"""Tests for YAML recipe loading, validation and execution."""

from __future__ import annotations

import csv
import os
import tempfile
import unittest
from pathlib import Path

import yaml

from udbctl.client import UdbClient
from udbctl.macro import (
    RecipeError,
    RecipeRunError,
    RecipeRunner,
    StepResult,
    load_recipe,
    parse_recipe,
)
from udbctl.transport import simulator_transport

from tests.helpers import EXAMPLES, PACKAGE_ROOT


def recipe_error(test: unittest.TestCase, document, contains: str | None = None):
    with test.assertRaises(RecipeError) as caught:
        parse_recipe(document)
    if contains is not None:
        test.assertIn(contains, str(caught.exception))
    return caught.exception


class RecipeParsingTests(unittest.TestCase):
    def test_minimal_recipe_and_yaml_on_off_coercion(self) -> None:
        document = yaml.safe_load(
            """
            name: coerce
            description: YAML 1.1 on/off handling
            steps:
              - power_target: {state: on, mv: 3300, ilim_ma: 2000}
              - power_ext: {state: off}
              - sim_set: {source: off}
              - assert: {source: off, target_on: true}
            """
        )
        recipe = parse_recipe(document)
        self.assertEqual(recipe.name, "coerce")
        self.assertEqual(recipe.description, "YAML 1.1 on/off handling")
        self.assertEqual(recipe.on_error, "safe_off")
        self.assertEqual(
            [(s.index, s.action) for s in recipe.steps],
            [(1, "power_target"), (2, "power_ext"), (3, "sim_set"), (4, "assert")],
        )
        self.assertEqual(
            recipe.steps[0].args, {"state": "on", "mv": 3300, "ilim_ma": 2000}
        )
        self.assertEqual(recipe.steps[1].args, {"state": "off"})
        self.assertEqual(recipe.steps[2].args, {"source": "off"})
        self.assertEqual(recipe.steps[3].args, {"source": "off", "target_on": True})

    def test_quoted_on_off_still_works(self) -> None:
        document = {
            "steps": [
                {"power_target": {"state": "on"}},
                {"power_ext": {"state": "cycle", "range": "auto", "off_ms": 100}},
                {"telemetry": {"channels": "target,pd", "interval_ms": 50, "duration_ms": 100}},
                {"measure": {"channel": "pd", "duration_ms": 100, "interval_ms": 50}},
            ]
        }
        recipe = parse_recipe(document, default_name="stem")
        self.assertEqual(recipe.name, "stem")
        self.assertEqual(recipe.steps[0].args, {"state": "on"})
        self.assertEqual(
            recipe.steps[1].args,
            {"state": "cycle", "range": "auto", "off_ms": 100},
        )
        self.assertEqual(recipe.steps[2].args["channels"], ["target", "pd"])
        self.assertEqual(recipe.steps[3].args["channel"], "pd")

    def test_description_and_on_error_defaults(self) -> None:
        recipe = parse_recipe(
            {"description": None, "on_error": "keep", "steps": [{"wait": {"ms": 1}}]}
        )
        self.assertEqual(recipe.name, "recipe")
        self.assertEqual(recipe.description, "")
        self.assertEqual(recipe.on_error, "keep")

    def test_load_recipe_file(self) -> None:
        recipe = load_recipe(EXAMPLES / "boot_current.yaml")
        self.assertEqual(recipe.name, "boot_current")
        self.assertEqual(recipe.source, str(EXAMPLES / "boot_current.yaml"))
        self.assertEqual(len(recipe.steps), 10)
        self.assertEqual(recipe.steps[0].action, "power_target")
        self.assertEqual(recipe.steps[0].args["state"], "off")

    def test_shipped_examples_and_demo_parse(self) -> None:
        for name in ("boot_current.yaml", "ext_auto_range.yaml"):
            with self.subTest(name=name):
                recipe = load_recipe(EXAMPLES / name)
                self.assertTrue(recipe.steps)
        demo = load_recipe(PACKAGE_ROOT / "udbctl" / "recipes" / "demo.yaml")
        self.assertEqual(demo.name, "udbctl-sim-demo")
        self.assertIn("sim_set", [s.action for s in demo.steps])

    def test_load_recipe_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = os.path.join(tmp, "missing.yaml")
            with self.assertRaises(RecipeError):
                load_recipe(missing)
            bad_yaml = os.path.join(tmp, "bad.yaml")
            Path(bad_yaml).write_text("steps: [\n", encoding="utf-8")
            with self.assertRaises(RecipeError):
                load_recipe(bad_yaml)
            not_mapping = os.path.join(tmp, "list.yaml")
            Path(not_mapping).write_text("- wait\n", encoding="utf-8")
            with self.assertRaises(RecipeError):
                load_recipe(not_mapping)

    def test_top_level_validation(self) -> None:
        recipe_error(self, None, "mapping")
        recipe_error(self, [], "mapping")
        recipe_error(self, {}, "steps")
        recipe_error(self, {"steps": [], "bogus": 1}, "unknown top-level")
        recipe_error(self, {"steps": [], "name": ""}, "name")
        recipe_error(self, {"steps": [], "description": 3}, "description")
        recipe_error(
            self, {"steps": [{"wait": {"ms": 1}}], "on_error": "explode"}, "on_error"
        )
        recipe_error(self, {"steps": []}, "non-empty")
        recipe_error(self, {"steps": "wait"}, "non-empty")
        recipe_error(self, {"steps": [{"wait": {"ms": 1}, "gpio": {}}]}, "single-key")
        recipe_error(self, {"steps": ["wait"]}, "single-key")
        recipe_error(self, {"steps": [{"wait": "100"}]}, "mapping")

    def test_unsupported_and_unknown_steps(self) -> None:
        for action in (
            "uart",
            "swo",
            "spi",
            "i2c",
            "trigger_out",
            "trigger_wait",
            "run",
        ):
            with self.subTest(action=action):
                exc = recipe_error(
                    self, {"steps": [{action: {}}]}, "documented but not implemented"
                )
                self.assertIn(action, str(exc))
                self.assertIn("step 1", str(exc))
        recipe_error(self, {"steps": [{"teleport": {}}]}, "unknown step type")

    def test_step_validation_errors(self) -> None:
        cases = [
            ({"steps": [{"power_target": {}}]}, "state"),
            ({"steps": [{"power_target": {"state": "bogus"}}]}, "state"),
            ({"steps": [{"power_target": {"state": "on", "mv": 2500}}]}, "mv"),
            ({"steps": [{"power_target": {"state": "on", "ilim_ma": 3001}}]}, "ilim_ma"),
            ({"steps": [{"power_target": {"state": "on", "off_ms": 100}}]}, "off_ms"),
            ({"steps": [{"power_target": {"state": "off", "mv": 3300}}]}, "state 'off'"),
            ({"steps": [{"power_ext": {"state": "on", "off_ms": 100}}]}, "off_ms"),
            ({"steps": [{"power_ext": {"state": "on", "range": "low"}}]}, "range"),
            ({"steps": [{"wait": {}}]}, "ms"),
            ({"steps": [{"wait": {"ms": -1}}]}, "ms"),
            ({"steps": [{"wait": {"ms": 600001}}]}, "ms"),
            ({"steps": [{"boot": {"boot0": 0}}]}, "boot1"),
            ({"steps": [{"boot": {"boot0": 2, "boot1": 0}}]}, "boot0"),
            ({"steps": [{"boot": {"boot0": 0, "boot1": "1"}}]}, "boot1"),
            ({"steps": [{"reset": {}}]}, "ms"),
            ({"steps": [{"reset": {"ms": 0}}]}, "ms"),
            ({"steps": [{"reset": {"ms": 5001}}]}, "ms"),
            ({"steps": [{"buzzer": {}}]}, "ms"),
            ({"steps": [{"buzzer": {"ms": 0}}]}, "ms"),
            ({"steps": [{"buzzer": {"ms": 5001}}]}, "ms"),
            ({"steps": [{"buzzer": {"ms": 100, "hz": 1999}}]}, "hz"),
            ({"steps": [{"buzzer": {"ms": 100, "hz": 4001}}]}, "hz"),
            ({"steps": [{"buzzer": {"ms": 100, "hz": "2700"}}]}, "hz"),
            ({"steps": [{"measure": {"channel": "bogus", "duration_ms": 100}}]}, "channel"),
            ({"steps": [{"measure": {"channel": "target", "duration_ms": 5}}]}, "duration_ms"),
            (
                {"steps": [{"measure": {"channel": "target", "duration_ms": 100, "range": "auto"}}]},
                "range",
            ),
            (
                {"steps": [{"measure": {"channel": "ext", "duration_ms": 100, "interval_ms": 5}}]},
                "interval_ms",
            ),
            (
                {"steps": [{"telemetry": {"channels": ["target"], "interval_ms": 100}}]},
                "duration_ms",
            ),
            (
                {"steps": [{"telemetry": {"channels": ["target"], "interval_ms": 49, "duration_ms": 100}}]},
                "interval_ms",
            ),
            (
                {"steps": [{"telemetry": {"channels": ["bogus"], "interval_ms": 100, "duration_ms": 100}}]},
                "channel",
            ),
            ({"steps": [{"gpio": {"port": "exp"}}]}, "op"),
            ({"steps": [{"gpio": {"op": "config", "port": "exp", "channel": 0}}]}, "dir"),
            ({"steps": [{"gpio": {"op": "config", "port": "exp", "channel": 4, "dir": "out"}}]}, "channel"),
            ({"steps": [{"gpio": {"op": "write", "port": "exp", "channel": 0, "value": 2}}]}, "value"),
            ({"steps": [{"gpio": {"op": "read", "port": "bad"}}]}, "port"),
            ({"steps": [{"gpio": {"op": "read", "value": 1}}]}, "unknown argument"),
            ({"steps": [{"assert": {}}]}, "at least one"),
            ({"steps": [{"assert": {"uart_contains": "ESP-ROM"}}]}, "not supported"),
            ({"steps": [{"assert": {"pwr_good": True}}]}, "not supported"),
            ({"steps": [{"assert": {"trigger": "rising"}}]}, "not supported"),
            ({"steps": [{"assert": {"bogus": 1}}]}, "unknown argument"),
            ({"steps": [{"assert": {"target_on": 1}}]}, "boolean"),
            ({"steps": [{"assert": {"target_mv": 2500}}]}, "target_mv"),
            ({"steps": [{"assert": {"source": "bogus"}}]}, "source"),
            ({"steps": [{"assert": {"current_between_ma": [1]}}]}, "[min, max]"),
            ({"steps": [{"assert": {"current_between_ma": [500, 100]}}]}, "min <= max"),
            ({"steps": [{"assert": {"channel": "target"}}]}, "current_between_ma"),
            ({"steps": [{"sim_set": {"unknown": 1}}]}, "unknown argument"),
            ({"steps": [{"sim_set": {"ext_load_ma": 9000}}]}, "ext_load_ma"),
            ({"steps": [{"sim_set": {"input": {"bogus": 1}}}]}, "unknown argument"),
            ({"steps": [{"sim_set": {"input": {}}}]}, "at least one"),
            ({"steps": [{"sim_set": {"gpio_input": {"exp": [0, 0, 0]}}}]}, "gpio_input"),
        ]
        for document, expected in cases:
            with self.subTest(expected=expected, document=document):
                exc = recipe_error(self, document)
                self.assertIn("step 1", str(exc))
                self.assertIn(expected, str(exc))


class _ClientCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.state_path = os.path.join(self._tmp.name, "sim.json")
        self.tmpdir = self._tmp.name

    def make_client(self, **kwargs) -> UdbClient:
        # Recipes here use the INT target path unless they select EXT via sim_set.
        kwargs.setdefault("source", "int")
        transport = simulator_transport(
            state_file=self.state_path, fresh=True, **kwargs
        )
        client = UdbClient(transport).start()
        self.addCleanup(client.close)
        return client


class RecipeExecutionTests(_ClientCase):
    def test_buzzer_step(self) -> None:
        recipe = parse_recipe(
            {
                "steps": [
                    {"buzzer": {"ms": 120}},
                    {"buzzer": {"ms": 80, "hz": 3000}},
                ]
            }
        )
        client = self.make_client()
        results = RecipeRunner(client, recipe).run()
        self.assertEqual(results[0].result, {"ms": 120, "hz": 2700})
        self.assertEqual(results[1].result, {"ms": 80, "hz": 3000})

    def test_boot_and_reset_steps(self) -> None:
        recipe = parse_recipe(
            {
                "steps": [
                    {"boot": {"boot0": 1, "boot1": 0}},
                    {"reset": {"ms": 50}},
                    {"boot": {"boot0": 0, "boot1": 1}},
                ]
            }
        )
        client = self.make_client()
        results = RecipeRunner(client, recipe).run()
        self.assertEqual(results[0].result, {"boot0": 1, "boot1": 0})
        self.assertEqual(results[1].result, {"ms": 50})
        self.assertEqual(results[2].result, {"boot0": 0, "boot1": 1})
        self.assertEqual(client.request("info")["boot"], {"boot0": False, "boot1": True})

    def test_full_flow(self) -> None:
        measure_csv = os.path.join(self.tmpdir, "target.csv")
        telemetry_csv = os.path.join(self.tmpdir, "telemetry.csv")
        document = {
            "name": "full_flow",
            "steps": [
                {"sim_set": {"source": "int", "target_load_ma": 120, "ext_load_ma": 15}},
                {"power_target": {"state": "off"}},
                {"power_target": {"state": "on", "mv": 3300, "ilim_ma": 2000}},
                {"gpio": {"op": "config", "port": "exp", "channel": 0, "dir": "out"}},
                {"gpio": {"op": "write", "port": "exp", "channel": 0, "value": 1}},
                {"gpio": {"op": "read", "port": "exp"}},
                {
                    "measure": {
                        "channel": "target",
                        "duration_ms": 60,
                        "interval_ms": 20,
                        "file": measure_csv,
                    }
                },
                {
                    "telemetry": {
                        "channels": ["target", "input"],
                        "interval_ms": 50,
                        "duration_ms": 160,
                        "file": telemetry_csv,
                    }
                },
                {
                    "assert": {
                        "source": "int",
                        "target_on": True,
                        "target_mv": 3300,
                        "channel": "target",
                        "current_between_ma": [50, 200],
                    }
                },
                {"power_target": {"state": "off"}},
                {"sim_set": {"source": "ext"}},
                {"power_ext": {"state": "on", "range": "auto"}},
                {"measure": {"channel": "ext", "duration_ms": 250, "interval_ms": 50}},
                {
                    "assert": {
                        "source": "ext",
                        "ext_on": True,
                        "ext_range": "low",
                        "ext_range_mode": "auto",
                    }
                },
                {"power_ext": {"state": "off"}},
                {"sim_set": {"source": "int"}},
            ],
        }
        recipe = parse_recipe(document)
        client = self.make_client()
        seen: list[StepResult] = []
        runner = RecipeRunner(client, recipe, on_step=lambda step, total: seen.append(step))
        results = runner.run()
        self.assertEqual(len(results), 16)
        self.assertEqual(len(seen), 16)
        self.assertTrue(all(step.ok for step in results))
        self.assertEqual([step.index for step in results], list(range(1, 17)))

        self.assertEqual(results[2].result["on"], True)
        self.assertEqual(results[5].result, {"port": "exp", "values": [1, 0, 0, 0]})
        measure = results[6].result
        self.assertEqual(measure["avg"], {"mv": 3300, "ma": 120, "mw": 396})
        self.assertEqual(measure["samples"], 3)  # ceil(60/20) = 3
        self.assertEqual(results[6].file, measure_csv)
        with open(measure_csv, newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["channel"], "target")
        self.assertEqual(rows[0]["samples"], "3")
        self.assertEqual(rows[0]["avg_ma"], "120")
        self.assertEqual(rows[0]["range"], "")
        self.assertEqual(rows[0]["range_switches"], "")

        telemetry = results[7].result
        self.assertGreaterEqual(telemetry["count"], 2)
        self.assertNotIn("samples", telemetry)
        self.assertEqual(results[7].file, telemetry_csv)
        with open(telemetry_csv, newline="", encoding="utf-8") as handle:
            telemetry_rows = list(csv.DictReader(handle))
        self.assertEqual(len(telemetry_rows), telemetry["count"])
        self.assertEqual(telemetry_rows[0]["target_mv"], "3300")
        self.assertEqual(telemetry_rows[0]["target_ma"], "120")
        self.assertEqual(telemetry_rows[0]["pd_mv"], "15000")
        self.assertEqual(telemetry_rows[0]["pd_ma"], "500")
        self.assertEqual(telemetry_rows[0]["pd_mw"], "7500")
        self.assertNotIn("input_mv", telemetry_rows[0])

        self.assertEqual(results[8].result["observed"]["target_mv"], 3300)
        self.assertEqual(results[8].result["observed"]["avg_ma"], 120)
        ext_measure = results[12].result
        self.assertEqual(ext_measure["avg"], {"mv": 5000, "ma": 15, "mw": 75})
        self.assertEqual(ext_measure["samples"], 5)  # ceil(250/50)
        self.assertEqual(ext_measure["range"], "low")
        self.assertEqual(ext_measure["range_switches"], 1)
        self.assertEqual(results[13].result["observed"]["ext_range"], "low")

        info = client.request("info")
        self.assertEqual(info["source"], "int")
        self.assertFalse(info["target"]["on"])
        self.assertFalse(info["ext"]["on"])
        self.assertEqual(info["telemetry"]["active"], False)

    def test_telemetry_without_file_returns_samples(self) -> None:
        recipe = parse_recipe(
            {
                "steps": [
                    {
                        "telemetry": {
                            "channels": ["target"],
                            "interval_ms": 50,
                            "duration_ms": 130,
                        }
                    }
                ]
            }
        )
        client = self.make_client()
        results = RecipeRunner(client, recipe).run()
        result = results[0].result
        self.assertIsInstance(result["samples"], list)
        self.assertEqual(result["count"], len(result["samples"]))
        self.assertGreaterEqual(result["count"], 1)
        for event in result["samples"]:
            self.assertEqual(event["event"], "telemetry.sample")
            self.assertEqual(event["data"]["target"], {"mv": 0, "ma": 0, "mw": 0})
            self.assertIsNone(event["data"]["pd"])
            self.assertIsNone(event["data"]["ext"])
            self.assertNotIn("input", event["data"])
        self.assertIsNone(results[0].file)

    def test_ilim_only_uses_current_voltage_and_cycle(self) -> None:
        recipe = parse_recipe(
            {
                "steps": [
                    {"power_target": {"state": "on", "ilim_ma": 1500}},
                    {
                        "assert": {
                            "target_on": True,
                            "target_ilim_ma": 1500,
                            "target_mv": 3300,
                        }
                    },
                    {"power_target": {"state": "cycle", "off_ms": 50, "settle_ms": 0}},
                    {"assert": {"target_on": True}},
                    {"power_target": {"state": "off"}},
                ]
            }
        )
        client = self.make_client()
        results = RecipeRunner(client, recipe).run()
        self.assertEqual(results[0].result["mv"], 3300)
        self.assertEqual(results[0].result["ilim_ma"], 1500)
        # Real sleeps may overshoot; cycle reports actual elapsed off_ms (>=50).
        self.assertGreaterEqual(results[2].result["off_ms"], 50)
        self.assertLess(results[2].result["off_ms"], 500)
        self.assertTrue(results[2].result["on"])
        self.assertFalse(results[4].result["on"])

    def test_wait_uses_injected_sleep(self) -> None:
        recipe = parse_recipe({"steps": [{"wait": {"ms": 25}}]})
        client = self.make_client()
        slept: list[float] = []
        runner = RecipeRunner(client, recipe, sleep=slept.append)
        results = runner.run()
        self.assertEqual(slept, [0.025])
        self.assertEqual(results[0].result, {"waited_ms": 25})
        self.assertIsNone(results[0].error)

    def test_power_target_on_while_on_with_setpoint_fails(self) -> None:
        recipe = parse_recipe(
            {
                "steps": [
                    {"power_target": {"state": "on"}},
                    {"power_target": {"state": "on", "mv": 5000}},
                    {"power_target": {"state": "off"}},
                ]
            }
        )
        client = self.make_client()
        with self.assertRaises(RecipeRunError) as caught:
            RecipeRunner(client, recipe).run()
        exc = caught.exception
        self.assertEqual(exc.failed_step.index, 2)
        self.assertEqual(exc.failed_step.action, "power_target")
        self.assertEqual(exc.failed_step.error["code"], "E_STATE")
        self.assertEqual([r.index for r in exc.results], [1, 2])
        self.assertTrue(exc.safe_off_attempted)
        self.assertEqual(exc.safe_off_errors, [])
        # The failed step caused a safe-off, so the target is off afterwards.
        self.assertFalse(client.request("info")["target"]["on"])

    def test_assert_failure_safe_off(self) -> None:
        recipe = parse_recipe(
            {
                "name": "bad_assert",
                "steps": [
                    {"power_target": {"state": "on"}},
                    {"assert": {"target_mv": 5000}},
                    {"power_target": {"state": "off"}},
                ],
            }
        )
        client = self.make_client()
        seen: list[StepResult] = []
        with self.assertRaises(RecipeRunError) as caught:
            RecipeRunner(
                client, recipe, on_step=lambda step, total: seen.append(step)
            ).run()
        exc = caught.exception
        self.assertEqual(exc.failed_step.index, 2)
        self.assertEqual(exc.failed_step.action, "assert")
        self.assertEqual(exc.failed_step.error["code"], "E_ASSERT")
        self.assertIn("expected 5000", exc.failed_step.error["message"])
        self.assertIn("observed 3300", exc.failed_step.error["message"])
        self.assertEqual(len(exc.results), 2)
        self.assertEqual(len(seen), 2)
        self.assertTrue(exc.safe_off_attempted)
        self.assertEqual(exc.safe_off_errors, [])
        self.assertFalse(client.request("info")["target"]["on"])

    def test_safe_off_happens_before_failure_reporter(self) -> None:
        recipe = parse_recipe(
            {
                "steps": [
                    {"power_target": {"state": "on"}},
                    {"assert": {"target_mv": 5000}},
                ]
            }
        )
        client = self.make_client()

        def reporter(step: StepResult, total: int) -> None:
            if not step.ok:
                raise RuntimeError("reporter failed")

        with self.assertRaises(RuntimeError):
            RecipeRunner(client, recipe, on_step=reporter).run()
        # Safe-off was already sent before the reporter raised.
        self.assertFalse(client.request("info")["target"]["on"])

    def test_assert_current_failure_safe_off(self) -> None:
        recipe = parse_recipe(
            {
                "steps": [
                    {"power_target": {"state": "on"}},
                    {
                        "assert": {
                            "channel": "target",
                            "current_between_ma": [500, 1000],
                        }
                    },
                ]
            }
        )
        client = self.make_client()
        with self.assertRaises(RecipeRunError) as caught:
            RecipeRunner(client, recipe).run()
        error = caught.exception.failed_step.error
        self.assertEqual(error["code"], "E_ASSERT")
        self.assertIn("expected 500..1000", error["message"])
        self.assertIn("observed 120", error["message"])
        self.assertFalse(client.request("info")["target"]["on"])

    def test_keep_power_on_error_flag(self) -> None:
        recipe = parse_recipe(
            {
                "steps": [
                    {"power_target": {"state": "on"}},
                    {"assert": {"target_mv": 5000}},
                ]
            }
        )
        client = self.make_client()
        with self.assertRaises(RecipeRunError) as caught:
            RecipeRunner(client, recipe, keep_power_on_error=True).run()
        exc = caught.exception
        self.assertTrue(exc.failed_step.error["code"] == "E_ASSERT")
        self.assertFalse(exc.safe_off_attempted)
        self.assertEqual(exc.safe_off_errors, [])
        self.assertTrue(client.request("info")["target"]["on"])
        client.request("power.target.off")

    def test_recipe_on_error_keep(self) -> None:
        recipe = parse_recipe(
            {
                "on_error": "keep",
                "steps": [
                    {"power_target": {"state": "on"}},
                    {"assert": {"target_on": False}},
                ],
            }
        )
        client = self.make_client()
        with self.assertRaises(RecipeRunError) as caught:
            RecipeRunner(client, recipe).run()
        self.assertFalse(caught.exception.safe_off_attempted)
        self.assertTrue(client.request("info")["target"]["on"])
        client.request("power.target.off")

    def test_extension_failure_safe_off_turns_ext_off(self) -> None:
        recipe = parse_recipe(
            {
                "steps": [
                    {"sim_set": {"source": "ext"}},
                    {"power_ext": {"state": "on"}},
                    {"assert": {"source": "int"}},
                ]
            }
        )
        client = self.make_client()
        with self.assertRaises(RecipeRunError) as caught:
            RecipeRunner(client, recipe).run()
        self.assertEqual(caught.exception.failed_step.action, "assert")
        info = client.request("info")
        self.assertFalse(info["ext"]["on"])
        self.assertFalse(info["target"]["on"])


if __name__ == "__main__":
    unittest.main()
