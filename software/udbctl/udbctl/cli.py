"""Command-line interface for udbctl.

Default backend is the built-in simulator (``--device sim``): each command
spawns ``python -m udbctl serve`` and speaks real UDB-CTL JSONL over its
stdin/stdout. Simulator state (power outputs, SOURCE, GPIO configuration,
simulated loads) is persisted in a small JSON state file so that separate CLI
invocations behave like one device. Use ``--sim-fresh`` / ``udbctl sim reset``
to start over, or ``UDBCTL_SIM_STATE=`` (empty) for ephemeral runs.

Real hardware is reached with ``--device serial --serial-port PORT``. For
tests and manual bring-up, ``--device process --process-cmd CMD`` talks to any
external JSONL device process (for example ``firmware/build-host/udb_host``)
through the same client/operations/rendering path as the serial backend.
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Mapping

from . import __version__
from .client import UdbClient, UdbError
from .macro import (
    Recipe,
    RecipeError,
    RecipeRunError,
    RecipeRunner,
    StepResult,
    load_recipe,
)
from .operations import (
    collect_telemetry,
    measure_channel,
    timeout_for_command,
)
from .protocol import (
    MAX_REQUEST_ID,
    encode_message,
    is_valid_request_id,
    normalize_channel,
)
from .render import (
    render_action_result,
    render_boot_set,
    render_buzzer_beep,
    render_event,
    render_ext,
    render_ext_range,
    render_fault_clear,
    render_gpio_config,
    render_gpio_read,
    render_gpio_write,
    render_info,
    render_measure,
    render_reset_pulse,
    render_selftest,
    render_sim_config,
    render_step_header,
    render_target,
    render_telemetry_sample,
)
from .reporting import (
    parse_channels_arg,
    parse_duration_ms,
    write_measure_csv,
    write_telemetry_csv,
)
from .server import JsonlServer
from .simulator import (
    DEFAULT_SERIAL,
    EXT_LOAD_SIM_MAX_MA,
    EXT_SUPPLY_MAX_MV,
    EXTERNAL_VTREF_MAX_MV,
    GPIO_PORTS,
    INPUT_ACTIVES,
    INPUT_MA_MAX,
    INPUT_MV_MAX,
    SIM_DEFAULTS,
    SOURCE_CHOICES,
    SOURCE_DEFAULT,
    TARGET_ILIM_MAX,
    TARGET_ILIM_MIN,
    TARGET_LOAD_SIM_MAX_MA,
    TARGET_MV_CHOICES,
    Simulator,
    SimulatorStateError,
)
from .transport import (
    SerialTransport,
    SubprocessTransport,
    TransportError,
    simulator_transport,
)

DEMO_RECIPE_PATH = Path(__file__).resolve().parent / "recipes" / "demo.yaml"
_SENTINEL = object()
DEFAULT_TELEMETRY_DURATION_MAX_MS = 3_600_000


class UsageError(Exception):
    """CLI usage/configuration problem (exit code 2)."""


# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------


COMMON_HELP = {
    "device": "device backend: sim (default), serial, or process",
    "serial_port": "serial port for --device serial (e.g. /dev/cu.usbmodemXXXX)",
    "process_cmd": "command for --device process (JSONL over stdin/stdout), e.g. firmware/build-host/udb_host",
    "baud": "serial baudrate for --device serial (default: 115200)",
    "json": "emit JSONL protocol frames on stdout (one JSON object per line)",
    "timeout": "per-request timeout in seconds (default: command-specific)",
    "sim_source": "set simulated mechanical SOURCE before the command (sim only)",
    "sim_state": "simulator state file (default: $UDBCTL_SIM_STATE or a temp file)",
    "sim_fresh": "ignore existing simulator state for this invocation",
}


def _add_common_options(parser: argparse.ArgumentParser, *, suppress: bool) -> None:
    def default(value: Any) -> Any:
        return argparse.SUPPRESS if suppress else value

    parser.add_argument(
        "--device",
        choices=("sim", "serial", "process"),
        default=default("sim"),
        help=COMMON_HELP["device"],
    )
    parser.add_argument(
        "--serial-port",
        dest="serial_port",
        metavar="PORT",
        default=default(None),
        help=COMMON_HELP["serial_port"],
    )
    parser.add_argument(
        "--process-cmd",
        dest="process_cmd",
        metavar="CMD",
        default=default(None),
        help=COMMON_HELP["process_cmd"],
    )
    parser.add_argument(
        "--baud",
        type=int,
        default=default(115200),
        metavar="BAUD",
        help=COMMON_HELP["baud"],
    )
    parser.add_argument(
        "--json",
        action="store_true",
        default=default(False),
        help=COMMON_HELP["json"],
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=default(None),
        metavar="SEC",
        help=COMMON_HELP["timeout"],
    )
    parser.add_argument(
        "--sim-source",
        dest="sim_source",
        choices=SOURCE_CHOICES,
        default=default(None),
        help=COMMON_HELP["sim_source"],
    )
    parser.add_argument(
        "--sim-state",
        dest="sim_state",
        metavar="PATH",
        default=default(None),
        help=COMMON_HELP["sim_state"],
    )
    parser.add_argument(
        "--sim-fresh",
        dest="sim_fresh",
        action="store_true",
        default=default(False),
        help=COMMON_HELP["sim_fresh"],
    )


def _common_parent() -> argparse.ArgumentParser:
    parent = argparse.ArgumentParser(add_help=False)
    _add_common_options(parent, suppress=True)
    return parent


def build_parser() -> argparse.ArgumentParser:
    common = _common_parent()
    parser = argparse.ArgumentParser(
        prog="udbctl",
        description=(
            "Host CLI for the Full-Featured Debug Console (UDB-1 / UDB-CTL JSONL). "
            "The default backend is the built-in simulator; use --device serial for "
            "real hardware."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "examples:\n"
            "  udbctl info\n"
            "  udbctl sim set --source int   # simulator: select SOURCE=INT (real board: switch)\n"
            "  udbctl target set --mv 3300 --ilim-ma 2000\n"
            "  udbctl target on\n"
            "  udbctl measure --channel target --duration 2s --interval-ms 50 --csv boot_current.csv\n"
            "  udbctl telemetry --channels target,ext,pd --interval-ms 100 --duration 10s --csv telemetry.csv\n"
            "  udbctl gpio config --port exp --channel 0 --dir out\n"
            "  udbctl gpio write --port exp --channel 0 --value 1\n"
            "  udbctl gpio read --port exp\n"
            "  udbctl sequence run examples/boot_current.yaml\n"
            "  udbctl demo\n"
            "  udbctl raw '{\"id\":1,\"cmd\":\"info\"}'\n"
            "  udbctl --device serial --serial-port /dev/cu.usbmodemXXXX info\n"
            "  udbctl --device process --process-cmd firmware/build-host/udb_host info\n"
            "\n"
            "The simulator keeps state between commands in a temp state file; use\n"
            "'udbctl sim reset', 'udbctl --sim-fresh ...' or 'UDBCTL_SIM_STATE=' to\n"
            "start from a clean simulated device."
        ),
    )
    parser.add_argument(
        "--version", action="version", version=f"udbctl {__version__}"
    )
    _add_common_options(parser, suppress=False)
    sub = parser.add_subparsers(dest="command", metavar="COMMAND")

    # -- info ----------------------------------------------------------
    sub.add_parser(
        "info",
        parents=[common],
        help="query firmware/hardware info, SOURCE, target/ext/pd state",
    )

    # -- selftest ------------------------------------------------------
    p = sub.add_parser(
        "selftest",
        parents=[common],
        help="partial hardware self-test (expander/GPIO, INA paths, buzzer)",
    )
    p.add_argument(
        "--scope", choices=("quick", "full"), default=None,
        help="quick (expander/GPIO) or full (also INA channels + buzzer chirp); device default quick",
    )

    # -- target --------------------------------------------------------
    target = sub.add_parser(
        "target", parents=[common], help="target supply (J13) set/on/off/cycle"
    )
    target_sub = target.add_subparsers(
        dest="target_action", metavar="ACTION", required=True
    )
    p = target_sub.add_parser(
        "set", parents=[common], help="set target voltage/current limit (output must be off)"
    )
    p.add_argument(
        "--mv",
        type=int,
        required=True,
        choices=TARGET_MV_CHOICES,
        help="target voltage: 1800, 3300 or 5000 mV",
    )
    p.add_argument(
        "--ilim-ma",
        dest="ilim_ma",
        type=int,
        default=None,
        metavar="MA",
        help=f"current limit {TARGET_ILIM_MIN}..{TARGET_ILIM_MAX} mA (default 2000)",
    )
    for name, help_text in (
        ("on", "enable target output (requires SOURCE=INT)"),
        ("off", "disable target output immediately"),
    ):
        target_sub.add_parser(name, parents=[common], help=help_text)
    p = target_sub.add_parser(
        "cycle", parents=[common], help="power-cycle the target (requires SOURCE=INT)"
    )
    p.add_argument(
        "--off-ms", dest="off_ms", type=int, default=None, metavar="MS",
        help="off time 50..5000 ms (default 200)",
    )
    p.add_argument(
        "--settle-ms", dest="settle_ms", type=int, default=None, metavar="MS",
        help="settle time 0..2000 ms after turn-on (default 0)",
    )

    # -- ext -----------------------------------------------------------
    ext = sub.add_parser(
        "ext", parents=[common], help="external supply path (BT1-BT4) on/off/cycle/range"
    )
    ext_sub = ext.add_subparsers(
        dest="ext_action", metavar="ACTION", required=True
    )
    for name, help_text in (
        ("on", "enable the external supply path (requires SOURCE=EXT)"),
        ("off", "disable the external supply path"),
    ):
        ext_sub.add_parser(name, parents=[common], help=help_text)
    p = ext_sub.add_parser(
        "cycle", parents=[common], help="power-cycle the external path (requires SOURCE=EXT)"
    )
    p.add_argument(
        "--off-ms", dest="off_ms", type=int, default=None, metavar="MS",
        help="off time 50..5000 ms (default 200)",
    )
    p = ext_sub.add_parser(
        "range", parents=[common], help="set external measurement range mode"
    )
    p.add_argument(
        "mode", choices=("auto", "high"),
        help="auto = 30/20 mA hysteresis (starts high); high = force 0-5 A range",
    )

    # -- boot / reset --------------------------------------------------
    boot = sub.add_parser(
        "boot", parents=[common], help="J12 target BOOT0/BOOT1 straps"
    )
    boot_sub = boot.add_subparsers(dest="boot_action", metavar="ACTION", required=True)
    p = boot_sub.add_parser(
        "set", parents=[common], help="drive BOOT0 and BOOT1 to 0 or 1"
    )
    p.add_argument("--boot0", type=int, required=True, choices=(0, 1), help="BOOT0 level")
    p.add_argument("--boot1", type=int, required=True, choices=(0, 1), help="BOOT1 level")

    reset = sub.add_parser(
        "reset", parents=[common], help="target nRESET pulse"
    )
    reset_sub = reset.add_subparsers(dest="reset_action", metavar="ACTION", required=True)
    p = reset_sub.add_parser(
        "pulse", parents=[common], help="assert nRESET for MS, then release"
    )
    p.add_argument(
        "--ms", type=int, required=True, metavar="MS",
        help="nRESET low time 1..5000 ms",
    )

    buzzer = sub.add_parser(
        "buzzer", parents=[common], help="local UI buzzer"
    )
    buzzer_sub = buzzer.add_subparsers(dest="buzzer_action", metavar="ACTION", required=True)
    p = buzzer_sub.add_parser(
        "beep", parents=[common], help="non-blocking beep for MS milliseconds"
    )
    p.add_argument(
        "--ms", type=int, required=True, metavar="MS",
        help="beep duration 1..5000 ms",
    )
    p.add_argument(
        "--hz", type=int, default=None, metavar="HZ",
        help="tone 2000..4000 Hz (default 2700)",
    )

    # -- measure -------------------------------------------------------
    p = sub.add_parser(
        "measure", parents=[common], help="blocking sampled measurement (avg/min/max/last)"
    )
    p.add_argument(
        "--channel", required=True, choices=("target", "ext", "pd", "input"),
        help="channel to sample: target, ext or pd ('input' is accepted as a host alias)",
    )
    p.add_argument(
        "--duration", default="1s", metavar="DURATION",
        help="measurement duration, e.g. 500ms, 2s or bare ms (10..60000 ms)",
    )
    p.add_argument(
        "--interval-ms", dest="interval_ms", type=int, default=None, metavar="MS",
        help="sample interval 10..1000 ms (device default if omitted: 100)",
    )
    p.add_argument(
        "--range", choices=("auto", "high"), default=None,
        help="for --channel ext: send power.ext.range.set before measuring",
    )
    p.add_argument(
        "--csv", metavar="FILE", default=None,
        help="write aggregate statistics (one row) as CSV",
    )

    # -- telemetry -----------------------------------------------------
    p = sub.add_parser(
        "telemetry", parents=[common], help="stream telemetry.sample events / CSV"
    )
    p.add_argument(
        "--channels", default="target,ext,pd", metavar="LIST",
        help="comma-separated channels: target,ext,pd ('input' accepted as alias); default all",
    )
    p.add_argument(
        "--interval-ms", dest="interval_ms", type=int, default=100, metavar="MS",
        help="sample interval 50..1000 ms (default 100)",
    )
    p.add_argument(
        "--duration", default="1s", metavar="DURATION",
        help="host-side collection window (default 1s; not a protocol field)",
    )
    p.add_argument(
        "--csv", metavar="FILE", default=None,
        help="write telemetry.sample events as wide CSV rows",
    )

    # -- gpio ----------------------------------------------------------
    gpio = sub.add_parser("gpio", parents=[common], help="target-control/extension GPIO")
    gpio_sub = gpio.add_subparsers(
        dest="gpio_action", metavar="ACTION", required=True
    )
    p = gpio_sub.add_parser("config", parents=[common], help="configure a GPIO direction")
    p.add_argument("--port", required=True, choices=GPIO_PORTS, help="ctrl (J12) or exp (J14)")
    p.add_argument("--channel", type=int, required=True, help="channel 0..3")
    p.add_argument("--dir", required=True, choices=("in", "out"), help="direction")
    p = gpio_sub.add_parser("write", parents=[common], help="drive an output GPIO (must be configured out)")
    p.add_argument("--port", required=True, choices=GPIO_PORTS, help="ctrl (J12) or exp (J14)")
    p.add_argument("--channel", type=int, required=True, help="channel 0..3")
    p.add_argument("--value", type=int, required=True, choices=(0, 1), help="0 or 1")
    p = gpio_sub.add_parser("read", parents=[common], help="read one port or both ports")
    p.add_argument("--port", choices=GPIO_PORTS, default=None, help="ctrl/exp; omit to read both")

    # -- fault ---------------------------------------------------------
    fault = sub.add_parser("fault", parents=[common], help="latched fault handling")
    fault_sub = fault.add_subparsers(
        dest="fault_action", metavar="ACTION", required=True
    )
    fault_sub.add_parser(
        "clear", parents=[common], help="clear latched faults once the condition is gone"
    )

    # -- sequence (YAML recipes) --------------------------------------
    sequence = sub.add_parser(
        "sequence", parents=[common], help="host YAML recipe (sequence of steps)"
    )
    sequence_sub = sequence.add_subparsers(
        dest="sequence_action", metavar="ACTION", required=True
    )
    p = sequence_sub.add_parser(
        "run", parents=[common], help="run a YAML recipe against the device"
    )
    p.add_argument("recipe", metavar="RECIPE.yaml", help="YAML recipe file")
    p.add_argument(
        "--keep-power-on-error", dest="keep_power_on_error", action="store_true",
        help="do not turn outputs off when a step fails",
    )
    p = sequence_sub.add_parser(
        "validate", parents=[common], help="validate a YAML recipe without a device"
    )
    p.add_argument("recipe", metavar="RECIPE.yaml", help="YAML recipe file")

    # -- sim -----------------------------------------------------------
    sim = sub.add_parser(
        "sim", parents=[common], help="simulator-only control (SOURCE, loads, faults)"
    )
    sim_sub = sim.add_subparsers(dest="sim_action", metavar="ACTION", required=True)
    p = sim_sub.add_parser(
        "set", parents=[common], help="change simulated SOURCE/loads/input (sends sim.set)"
    )
    p.add_argument("--source", choices=SOURCE_CHOICES, default=None, help="simulated SOURCE switch")
    p.add_argument(
        "--target-load-ma", dest="target_load_ma", type=int, default=None, metavar="MA",
        help=f"simulated target load 0..{TARGET_LOAD_SIM_MAX_MA} mA",
    )
    p.add_argument(
        "--ext-load-ma", dest="ext_load_ma", type=int, default=None, metavar="MA",
        help=f"simulated ext load 0..{EXT_LOAD_SIM_MAX_MA} mA",
    )
    p.add_argument(
        "--ext-supply-mv", dest="ext_supply_mv", type=int, default=None, metavar="MV",
        help=f"simulated external supply voltage 0..{EXT_SUPPLY_MAX_MV} mV",
    )
    p.add_argument(
        "--external-vtref-mv", dest="external_vtref_mv", type=int, default=None, metavar="MV",
        help=f"simulated external VTREF 0..{EXTERNAL_VTREF_MAX_MV} mV",
    )
    p.add_argument(
        "--input-active", dest="input_active", choices=INPUT_ACTIVES, default=None,
        help="simulated active input source",
    )
    p.add_argument(
        "--input-mv", dest="input_mv", type=int, default=None, metavar="MV",
        help=f"simulated input voltage 0..{INPUT_MV_MAX} mV",
    )
    p.add_argument(
        "--input-ma", dest="input_ma", type=int, default=None, metavar="MA",
        help=f"simulated input current 0..{INPUT_MA_MAX} mA",
    )
    sim_sub.add_parser(
        "show", parents=[common], help="show simulator environment (sends sim.set with no args)"
    )
    sim_sub.add_parser(
        "reset", parents=[common], help="delete saved simulator state and start fresh"
    )

    # -- raw JSONL mode ------------------------------------------------
    p = sub.add_parser(
        "raw", parents=[common],
        help="send raw JSONL requests (positional args or stdin) and print every frame",
    )
    p.add_argument(
        "requests", nargs="*", metavar="JSON",
        help='request JSON, e.g. \'{"cmd":"info"}\' (id optional); stdin if omitted',
    )
    p.add_argument(
        "--follow-ms", dest="follow_ms", type=int, default=0, metavar="MS",
        help="after requests, keep printing asynchronous events for this long (default 0)",
    )

    # -- demo ----------------------------------------------------------
    sub.add_parser(
        "demo", parents=[common],
        help="run a scripted tour of the built-in simulator (fresh, no saved state)",
    )

    # -- serve ---------------------------------------------------------
    p = sub.add_parser(
        "serve",
        help="run the built-in simulator as a JSONL device on stdin/stdout",
    )
    p.add_argument(
        "--source", choices=SOURCE_CHOICES, default=SOURCE_DEFAULT,
        help=f"initial simulated SOURCE switch (default: {SOURCE_DEFAULT})",
    )
    p.add_argument(
        "--serial", default=DEFAULT_SERIAL,
        help=f"simulated serial number (default: {DEFAULT_SERIAL})",
    )
    p.add_argument(
        "--target-load-ma", dest="target_load_ma", type=int,
        default=SIM_DEFAULTS["target_load_ma"], metavar="MA",
        help=f"simulated target load (default {SIM_DEFAULTS['target_load_ma']} mA)",
    )
    p.add_argument(
        "--ext-load-ma", dest="ext_load_ma", type=int,
        default=SIM_DEFAULTS["ext_load_ma"], metavar="MA",
        help=f"simulated external load (default {SIM_DEFAULTS['ext_load_ma']} mA)",
    )
    p.add_argument(
        "--ext-supply-mv", dest="ext_supply_mv", type=int,
        default=SIM_DEFAULTS["ext_supply_mv"], metavar="MV",
        help=f"simulated external supply voltage (default {SIM_DEFAULTS['ext_supply_mv']} mV)",
    )
    p.add_argument(
        "--input-active", dest="input_active", choices=INPUT_ACTIVES,
        default=SIM_DEFAULTS["input_active"],
        help="simulated active input source (default data_hv)",
    )
    p.add_argument(
        "--input-mv", dest="input_mv", type=int, default=None, metavar="MV",
        help="simulated input voltage (default depends on --input-active)",
    )
    p.add_argument(
        "--input-ma", dest="input_ma", type=int, default=None, metavar="MA",
        help="simulated input current (default depends on --input-active)",
    )
    p.add_argument(
        "--external-vtref-mv", dest="external_vtref_mv", type=int,
        default=SIM_DEFAULTS["external_vtref_mv"], metavar="MV",
        help="simulated external VTREF in mV (default 0)",
    )
    p.add_argument(
        "--state-file", dest="state_file", default=None, metavar="PATH",
        help="optional simulator state file; loaded on start and saved after each request",
    )
    p.add_argument(
        "--fresh", action="store_true",
        help="ignore existing --state-file contents and start from defaults",
    )

    return parser


# ---------------------------------------------------------------------------
# Device / simulator helpers
# ---------------------------------------------------------------------------


def _device_checks(args: argparse.Namespace) -> None:
    device = getattr(args, "device", "sim")
    serial_port = getattr(args, "serial_port", None)
    process_cmd = getattr(args, "process_cmd", None)
    sim_options = (
        getattr(args, "sim_source", None) is not None
        or getattr(args, "sim_state", None) is not None
        or getattr(args, "sim_fresh", False)
    )
    if device == "serial":
        if not serial_port:
            raise UsageError("--serial-port is required with --device serial")
        if sim_options:
            raise UsageError(
                "--sim-source/--sim-state/--sim-fresh are only valid with --device sim"
            )
        if process_cmd:
            raise UsageError("--process-cmd is only valid with --device process")
    elif device == "process":
        if not process_cmd:
            raise UsageError("--process-cmd is required with --device process")
        if sim_options:
            raise UsageError(
                "--sim-source/--sim-state/--sim-fresh are only valid with --device sim"
            )
        if serial_port:
            raise UsageError("--serial-port is only valid with --device serial")
    else:
        if serial_port:
            raise UsageError("--serial-port is only valid with --device serial")
        if process_cmd:
            raise UsageError("--process-cmd is only valid with --device process")


def _resolve_state_path(args: argparse.Namespace) -> str | None:
    explicit = getattr(args, "sim_state", None)
    if explicit is not None:
        return explicit or None  # empty string => ephemeral
    env_value = os.environ.get("UDBCTL_SIM_STATE")
    if env_value is not None:
        return env_value or None
    uid = getattr(os, "getuid", lambda: "user")()
    return os.path.join(tempfile.gettempdir(), f"udbctl-sim-{uid}.json")


def _open_client(
    args: argparse.Namespace,
    *,
    state_path: Any = _SENTINEL,
    fresh: bool | None = None,
) -> UdbClient:
    """Create and start a client for the selected backend.

    For the simulator, ``--sim-source`` is applied as a ``sim.set`` request so
    it overrides persisted state; the simulator is spawned with the resolved
    state file (unless empty/ephemeral).
    """

    device = getattr(args, "device", "sim")
    if device == "serial":
        default_timeout = 10.0
        transport = SerialTransport(args.serial_port, args.baud)
        client = UdbClient(transport, default_timeout=default_timeout)
        try:
            return client.start()
        except Exception:
            client.close()
            raise
    if device == "process":
        argv = shlex.split(args.process_cmd or "")
        if not argv:
            raise UsageError("--process-cmd must not be empty")
        transport = SubprocessTransport(argv)
        client = UdbClient(transport)
        try:
            return client.start()
        except Exception:
            client.close()
            raise

    path = _resolve_state_path(args) if state_path is _SENTINEL else state_path
    use_fresh = bool(getattr(args, "sim_fresh", False)) if fresh is None else fresh
    transport = simulator_transport(state_file=path, fresh=use_fresh)
    client = UdbClient(transport)
    try:
        client.start()
        source = getattr(args, "sim_source", None)
        if source:
            # Use the highest request id for this internal pre-command request so
            # the client's auto-id counter wraps back to 1. The command's own
            # response therefore keeps id 1 in --json/raw output, as if the
            # SOURCE override had been part of the simulated initial state.
            client.call(
                "sim.set",
                {"source": source},
                timeout=timeout_for_command("sim.set", {}, args.timeout),
                request_id=MAX_REQUEST_ID,
            )
    except Exception:
        client.close()
        raise
    return client


def _indent(text: str, prefix: str = "  ") -> str:
    return "\n".join(prefix + line for line in text.splitlines())


# ---------------------------------------------------------------------------
# Command implementations
# ---------------------------------------------------------------------------


def _cmd_serve(args: argparse.Namespace) -> int:
    try:
        device = Simulator(
            source=args.source,
            serial=args.serial,
            target_load_ma=args.target_load_ma,
            ext_load_ma=args.ext_load_ma,
            ext_supply_mv=args.ext_supply_mv,
            input_active=args.input_active,
            input_mv=args.input_mv,
            input_ma=args.input_ma,
            external_vtref_mv=args.external_vtref_mv,
            state_file=args.state_file,
            fresh=args.fresh,
        )
    except (ValueError, SimulatorStateError) as exc:
        print(f"udbctl serve: {exc}", file=sys.stderr)
        return 2

    try:
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        sys.stdout.reconfigure(encoding="utf-8", newline="\n")  # type: ignore[attr-defined]
    except (AttributeError, ValueError, OSError):
        pass

    server = JsonlServer(device, sys.stdin, sys.stdout)
    try:
        code = server.run()
    except BrokenPipeError:
        code = 0
    try:
        sys.stdout.flush()
    except (BrokenPipeError, OSError):
        try:
            devnull = os.open(os.devnull, os.O_WRONLY)
            os.dup2(devnull, sys.stdout.fileno())
            os.close(devnull)
        except OSError:
            pass
    return code


def _cmd_raw(args: argparse.Namespace) -> int:
    _device_checks(args)
    if args.follow_ms < 0:
        raise UsageError("--follow-ms must not be negative")

    if args.requests:
        lines: list[str] = []
        for item in args.requests:
            lines.extend(str(item).splitlines())
    else:
        lines = sys.stdin.read().splitlines()

    requests: list[dict[str, Any]] = []
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except (json.JSONDecodeError, ValueError) as exc:
            raise UsageError(f"request {number}: invalid JSON: {exc}") from None
        if not isinstance(obj, dict):
            raise UsageError(f"request {number}: request must be a JSON object")
        cmd = obj.get("cmd")
        if not isinstance(cmd, str) or not cmd:
            raise UsageError(f"request {number}: 'cmd' must be a non-empty string")
        raw_args = obj.get("args", {})
        if not isinstance(raw_args, dict):
            # Matches the protocol: args must be an object (null is not {}).
            raise UsageError(f"request {number}: 'args' must be a JSON object")
        request_id = obj.get("id")
        if request_id is not None and not is_valid_request_id(request_id):
            raise UsageError(
                f"request {number}: 'id' must be an integer in 1..4294967295"
            )
        requests.append({"cmd": cmd, "args": raw_args, "id": request_id})
    if not requests:
        raise UsageError("no JSONL requests supplied (use positional JSON or stdin)")

    client = _open_client(args)
    had_error = False
    try:
        for request in requests:
            try:
                response = client.call(
                    request["cmd"],
                    request["args"],
                    timeout=timeout_for_command(
                        request["cmd"], request["args"], args.timeout
                    ),
                    request_id=request["id"],
                )
                print(encode_message(response), flush=True)
            except UdbError as exc:
                if exc.response is not None:
                    print(encode_message(exc.response), flush=True)
                    had_error = True
                else:
                    raise
            while True:
                event = client.poll_event(0.0)
                if event is None:
                    break
                print(encode_message(event), flush=True)
        if args.follow_ms > 0:
            deadline = time.monotonic() + args.follow_ms / 1000.0
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                event = client.poll_event(timeout=min(remaining, 0.1))
                if event is not None:
                    print(encode_message(event), flush=True)
        while True:
            event = client.poll_event(0.0)
            if event is None:
                break
            print(encode_message(event), flush=True)
    finally:
        client.close()
    return 1 if had_error else 0


def _cmd_sequence_validate(args: argparse.Namespace) -> int:
    recipe = load_recipe(args.recipe)
    if getattr(args, "json", False):
        document = {
            "ok": True,
            "name": recipe.name,
            "description": recipe.description,
            "on_error": recipe.on_error,
            "source": recipe.source,
            "step_count": len(recipe.steps),
            "steps": [
                {"index": step.index, "action": step.action, "args": step.args}
                for step in recipe.steps
            ],
        }
        print(encode_message(document))
    else:
        print(f"recipe: {recipe.name}")
        if recipe.description:
            print(f"description: {recipe.description}")
        print(f"steps: {len(recipe.steps)} | on_error: {recipe.on_error}")
        for step in recipe.steps:
            print(
                render_step_header(
                    step.index, len(recipe.steps), step.action, step.args
                )
            )
        print("status: valid")
    return 0


def _run_recipe(
    client: UdbClient,
    recipe: Recipe,
    args: argparse.Namespace,
    *,
    header: str | None = None,
) -> int:
    json_mode = bool(getattr(args, "json", False))
    keep_power = bool(getattr(args, "keep_power_on_error", False))
    total = len(recipe.steps)

    def on_step(result: StepResult, step_total: int) -> None:
        if json_mode:
            record: dict[str, Any] = {
                "step": result.index,
                "action": result.action,
                "args": result.args,
                "ok": result.ok,
            }
            if result.file:
                record["file"] = result.file
            if result.ok:
                record["result"] = result.result
            if result.error:
                record["error"] = result.error
            print(encode_message(record), flush=True)
        else:
            print(render_step_header(result.index, step_total, result.action, result.args))
            if result.ok:
                text = render_action_result(
                    result.action, result.result, result.args, result.file
                )
                print(_indent(text))
            else:
                error = result.error or {}
                print(_indent(f"error: {error.get('code')}: {error.get('message')}"))

    if header and not json_mode:
        print(header)

    runner = RecipeRunner(
        client,
        recipe,
        keep_power_on_error=keep_power,
        on_step=on_step,
    )
    try:
        runner.run()
    except RecipeRunError as exc:
        completed = len(exc.results) - 1
        failed = exc.failed_step
        if json_mode:
            record = {
                "sequence": recipe.name,
                "ok": False,
                "steps": total,
                "completed": completed,
                "failed_step": failed.index,
                "failed_action": failed.action,
                "error": failed.error,
                "safe_off_attempted": exc.safe_off_attempted,
                "safe_off_errors": exc.safe_off_errors,
            }
            print(encode_message(record), flush=True)
        else:
            print(
                f"sequence '{recipe.name}': FAILED at step {failed.index} "
                f"({failed.action})",
                file=sys.stderr,
            )
            if exc.safe_off_attempted:
                if exc.safe_off_errors:
                    print(
                        "safe state: attempted to turn outputs off, but some "
                        "commands failed: " + "; ".join(exc.safe_off_errors),
                        file=sys.stderr,
                    )
                else:
                    print(
                        "safe state: target and ext outputs turned off",
                        file=sys.stderr,
                    )
            else:
                print(
                    "safe state: power outputs left as-is (keep/on_error policy)",
                    file=sys.stderr,
                )
        return 1

    if json_mode:
        print(
            encode_message(
                {
                    "sequence": recipe.name,
                    "ok": True,
                    "steps": total,
                    "completed": total,
                }
            ),
            flush=True,
        )
    else:
        print(f"sequence '{recipe.name}': ok ({total} steps)")
    return 0


def _load_demo_recipe() -> Recipe:
    if not DEMO_RECIPE_PATH.is_file():
        raise RecipeError(f"demo recipe not found: {DEMO_RECIPE_PATH}")
    return load_recipe(DEMO_RECIPE_PATH)


def _cmd_demo(args: argparse.Namespace) -> int:
    if getattr(args, "device", "sim") != "sim":
        raise UsageError(
            "demo uses the built-in simulator; omit --device or use --device sim"
        )
    if getattr(args, "serial_port", None):
        raise UsageError("--serial-port is not valid with demo")
    recipe = _load_demo_recipe()
    tmpdir = tempfile.mkdtemp(prefix="udbctl-demo-")
    client: UdbClient | None = None
    try:
        state_path = os.path.join(tmpdir, "state.json")
        client = _open_client(args, state_path=state_path, fresh=True)
        header = (
            "UDB-CTL simulator demo (fresh built-in simulator; all values are "
            "simulated)"
        )
        return _run_recipe(client, recipe, args, header=header)
    finally:
        if client is not None:
            client.close()
        shutil.rmtree(tmpdir, ignore_errors=True)


def _sim_args_from_cli(args: argparse.Namespace) -> dict[str, Any]:
    result: dict[str, Any] = {}
    source = getattr(args, "source", None)
    if source is not None:
        result["source"] = source
    for key, low, high in (
        ("target_load_ma", 0, TARGET_LOAD_SIM_MAX_MA),
        ("ext_load_ma", 0, EXT_LOAD_SIM_MAX_MA),
        ("ext_supply_mv", 0, EXT_SUPPLY_MAX_MV),
        ("external_vtref_mv", 0, EXTERNAL_VTREF_MAX_MV),
    ):
        value = getattr(args, key, None)
        if value is not None:
            result[key] = value
    input_args: dict[str, Any] = {}
    for attr, key in (
        ("input_active", "active"),
        ("input_mv", "mv"),
        ("input_ma", "ma"),
    ):
        value = getattr(args, attr, None)
        if value is not None:
            input_args[key] = value
    if input_args:
        result["input"] = input_args
    return result


def _cmd_sim(args: argparse.Namespace, client: UdbClient) -> int:
    if getattr(args, "device", "sim") != "sim":
        raise UsageError("sim commands require the built-in simulator (--device sim)")
    action = args.sim_action
    sim_args = _sim_args_from_cli(args) if action == "set" else {}
    envelope = client.call(
        "sim.set",
        sim_args,
        timeout=timeout_for_command("sim.set", sim_args, args.timeout),
    )
    if getattr(args, "json", False):
        print(encode_message(envelope))
    else:
        print(render_sim_config(envelope["result"]))
    return 0


def _cmd_sim_reset(args: argparse.Namespace) -> int:
    if getattr(args, "device", "sim") != "sim":
        raise UsageError("sim reset requires the built-in simulator (--device sim)")
    _device_checks(args)
    path = _resolve_state_path(args)
    removed = False
    if path:
        try:
            if os.path.exists(path):
                os.unlink(path)
                removed = True
        except OSError as exc:
            raise UsageError(f"cannot remove simulator state {path!r}: {exc}") from None
    client = _open_client(args, state_path=path, fresh=True)
    try:
        envelope = client.call(
            "sim.set", {}, timeout=timeout_for_command("sim.set", {}, args.timeout)
        )
        if args.json:
            print(encode_message(envelope))
        else:
            location = path if path else "ephemeral (in-memory)"
            suffix = " (removed saved state)" if removed else ""
            print(f"simulator state reset: {location}{suffix}")
            print(render_sim_config(envelope["result"]))
        return 0
    finally:
        client.close()


def _cmd_measure(args: argparse.Namespace, client: UdbClient) -> int:
    try:
        duration = parse_duration_ms(args.duration)
    except ValueError as exc:
        raise UsageError(str(exc)) from None
    if not (10 <= duration <= 60000):
        raise UsageError("--duration must be in 10..60000 ms for measure.read")
    interval = args.interval_ms
    if interval is not None and not (10 <= interval <= 1000):
        raise UsageError("--interval-ms must be in 10..1000 for measure.read")
    channel = normalize_channel(args.channel)
    if args.range is not None and channel != "ext":
        raise UsageError("--range is only valid with --channel ext")
    outcome = measure_channel(
        client,
        channel=channel,
        duration_ms=duration,
        interval_ms=interval,
        range_mode=args.range,
        timeout=args.timeout,
    )
    if getattr(args, "json", False):
        for frame in outcome.frames:
            print(encode_message(frame), flush=True)
    else:
        if args.range is not None and outcome.frames:
            print(render_ext_range(outcome.frames[0]["result"]))
        print(render_measure(outcome.result))
    if args.csv:
        try:
            write_measure_csv(args.csv, outcome.result)
        except OSError as exc:
            raise UsageError(f"cannot write CSV {args.csv!r}: {exc}") from None
        if not args.json:
            print(f"csv file: {args.csv}")
    return 0


def _cmd_telemetry(args: argparse.Namespace, client: UdbClient) -> int:
    try:
        channels = parse_channels_arg(args.channels)
    except ValueError as exc:
        raise UsageError(str(exc)) from None
    interval = args.interval_ms
    if not (50 <= interval <= 1000):
        raise UsageError("--interval-ms must be in 50..1000 for telemetry.start")
    try:
        duration = parse_duration_ms(args.duration)
    except ValueError as exc:
        raise UsageError(str(exc)) from None
    if duration < 10:
        raise UsageError("--duration must be at least 10 ms")
    if duration > DEFAULT_TELEMETRY_DURATION_MAX_MS:
        raise UsageError("--duration must be at most 3600000 ms (1 hour)")

    json_mode = bool(args.json)

    def on_frame(frame: Mapping[str, Any]) -> None:
        if json_mode:
            print(encode_message(frame), flush=True)
            return
        if "event" not in frame:
            return  # hide telemetry.start/stop responses in human mode
        if frame.get("event") == "telemetry.sample":
            if not args.csv:
                print(render_telemetry_sample(frame), flush=True)
        else:
            print(render_event(frame), flush=True)

    outcome = collect_telemetry(
        client,
        channels=channels,
        interval_ms=interval,
        duration_ms=duration,
        on_frame=on_frame,
        timeout=args.timeout,
    )
    if args.csv:
        try:
            rows = write_telemetry_csv(args.csv, outcome.events)
        except OSError as exc:
            raise UsageError(f"cannot write CSV {args.csv!r}: {exc}") from None
        if not json_mode:
            print(f"captured {rows} telemetry.sample events -> {args.csv}")
    elif not json_mode:
        print(f"captured {len(outcome.samples)} telemetry.sample events")
    return 0


def _dispatch_with_client(
    args: argparse.Namespace,
    client: UdbClient,
    *,
    recipe: Recipe | None = None,
) -> int:
    command = args.command
    timeout = getattr(args, "timeout", None)
    json_mode = bool(getattr(args, "json", False))

    if command == "info":
        envelope = client.call("info", {}, timeout=timeout_for_command("info", {}, timeout))
        if json_mode:
            print(encode_message(envelope))
        else:
            print(render_info(envelope["result"]))
        return 0

    if command == "selftest":
        call_args: dict[str, Any] = {}
        if args.scope is not None:
            call_args["scope"] = args.scope
        envelope = client.call(
            "selftest",
            call_args,
            timeout=timeout_for_command("selftest", call_args, timeout),
        )
        if json_mode:
            print(encode_message(envelope))
        else:
            print(render_selftest(envelope["result"]))
        return 0

    if command == "target":
        action = args.target_action
        if action == "set":
            call_args: dict[str, Any] = {"mv": args.mv}
            if args.ilim_ma is not None:
                call_args["ilim_ma"] = args.ilim_ma
            cmd = "power.target.set"
            renderer = render_target
        elif action == "on":
            call_args, cmd, renderer = {}, "power.target.on", render_target
        elif action == "off":
            call_args, cmd, renderer = {}, "power.target.off", render_target
        else:
            call_args = {}
            if args.off_ms is not None:
                call_args["off_ms"] = args.off_ms
            if args.settle_ms is not None:
                call_args["settle_ms"] = args.settle_ms
            cmd = "power.target.cycle"
            renderer = lambda result: render_target(result, cycle=True)  # noqa: E731
        envelope = client.call(
            cmd, call_args, timeout=timeout_for_command(cmd, call_args, timeout)
        )
        if json_mode:
            print(encode_message(envelope))
        else:
            print(renderer(envelope["result"]))
        return 0

    if command == "ext":
        action = args.ext_action
        if action == "on":
            call_args, cmd, renderer = {}, "power.ext.on", render_ext
        elif action == "off":
            call_args, cmd, renderer = {}, "power.ext.off", render_ext
        elif action == "cycle":
            call_args = {}
            if args.off_ms is not None:
                call_args["off_ms"] = args.off_ms
            cmd = "power.ext.cycle"
            renderer = lambda result: render_ext(result, cycle=True)  # noqa: E731
        else:
            call_args, cmd, renderer = {"mode": args.mode}, "power.ext.range.set", render_ext_range
        envelope = client.call(
            cmd, call_args, timeout=timeout_for_command(cmd, call_args, timeout)
        )
        if json_mode:
            print(encode_message(envelope))
        else:
            print(renderer(envelope["result"]))
        return 0

    if command == "gpio":
        action = args.gpio_action
        if action == "config":
            cmd = "gpio.config"
            call_args = {"port": args.port, "channel": args.channel, "dir": args.dir}
            renderer = render_gpio_config
        elif action == "write":
            cmd = "gpio.write"
            call_args = {"port": args.port, "channel": args.channel, "value": args.value}
            renderer = render_gpio_write
        else:
            cmd = "gpio.read"
            call_args = {}
            if args.port is not None:
                call_args["port"] = args.port
            renderer = render_gpio_read
        envelope = client.call(
            cmd, call_args, timeout=timeout_for_command(cmd, call_args, timeout)
        )
        if json_mode:
            print(encode_message(envelope))
        else:
            print(renderer(envelope["result"]))
        return 0

    if command == "boot":
        call_args = {"boot0": args.boot0, "boot1": args.boot1}
        envelope = client.call(
            "boot.set",
            call_args,
            timeout=timeout_for_command("boot.set", call_args, timeout),
        )
        if json_mode:
            print(encode_message(envelope))
        else:
            print(render_boot_set(envelope["result"]))
        return 0

    if command == "reset":
        call_args = {"ms": args.ms}
        envelope = client.call(
            "reset.pulse",
            call_args,
            timeout=timeout_for_command("reset.pulse", call_args, timeout),
        )
        if json_mode:
            print(encode_message(envelope))
        else:
            print(render_reset_pulse(envelope["result"]))
        return 0

    if command == "buzzer":
        call_args = {"ms": args.ms}
        if args.hz is not None:
            call_args["hz"] = args.hz
        envelope = client.call(
            "buzzer.beep",
            call_args,
            timeout=timeout_for_command("buzzer.beep", call_args, timeout),
        )
        if json_mode:
            print(encode_message(envelope))
        else:
            print(render_buzzer_beep(envelope["result"]))
        return 0

    if command == "fault":
        envelope = client.call(
            "fault.clear", {}, timeout=timeout_for_command("fault.clear", {}, timeout)
        )
        if json_mode:
            print(encode_message(envelope))
        else:
            print(render_fault_clear(envelope["result"]))
        return 0

    if command == "measure":
        return _cmd_measure(args, client)

    if command == "telemetry":
        return _cmd_telemetry(args, client)

    if command == "sequence":
        assert recipe is not None  # loaded by _dispatch before connecting
        return _run_recipe(client, recipe, args)

    if command == "sim":
        return _cmd_sim(args, client)

    raise UsageError(f"unsupported command {command!r}")


def _dispatch(args: argparse.Namespace) -> int:
    command = args.command

    if command == "serve":
        return _cmd_serve(args)

    if command == "sequence" and args.sequence_action == "validate":
        return _cmd_sequence_validate(args)

    if command == "demo":
        return _cmd_demo(args)

    if command == "raw":
        return _cmd_raw(args)

    if command == "sim" and getattr(args, "device", "sim") != "sim":
        raise UsageError("sim commands require the built-in simulator (--device sim)")

    if command == "sim" and args.sim_action == "reset":
        return _cmd_sim_reset(args)

    recipe: Recipe | None = None
    if command == "sequence":
        # Validate/load before touching the device or the simulator state.
        recipe = load_recipe(args.recipe)

    _device_checks(args)
    client = _open_client(args)
    try:
        return _dispatch_with_client(args, client, recipe=recipe)
    finally:
        client.close()


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if getattr(args, "command", None) is None:
        parser.print_help()
        return 0
    json_mode = bool(getattr(args, "json", False))
    try:
        return _dispatch(args)
    except UsageError as exc:
        print(f"udbctl: error: {exc}", file=sys.stderr)
        return 2
    except RecipeError as exc:
        print(f"udbctl: recipe error: {exc}", file=sys.stderr)
        return 2
    except UdbError as exc:
        if json_mode and exc.response is not None:
            print(encode_message(exc.response), flush=True)
        else:
            print(f"udbctl: {exc.code}: {exc.message}", file=sys.stderr)
        return 1 if exc.response is not None else 2
    except TransportError as exc:
        print(f"udbctl: transport error: {exc}", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f"udbctl: error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("udbctl: interrupted", file=sys.stderr)
        return 130
    except BrokenPipeError:
        return 0
    except OSError as exc:
        print(f"udbctl: error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
