"""High-level host operations shared by the CLI and YAML recipe runner."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Mapping

from .client import UdbClient
from .protocol import (
    normalize_channel,
    normalize_channels,
)

DEFAULT_REQUEST_TIMEOUT = 10.0
TELEMETRY_GRACE_MAX_MS = 50


def timeout_for_command(
    cmd: str,
    args: Mapping[str, Any] | None = None,
    explicit: float | None = None,
) -> float:
    """Pick a sensible request timeout for a command.

    ``measure.read`` may block for up to 60 s and ``power.*.cycle`` for up to
    7 s (target) or 5 s (ext); everything else uses a 10 s baseline. An explicit
    caller timeout always wins.
    """

    if explicit is not None:
        return float(explicit)
    args = args or {}
    if cmd == "measure.read":
        duration = args.get("duration_ms", 1000)
        if isinstance(duration, int) and not isinstance(duration, bool):
            return max(DEFAULT_REQUEST_TIMEOUT, duration / 1000.0 + 10.0)
    elif cmd == "power.target.cycle":
        off_ms = args.get("off_ms", 200)
        settle_ms = args.get("settle_ms", 0)
        if all(isinstance(v, int) and not isinstance(v, bool) for v in (off_ms, settle_ms)):
            return max(DEFAULT_REQUEST_TIMEOUT, (off_ms + settle_ms) / 1000.0 + 10.0)
    elif cmd == "power.ext.cycle":
        off_ms = args.get("off_ms", 200)
        if isinstance(off_ms, int) and not isinstance(off_ms, bool):
            return max(DEFAULT_REQUEST_TIMEOUT, off_ms / 1000.0 + 10.0)
    elif cmd == "reset.pulse":
        ms = args.get("ms", 100)
        if isinstance(ms, int) and not isinstance(ms, bool):
            return max(DEFAULT_REQUEST_TIMEOUT, ms / 1000.0 + 10.0)
    return DEFAULT_REQUEST_TIMEOUT


@dataclass
class MeasureOutcome:
    result: dict[str, Any]
    frames: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class TelemetryOutcome:
    samples: list[dict[str, Any]]
    events: list[dict[str, Any]]
    frames: list[dict[str, Any]]
    start_response: dict[str, Any]
    stop_response: dict[str, Any] | None = None


def measure_channel(
    client: UdbClient,
    *,
    channel: str,
    duration_ms: int,
    interval_ms: int | None = None,
    range_mode: str | None = None,
    timeout: float | None = None,
) -> MeasureOutcome:
    """Optionally set the ext range, then run one blocking ``measure.read``."""

    canonical = normalize_channel(channel)
    if range_mode is not None:
        if canonical != "ext":
            raise ValueError("range_mode is only valid for channel 'ext'")
        if range_mode not in ("auto", "high"):
            raise ValueError("range_mode must be 'auto' or 'high'")
        range_args = {"mode": range_mode}
        range_response = client.call(
            "power.ext.range.set",
            range_args,
            timeout=timeout_for_command("power.ext.range.set", range_args, timeout),
        )
    else:
        range_response = None

    args: dict[str, Any] = {
        "channel": canonical,
        "duration_ms": int(duration_ms),
    }
    if interval_ms is not None:
        args["interval_ms"] = int(interval_ms)
    response = client.call(
        "measure.read",
        args,
        timeout=timeout_for_command("measure.read", args, timeout),
    )
    frames = []
    if range_response is not None:
        frames.append(range_response)
    frames.append(response)
    return MeasureOutcome(result=response.get("result") or {}, frames=frames)


def collect_telemetry(
    client: UdbClient,
    *,
    channels: Iterable[str],
    interval_ms: int,
    duration_ms: int,
    on_frame: Callable[[Mapping[str, Any]], None] | None = None,
    timeout: float | None = None,
    grace_ms: int | None = None,
) -> TelemetryOutcome:
    """Start telemetry, collect events for ``duration_ms``, then stop.

    ``duration_ms`` is a host-side collection window; the protocol has no
    duration for telemetry. A short grace period (at most half an interval,
    capped at 50 ms) is added so the last scheduled sample is not lost. The
    collection is best-effort, so the number of samples can be slightly lower
    or higher than ``duration_ms / interval_ms``.

    ``on_frame`` is invoked for the start response, every event in arrival
    order, and the stop response. Events that race with the stop response are
    delivered after it. If interrupted, telemetry is stopped best-effort before
    the exception propagates.
    """

    canonical = normalize_channels(list(channels))
    interval = int(interval_ms)
    duration = int(duration_ms)
    if duration < 0:
        raise ValueError("duration_ms must not be negative")
    if grace_ms is None:
        grace_ms = min(TELEMETRY_GRACE_MAX_MS, max(0, interval // 2))

    start_args = {"channels": canonical, "interval_ms": interval}
    start_response = client.call(
        "telemetry.start",
        start_args,
        timeout=timeout_for_command("telemetry.start", start_args, timeout),
    )
    frames: list[dict[str, Any]] = [start_response]
    if on_frame is not None:
        on_frame(start_response)

    events: list[dict[str, Any]] = []
    samples: list[dict[str, Any]] = []

    def record(event: Mapping[str, Any]) -> None:
        events.append(dict(event))
        if event.get("event") == "telemetry.sample":
            samples.append(dict(event))
        frames.append(dict(event))
        if on_frame is not None:
            on_frame(event)

    deadline = time.monotonic() + duration / 1000.0 + max(0, grace_ms) / 1000.0
    stop_response: dict[str, Any] | None = None
    try:
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            event = client.poll_event(timeout=min(remaining, 0.1))
            if event is not None:
                record(event)
        stop_response = client.call(
            "telemetry.stop",
            {},
            timeout=timeout_for_command("telemetry.stop", {}, timeout),
        )
        frames.append(stop_response)
        if on_frame is not None:
            on_frame(stop_response)
        # Events that were already in flight when the stop response arrived.
        while True:
            event = client.poll_event(0.0)
            if event is None:
                break
            record(event)
    except BaseException:
        try:
            client.call(
                "telemetry.stop",
                {},
                timeout=timeout_for_command("telemetry.stop", {}, timeout),
            )
        except Exception:
            pass
        raise

    return TelemetryOutcome(
        samples=samples,
        events=events,
        frames=frames,
        start_response=start_response,
        stop_response=stop_response,
    )
