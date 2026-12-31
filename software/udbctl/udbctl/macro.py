"""YAML recipe (host macro) loading, validation and execution.

The documented v0.5 recipe format uses ``name`` + ``steps`` where each step is a
single-key mapping (``- power_target: {...}``). This module implements the host
side subset that maps onto the core UDB-CTL commands plus host-side waits,
assertions, CSV capture and the simulator-only ``sim_set`` step.

Supported steps
---------------
``power_target``, ``power_ext``, ``boot``, ``reset``, ``buzzer``, ``wait``,
``measure``, ``telemetry``, ``gpio``, ``assert``, ``sim_set``.

Steps documented in v0.5 but not implemented by this milestone (``uart``,
``swo``, ``spi``, ``i2c``, ``trigger_out``, ``trigger_wait``, ``run``) are
rejected during validation, before any device command is sent.
Notably ``run`` (host shell command) is intentionally not implemented; use the
CLI ``raw``/shell directly if a recipe needs it.

All steps are validated before the recipe runs. On a runtime failure the runner
stops at the failing step and, by default, attempts to turn the target and
external supply outputs off (``on_error: safe_off``); set top-level
``on_error: keep`` or pass ``--keep-power-on-error`` to leave outputs as they
are. File paths in ``file`` fields are resolved relative to the current working
directory, like CLI ``--csv`` paths.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping

import yaml

from .client import UdbClient, UdbError
from .operations import (
    collect_telemetry,
    measure_channel,
    timeout_for_command,
)
from .protocol import (
    E_ARG,
    E_RANGE,
    ProtocolError,
    normalize_channel,
    normalize_channels,
    reject_unknown_keys,
    require_enum,
    require_int,
    require_str,
)
from .reporting import (
    flatten_measure_result,
    write_measure_csv,
    write_telemetry_csv,
)
from .simulator import (
    BUZZER_HZ_MAX,
    BUZZER_HZ_MIN,
    BUZZER_MS_MAX,
    EXT_LOAD_SIM_MAX_MA,
    EXT_SUPPLY_MAX_MV,
    EXTERNAL_VTREF_MAX_MV,
    GPIO_CHANNELS,
    GPIO_PORTS,
    INPUT_ACTIVES,
    INPUT_MA_MAX,
    INPUT_MV_MAX,
    SIM_SET_KEYS,
    SOURCE_CHOICES,
    TARGET_ILIM_MAX,
    TARGET_ILIM_MIN,
    TARGET_LOAD_SIM_MAX_MA,
    TARGET_MV_CHOICES,
)

SUPPORTED_STEPS = (
    "power_target",
    "power_ext",
    "boot",
    "reset",
    "buzzer",
    "wait",
    "measure",
    "telemetry",
    "gpio",
    "assert",
    "sim_set",
)
KNOWN_UNSUPPORTED_STEPS = (
    "uart",
    "swo",
    "spi",
    "i2c",
    "trigger_out",
    "trigger_wait",
    "run",
)

TELEMETRY_DURATION_MAX_MS = 3_600_000
WAIT_MAX_MS = 600_000
ASSERT_UNSUPPORTED_FIELDS = ("uart_contains", "pwr_good", "trigger")


class RecipeError(Exception):
    """Invalid recipe document or unsupported step."""


class StepFailure(Exception):
    """Host-side step failure (e.g. assertion or malformed device reply)."""

    def __init__(self, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


@dataclass
class RecipeStep:
    index: int
    action: str
    args: dict[str, Any]


@dataclass
class Recipe:
    name: str
    description: str
    steps: list[RecipeStep]
    on_error: str = "safe_off"
    source: str | None = None


@dataclass
class StepResult:
    index: int
    action: str
    args: dict[str, Any]
    ok: bool
    result: Any = None
    error: dict[str, str] | None = None
    file: str | None = None


class RecipeRunError(Exception):
    """A recipe step failed at runtime."""

    def __init__(
        self,
        message: str,
        *,
        failed_step: StepResult,
        results: list[StepResult],
        safe_off_attempted: bool,
        safe_off_errors: list[str],
    ) -> None:
        super().__init__(message)
        self.failed_step = failed_step
        self.results = results
        self.safe_off_attempted = safe_off_attempted
        self.safe_off_errors = safe_off_errors


# ---------------------------------------------------------------------------
# Loading / validation
# ---------------------------------------------------------------------------


def load_recipe(path: str | Path) -> Recipe:
    """Load and validate a YAML recipe file."""

    recipe_path = Path(path)
    try:
        text = recipe_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise RecipeError(f"cannot read recipe {str(recipe_path)!r}: {exc}") from None
    try:
        document = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise RecipeError(f"invalid YAML in {str(recipe_path)!r}: {exc}") from None
    return parse_recipe(
        document,
        default_name=recipe_path.stem,
        source=str(recipe_path),
    )


def parse_recipe(
    document: Any,
    *,
    default_name: str = "recipe",
    source: str | None = None,
) -> Recipe:
    """Validate an already-loaded YAML document (mapping) into a Recipe."""

    if not isinstance(document, dict):
        raise RecipeError("recipe must be a YAML mapping with 'name' and 'steps'")
    allowed_top = {"name", "description", "steps", "on_error"}
    unknown_top = sorted(set(document) - allowed_top)
    if unknown_top:
        raise RecipeError(
            "unknown top-level key(s): " + ", ".join(unknown_top)
        )
    name = document.get("name", default_name)
    if not isinstance(name, str) or not name.strip():
        raise RecipeError("recipe 'name' must be a non-empty string")
    description = document.get("description", "")
    if description is None:
        description = ""
    if not isinstance(description, str):
        raise RecipeError("recipe 'description' must be a string")
    on_error = document.get("on_error", "safe_off")
    if on_error not in ("safe_off", "keep"):
        raise RecipeError("recipe 'on_error' must be 'safe_off' or 'keep'")

    raw_steps = document.get("steps")
    if not isinstance(raw_steps, list) or not raw_steps:
        raise RecipeError("recipe 'steps' must be a non-empty list")

    steps: list[RecipeStep] = []
    for index, item in enumerate(raw_steps, start=1):
        if not isinstance(item, dict) or len(item) != 1:
            raise RecipeError(
                f"step {index}: each step must be a single-key mapping, e.g. "
                "- power_target: {state: on}"
            )
        action, raw_args = next(iter(item.items()))
        if not isinstance(action, str):
            raise RecipeError(f"step {index}: step type must be a string")
        if action in KNOWN_UNSUPPORTED_STEPS:
            raise RecipeError(
                f"step {index}: step type '{action}' is documented but not "
                "implemented by this host milestone; supported step types: "
                + ", ".join(SUPPORTED_STEPS)
            )
        if action not in SUPPORTED_STEPS:
            raise RecipeError(
                f"step {index}: unknown step type {action!r}; supported step "
                "types: " + ", ".join(SUPPORTED_STEPS)
            )
        if raw_args is None:
            raw_args = {}
        if not isinstance(raw_args, dict):
            raise RecipeError(
                f"step {index} ({action}): arguments must be a mapping"
            )
        try:
            args = _validate_step_args(action, raw_args)
        except ProtocolError as exc:
            raise RecipeError(
                f"step {index} ({action}): {exc.message}"
            ) from None
        steps.append(RecipeStep(index=index, action=action, args=args))

    return Recipe(
        name=name,
        description=description,
        steps=steps,
        on_error=on_error,
        source=source,
    )


def _normalize_recipe_channels(value: Any) -> list[str]:
    if isinstance(value, str):
        value = [part.strip() for part in value.split(",") if part.strip()]
    return normalize_channels(value)


def _require_on_off_enum(
    args: Mapping[str, Any], name: str, allowed: tuple[str, ...]
) -> str:
    """Like ``require_enum`` but tolerates YAML 1.1 ``on``/``off`` booleans.

    PyYAML follows YAML 1.1, so the unquoted ``state: off`` shown in the
    protocol documentation arrives as ``False``. Recipes are expected to write
    the natural unquoted form, so map ``True`` -> ``on`` and ``False`` -> ``off``
    when the field accepts those names. Quoted strings work unchanged.
    """

    if name in args and isinstance(args[name], bool):
        mapped = "on" if args[name] else "off"
        if mapped in allowed:
            return mapped
    return require_enum(args, name, allowed)


def _validate_step_args(action: str, args: Mapping[str, Any]) -> dict[str, Any]:
    if action == "power_target":
        reject_unknown_keys(args, ("state", "mv", "ilim_ma", "off_ms", "settle_ms"))
        state = _require_on_off_enum(args, "state", ("on", "off", "cycle"))
        out: dict[str, Any] = {"state": state}
        if "mv" in args or "ilim_ma" in args:
            if state == "off":
                raise ProtocolError(
                    E_ARG, "'mv'/'ilim_ma' are not valid with state 'off'"
                )
            if "mv" in args:
                mv = require_int(args, "mv")
                if mv not in TARGET_MV_CHOICES:
                    raise ProtocolError(
                        E_RANGE, "argument 'mv' must be one of: 1800, 3300, 5000"
                    )
                out["mv"] = mv
            if "ilim_ma" in args:
                out["ilim_ma"] = require_int(
                    args,
                    "ilim_ma",
                    minimum=TARGET_ILIM_MIN,
                    maximum=TARGET_ILIM_MAX,
                )
        if "off_ms" in args:
            if state != "cycle":
                raise ProtocolError(
                    E_ARG, "'off_ms' is only valid with state 'cycle'"
                )
            out["off_ms"] = require_int(
                args, "off_ms", minimum=50, maximum=5000
            )
        if "settle_ms" in args:
            if state != "cycle":
                raise ProtocolError(
                    E_ARG, "'settle_ms' is only valid with state 'cycle'"
                )
            out["settle_ms"] = require_int(
                args, "settle_ms", minimum=0, maximum=2000
            )
        return out

    if action == "power_ext":
        reject_unknown_keys(args, ("state", "range", "off_ms"))
        state = _require_on_off_enum(args, "state", ("on", "off", "cycle"))
        out = {"state": state}
        if "range" in args:
            out["range"] = require_enum(args, "range", ("auto", "high"))
        if "off_ms" in args:
            if state != "cycle":
                raise ProtocolError(
                    E_ARG, "'off_ms' is only valid with state 'cycle'"
                )
            out["off_ms"] = require_int(
                args, "off_ms", minimum=50, maximum=5000
            )
        return out

    if action == "boot":
        reject_unknown_keys(args, ("boot0", "boot1"))
        return {
            "boot0": require_int(args, "boot0", minimum=0, maximum=1),
            "boot1": require_int(args, "boot1", minimum=0, maximum=1),
        }

    if action == "reset":
        reject_unknown_keys(args, ("ms",))
        return {"ms": require_int(args, "ms", minimum=1, maximum=5000)}

    if action == "buzzer":
        reject_unknown_keys(args, ("ms", "hz"))
        out = {"ms": require_int(args, "ms", minimum=1, maximum=BUZZER_MS_MAX)}
        if "hz" in args:
            out["hz"] = require_int(
                args, "hz", minimum=BUZZER_HZ_MIN, maximum=BUZZER_HZ_MAX
            )
        return out

    if action == "wait":
        reject_unknown_keys(args, ("ms",))
        return {
            "ms": require_int(args, "ms", minimum=0, maximum=WAIT_MAX_MS)
        }

    if action == "measure":
        reject_unknown_keys(
            args, ("channel", "duration_ms", "interval_ms", "file", "range")
        )
        if "channel" not in args:
            raise ProtocolError(E_ARG, "missing required argument 'channel'")
        channel = normalize_channel(args["channel"])
        out = {
            "channel": channel,
            "duration_ms": require_int(
                args, "duration_ms", minimum=10, maximum=60000
            ),
        }
        if "interval_ms" in args:
            out["interval_ms"] = require_int(
                args, "interval_ms", minimum=10, maximum=1000
            )
        if "range" in args:
            if channel != "ext":
                raise ProtocolError(
                    E_ARG, "'range' is only valid for channel 'ext'"
                )
            out["range"] = require_enum(args, "range", ("auto", "high"))
        if "file" in args:
            out["file"] = require_str(args, "file")
        return out

    if action == "telemetry":
        reject_unknown_keys(
            args, ("channels", "interval_ms", "duration_ms", "file")
        )
        if "channels" not in args:
            raise ProtocolError(E_ARG, "missing required argument 'channels'")
        channels = _normalize_recipe_channels(args["channels"])
        out = {
            "channels": channels,
            "interval_ms": require_int(
                args, "interval_ms", minimum=50, maximum=1000
            ),
            "duration_ms": require_int(
                args, "duration_ms", minimum=10, maximum=TELEMETRY_DURATION_MAX_MS
            ),
        }
        if "file" in args:
            out["file"] = require_str(args, "file")
        return out

    if action == "gpio":
        if "op" not in args:
            raise ProtocolError(E_ARG, "missing required argument 'op'")
        op = require_enum(args, "op", ("config", "write", "read"))
        if op == "config":
            reject_unknown_keys(args, ("op", "port", "channel", "dir"))
            return {
                "op": op,
                "port": require_enum(args, "port", GPIO_PORTS),
                "channel": require_int(
                    args, "channel", minimum=0, maximum=GPIO_CHANNELS - 1
                ),
                "dir": require_enum(args, "dir", ("in", "out")),
            }
        if op == "write":
            reject_unknown_keys(args, ("op", "port", "channel", "value"))
            return {
                "op": op,
                "port": require_enum(args, "port", GPIO_PORTS),
                "channel": require_int(
                    args, "channel", minimum=0, maximum=GPIO_CHANNELS - 1
                ),
                "value": require_int(args, "value", minimum=0, maximum=1),
            }
        reject_unknown_keys(args, ("op", "port"))
        port = require_enum(args, "port", GPIO_PORTS, default=None)
        out = {"op": op}
        if port is not None:
            out["port"] = port
        return out

    if action == "assert":
        for field_name in ASSERT_UNSUPPORTED_FIELDS:
            if field_name in args:
                raise ProtocolError(
                    E_ARG,
                    f"'assert.{field_name}' is not supported by the host recipe "
                    "runner (supported: state fields and current_between_ma)",
                )
        allowed = {
            "source",
            "target_on",
            "target_mv",
            "target_ilim_ma",
            "ext_on",
            "ext_range",
            "ext_range_mode",
            "input_active",
            "telemetry_active",
            "channel",
            "current_between_ma",
        }
        reject_unknown_keys(args, allowed)
        if not args:
            raise ProtocolError(E_ARG, "assert requires at least one condition")
        out = {}
        if "source" in args:
            out["source"] = _require_on_off_enum(args, "source", SOURCE_CHOICES)
        for bool_key in ("target_on", "ext_on", "telemetry_active"):
            if bool_key in args:
                value = args[bool_key]
                if not isinstance(value, bool):
                    raise ProtocolError(
                        E_ARG, f"argument '{bool_key}' must be a boolean"
                    )
                out[bool_key] = value
        if "target_mv" in args:
            value = require_int(args, "target_mv")
            if value not in TARGET_MV_CHOICES:
                raise ProtocolError(
                    E_RANGE, "argument 'target_mv' must be one of: 1800, 3300, 5000"
                )
            out["target_mv"] = value
        if "target_ilim_ma" in args:
            out["target_ilim_ma"] = require_int(
                args,
                "target_ilim_ma",
                minimum=TARGET_ILIM_MIN,
                maximum=TARGET_ILIM_MAX,
            )
        if "ext_range" in args:
            out["ext_range"] = require_enum(args, "ext_range", ("low", "high"))
        if "ext_range_mode" in args:
            out["ext_range_mode"] = require_enum(
                args, "ext_range_mode", ("auto", "high")
            )
        if "input_active" in args:
            out["input_active"] = require_enum(
                args, "input_active", INPUT_ACTIVES
            )
        if "current_between_ma" in args:
            pair = args["current_between_ma"]
            if not isinstance(pair, (list, tuple)) or len(pair) != 2:
                raise ProtocolError(
                    E_ARG, "argument 'current_between_ma' must be [min, max]"
                )
            low = require_int({"v": pair[0]}, "v", minimum=0)
            high = require_int({"v": pair[1]}, "v", minimum=0)
            if low > high:
                raise ProtocolError(
                    E_ARG, "argument 'current_between_ma' requires min <= max"
                )
            out["current_between_ma"] = [low, high]
            out["channel"] = normalize_channel(args.get("channel", "target"))
        elif "channel" in args:
            raise ProtocolError(
                E_ARG, "'channel' is only valid with 'current_between_ma'"
            )
        return out

    if action == "sim_set":
        reject_unknown_keys(args, SIM_SET_KEYS)
        out = {}
        if "source" in args:
            out["source"] = _require_on_off_enum(args, "source", SOURCE_CHOICES)
        ranges = {
            "target_load_ma": (0, TARGET_LOAD_SIM_MAX_MA),
            "ext_load_ma": (0, EXT_LOAD_SIM_MAX_MA),
            "ext_supply_mv": (0, EXT_SUPPLY_MAX_MV),
            "external_vtref_mv": (0, EXTERNAL_VTREF_MAX_MV),
        }
        for key, (low, high) in ranges.items():
            if key in args:
                out[key] = require_int(args, key, minimum=low, maximum=high)
        if "input" in args:
            input_args = args["input"]
            if not isinstance(input_args, dict):
                raise ProtocolError(E_ARG, "argument 'input' must be a mapping")
            reject_unknown_keys(input_args, ("active", "mv", "ma"))
            if not input_args:
                raise ProtocolError(
                    E_ARG, "argument 'input' must set at least one of active/mv/ma"
                )
            out_input: dict[str, Any] = {}
            if "active" in input_args:
                out_input["active"] = require_enum(
                    input_args, "active", INPUT_ACTIVES
                )
            if "mv" in input_args:
                out_input["mv"] = require_int(
                    input_args, "mv", minimum=0, maximum=INPUT_MV_MAX
                )
            if "ma" in input_args:
                out_input["ma"] = require_int(
                    input_args, "ma", minimum=0, maximum=INPUT_MA_MAX
                )
            out["input"] = out_input
        if "gpio_input" in args:
            gpio_args = args["gpio_input"]
            if not isinstance(gpio_args, dict):
                raise ProtocolError(
                    E_ARG, "argument 'gpio_input' must be a mapping"
                )
            out_gpio: dict[str, list[int]] = {}
            for port, levels in gpio_args.items():
                if port not in GPIO_PORTS:
                    raise ProtocolError(
                        E_ARG, f"argument 'gpio_input' has unknown port {port!r}"
                    )
                if not isinstance(levels, list) or len(levels) != GPIO_CHANNELS:
                    raise ProtocolError(
                        E_ARG,
                        f"argument 'gpio_input.{port}' must be a list of "
                        f"{GPIO_CHANNELS} integers (0/1)",
                    )
                for level in levels:
                    if (
                        not isinstance(level, int)
                        or isinstance(level, bool)
                        or level not in (0, 1)
                    ):
                        raise ProtocolError(
                            E_ARG,
                            f"argument 'gpio_input.{port}' values must be 0 or 1",
                        )
                out_gpio[port] = [int(v) for v in levels]
            out["gpio_input"] = out_gpio
        return out

    # Unreachable: parse_recipe filters unsupported/unknown actions first.
    raise ProtocolError(E_ARG, f"unsupported step type {action!r}")


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------


class RecipeRunner:
    """Execute a validated :class:`Recipe` against a connected client."""

    def __init__(
        self,
        client: UdbClient,
        recipe: Recipe,
        *,
        keep_power_on_error: bool = False,
        on_step: Callable[[StepResult, int], None] | None = None,
        on_frame: Callable[[Mapping[str, Any]], None] | None = None,
        sleep: Callable[[float], None] | None = None,
    ) -> None:
        self.client = client
        self.recipe = recipe
        self.keep_power_on_error = keep_power_on_error
        self.on_step = on_step
        self.on_frame = on_frame
        self._sleep = sleep if sleep is not None else time.sleep
        self.results: list[StepResult] = []

    def run(self) -> list[StepResult]:
        safe_off_enabled = (
            not self.keep_power_on_error and self.recipe.on_error == "safe_off"
        )
        total = len(self.recipe.steps)
        for step in self.recipe.steps:
            try:
                result, file = self._execute(step)
            except Exception as exc:  # noqa: BLE001 - mapped to a step error below
                if isinstance(exc, (UdbError, StepFailure)):
                    code, message = exc.code, exc.message
                elif isinstance(exc, OSError):
                    code, message = "E_IO", str(exc)
                else:
                    code, message = "E_HOST", str(exc)
                step_result = StepResult(
                    index=step.index,
                    action=step.action,
                    args=dict(step.args),
                    ok=False,
                    error={"code": code, "message": message},
                )
                self.results.append(step_result)
                # Enter the safe state *before* reporting the failure: a broken
                # stdout/pipe in the reporter must not prevent outputs from
                # being turned off.
                safe_off_errors = self._safe_off() if safe_off_enabled else []
                if self.on_step is not None:
                    self.on_step(step_result, total)
                raise RecipeRunError(
                    f"step {step.index} ({step.action}) failed: {code}: {message}",
                    failed_step=step_result,
                    results=self.results,
                    safe_off_attempted=safe_off_enabled,
                    safe_off_errors=safe_off_errors,
                ) from exc

            step_result = StepResult(
                index=step.index,
                action=step.action,
                args=dict(step.args),
                ok=True,
                result=result,
                file=file,
            )
            self.results.append(step_result)
            if self.on_step is not None:
                self.on_step(step_result, total)
        return self.results

    # -- step execution -------------------------------------------------

    def _call(self, cmd: str, args: Mapping[str, Any] | None = None) -> dict[str, Any]:
        return self.client.call(cmd, args, timeout=timeout_for_command(cmd, args))

    def _execute(
        self, step: RecipeStep
    ) -> tuple[Any, str | None]:
        action = step.action
        args = step.args

        if action == "power_target":
            state = args["state"]
            if "mv" in args or "ilim_ma" in args:
                set_args: dict[str, Any] = {}
                if "mv" in args:
                    set_args["mv"] = args["mv"]
                else:
                    info = self.client.request(
                        "info", timeout=timeout_for_command("info")
                    )
                    target = info.get("target") if isinstance(info, dict) else None
                    if not isinstance(target, dict) or "mv" not in target:
                        raise StepFailure(
                            "E_HOST",
                            "ilim_ma was given without mv and device info has "
                            "no target.mv; specify mv explicitly",
                        )
                    set_args["mv"] = target["mv"]
                if "ilim_ma" in args:
                    set_args["ilim_ma"] = args["ilim_ma"]
                self._call("power.target.set", set_args)
            if state == "on":
                response = self._call("power.target.on", {})
            elif state == "off":
                response = self._call("power.target.off", {})
            else:
                cycle_args: dict[str, Any] = {}
                if "off_ms" in args:
                    cycle_args["off_ms"] = args["off_ms"]
                if "settle_ms" in args:
                    cycle_args["settle_ms"] = args["settle_ms"]
                response = self._call("power.target.cycle", cycle_args)
            return response.get("result"), None

        if action == "power_ext":
            if "range" in args:
                self._call("power.ext.range.set", {"mode": args["range"]})
            state = args["state"]
            if state == "on":
                response = self._call("power.ext.on", {})
            elif state == "off":
                response = self._call("power.ext.off", {})
            else:
                cycle_args = {}
                if "off_ms" in args:
                    cycle_args["off_ms"] = args["off_ms"]
                response = self._call("power.ext.cycle", cycle_args)
            return response.get("result"), None

        if action == "boot":
            response = self._call(
                "boot.set",
                {"boot0": args["boot0"], "boot1": args["boot1"]},
            )
            return response.get("result"), None

        if action == "reset":
            response = self._call("reset.pulse", {"ms": args["ms"]})
            return response.get("result"), None

        if action == "buzzer":
            call_args: dict[str, Any] = {"ms": args["ms"]}
            if "hz" in args:
                call_args["hz"] = args["hz"]
            response = self._call("buzzer.beep", call_args)
            return response.get("result"), None

        if action == "wait":
            ms = args["ms"]
            if ms:
                self._sleep(ms / 1000.0)
            return {"waited_ms": ms}, None

        if action == "measure":
            outcome = measure_channel(
                self.client,
                channel=args["channel"],
                duration_ms=args["duration_ms"],
                interval_ms=args.get("interval_ms"),
                range_mode=args.get("range"),
            )
            file_path = args.get("file")
            if file_path:
                write_measure_csv(file_path, outcome.result)
            return outcome.result, file_path

        if action == "telemetry":
            outcome = collect_telemetry(
                self.client,
                channels=args["channels"],
                interval_ms=args["interval_ms"],
                duration_ms=args["duration_ms"],
                on_frame=self.on_frame,
            )
            file_path = args.get("file")
            result: dict[str, Any] = {"count": len(outcome.samples)}
            if file_path:
                write_telemetry_csv(file_path, outcome.events)
            else:
                result["samples"] = outcome.samples
            return result, file_path

        if action == "gpio":
            op = args["op"]
            if op == "config":
                response = self._call(
                    "gpio.config",
                    {
                        "port": args["port"],
                        "channel": args["channel"],
                        "dir": args["dir"],
                    },
                )
            elif op == "write":
                response = self._call(
                    "gpio.write",
                    {
                        "port": args["port"],
                        "channel": args["channel"],
                        "value": args["value"],
                    },
                )
            else:
                read_args: dict[str, Any] = {}
                if "port" in args:
                    read_args["port"] = args["port"]
                response = self._call("gpio.read", read_args)
            return response.get("result"), None

        if action == "assert":
            return self._execute_assert(args), None

        if action == "sim_set":
            response = self._call("sim.set", args)
            return response.get("result"), None

        raise StepFailure("E_HOST", f"unsupported step type {action!r}")

    def _execute_assert(self, args: Mapping[str, Any]) -> dict[str, Any]:
        info = self.client.request("info", timeout=timeout_for_command("info"))
        if not isinstance(info, dict):
            raise StepFailure("E_ASSERT", "device info result is not an object")
        target = info.get("target") if isinstance(info.get("target"), dict) else {}
        ext = info.get("ext") if isinstance(info.get("ext"), dict) else {}
        input_data = info.get("input") if isinstance(info.get("input"), dict) else {}
        telemetry = (
            info.get("telemetry") if isinstance(info.get("telemetry"), dict) else {}
        )
        observed: dict[str, Any] = {}
        expected: dict[str, Any] = {}

        def check(name: str, actual: Any, wanted: Any, present: bool = True) -> None:
            expected[name] = wanted
            if not present:
                raise StepFailure(
                    "E_ASSERT", f"field {name!r} is not present in device info"
                )
            observed[name] = actual
            if actual != wanted:
                raise StepFailure(
                    "E_ASSERT",
                    f"{name}: expected {wanted!r}, observed {actual!r}",
                )

        if "source" in args:
            check("source", info.get("source"), args["source"], "source" in info)
        if "target_on" in args:
            check("target_on", target.get("on"), args["target_on"], "on" in target)
        if "target_mv" in args:
            check("target_mv", target.get("mv"), args["target_mv"], "mv" in target)
        if "target_ilim_ma" in args:
            check(
                "target_ilim_ma",
                target.get("ilim_ma"),
                args["target_ilim_ma"],
                "ilim_ma" in target,
            )
        if "ext_on" in args:
            check("ext_on", ext.get("on"), args["ext_on"], "on" in ext)
        if "ext_range" in args:
            check(
                "ext_range",
                ext.get("range"),
                args["ext_range"],
                "range" in ext,
            )
        if "ext_range_mode" in args:
            check(
                "ext_range_mode",
                ext.get("range_mode"),
                args["ext_range_mode"],
                "range_mode" in ext,
            )
        if "input_active" in args:
            check(
                "input_active",
                input_data.get("active"),
                args["input_active"],
                "active" in input_data,
            )
        if "telemetry_active" in args:
            check(
                "telemetry_active",
                telemetry.get("active"),
                args["telemetry_active"],
                "active" in telemetry,
            )
        if "current_between_ma" in args:
            low, high = args["current_between_ma"]
            channel = args["channel"]
            response = self._call(
                "measure.read",
                {"channel": channel, "duration_ms": 10, "interval_ms": 10},
            )
            result = response.get("result") or {}
            # Firmware measure.read shape is nested: {"avg":{"mv","ma","mw"},...}.
            actual = flatten_measure_result(result).get("avg_ma")
            if not isinstance(actual, (int, float)):
                raise StepFailure(
                    "E_ASSERT",
                    f"measure.read({channel}) result has no avg.ma: {result!r}",
                )
            expected["avg_ma"] = [low, high]
            observed["avg_ma"] = actual
            if not (low <= actual <= high):
                raise StepFailure(
                    "E_ASSERT",
                    f"{channel} avg_ma: expected {low}..{high}, observed {actual}",
                )
            observed["channel"] = channel
        return {"asserted": expected, "observed": observed}

    def _safe_off(self) -> list[str]:
        """Best-effort safe state: turn both outputs off. Returns error strings."""

        errors: list[str] = []
        for cmd in ("power.target.off", "power.ext.off"):
            try:
                self.client.call(
                    cmd,
                    {},
                    timeout=timeout_for_command(cmd, {}, 5.0),
                )
            except Exception as exc:
                errors.append(f"{cmd}: {exc}")
        return errors
