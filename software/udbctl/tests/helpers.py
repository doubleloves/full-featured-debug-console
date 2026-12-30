"""Shared helpers for the udbctl unittest suite."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from typing import Any

from udbctl.simulator import Simulator

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = PACKAGE_ROOT.parents[1]
EXAMPLES = PACKAGE_ROOT / "examples"
PYTHON = sys.executable
FIRMWARE_HOST = Path(
    os.environ.get(
        "UDB_HOST_BIN", str(REPO_ROOT / "firmware" / "build-host" / "udb_host")
    )
)
FIRMWARE_BUILD_HINT = (
    "firmware host harness not built at %s; run `make -C firmware host` "
    "(or `make -C firmware test`) and retry" % FIRMWARE_HOST
)


def require_firmware_harness(test: "unittest.TestCase") -> Path:
    """Skip a test with a clear build hint when udb_host is unavailable."""

    if not FIRMWARE_HOST.is_file() or not os.access(str(FIRMWARE_HOST), os.X_OK):
        raise unittest.SkipTest(FIRMWARE_BUILD_HINT)
    return FIRMWARE_HOST


class FakeClock:
    """Deterministic millisecond clock with a sleep that advances time."""

    def __init__(self, now_ms: float = 0.0) -> None:
        self.now_ms = float(now_ms)

    def now(self) -> float:
        return self.now_ms

    def sleep(self, ms: float) -> None:
        self.now_ms += float(ms)

    def advance(self, ms: float) -> None:
        self.now_ms += float(ms)


def make_sim(**kwargs: Any) -> tuple[Simulator, FakeClock]:
    """Fake-clock simulator for tests.

    Most tests exercise target/ext paths, so this helper defaults the simulated
    mechanical SOURCE switch to ``int`` unless ``source=...`` is given. The
    factory default (SOURCE=OFF) is covered separately in test_simulator.
    """

    kwargs.setdefault("source", "int")
    clock = FakeClock(kwargs.pop("now_ms", 0.0))
    simulator = Simulator(clock_ms=clock.now, sleep_ms=clock.sleep, **kwargs)
    return simulator, clock


def tick_events(
    simulator: Simulator, clock: FakeClock, ms: int
) -> list[dict[str, Any]]:
    """Advance a fake clock 1 ms at a time, ticking like firmware @advance.

    Each tick calls ``drain_events`` so due telemetry is emitted at its exact
    scheduled time; all events emitted during the window are returned in order.
    """

    collected: list[dict[str, Any]] = []
    for _ in range(int(ms)):
        clock.advance(1)
        collected.extend(simulator.drain_events())
    return collected


def call(
    simulator: Simulator,
    cmd: str,
    args: dict[str, Any] | None = None,
    rid: int = 1,
) -> dict[str, Any]:
    request: dict[str, Any] = {"id": rid, "cmd": cmd}
    if args is not None:
        request["args"] = args
    return simulator.handle_request(request)


def ok(
    simulator: Simulator,
    cmd: str,
    args: dict[str, Any] | None = None,
    rid: int = 1,
) -> Any:
    response = call(simulator, cmd, args, rid)
    if not response.get("ok"):
        raise AssertionError(f"{cmd} failed: {response}")
    return response["result"]


def err(
    simulator: Simulator,
    cmd: str,
    args: dict[str, Any] | None = None,
    rid: int = 1,
) -> dict[str, Any]:
    response = call(simulator, cmd, args, rid)
    if response.get("ok"):
        raise AssertionError(f"{cmd} unexpectedly succeeded: {response}")
    return response


def drain(simulator: Simulator) -> list[dict[str, Any]]:
    return simulator.drain_events()


def samples(simulator: Simulator) -> list[dict[str, Any]]:
    return [
        event
        for event in simulator.drain_events()
        if event.get("event") == "telemetry.sample"
    ]


def run_cli(
    *args: str,
    input: str | None = None,
    cwd: str | os.PathLike[str] | None = None,
    env: dict[str, str] | None = None,
    timeout: float = 30.0,
) -> subprocess.CompletedProcess[str]:
    """Run ``python -m udbctl`` with an isolated simulator state by default."""

    environment = os.environ.copy()
    existing_pythonpath = environment.get("PYTHONPATH")
    environment["PYTHONPATH"] = str(PACKAGE_ROOT) + (
        os.pathsep + existing_pythonpath if existing_pythonpath else ""
    )
    environment["UDBCTL_SIM_STATE"] = ""
    if env:
        environment.update(env)
    return subprocess.run(
        [PYTHON, "-m", "udbctl", *args],
        input=input,
        text=True,
        capture_output=True,
        cwd=str(cwd) if cwd is not None else str(PACKAGE_ROOT),
        env=environment,
        timeout=timeout,
    )


def parse_jsonl(text: str) -> list[dict[str, Any]]:
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def responses(frames: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [frame for frame in frames if "id" in frame and "ok" in frame]


def events(frames: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [frame for frame in frames if "event" in frame]
