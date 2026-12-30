"""Host-side formatting helpers: duration/channel parsing and CSV writers.

The wire shapes follow the committed firmware core. In particular
``measure.read`` returns nested ``avg``/``min``/``max``/``last`` objects and
``start_ms``/``end_ms``; telemetry samples carry ``target``/``ext``/``pd`` and
never an ``input`` key. The host still accepts the older host-only flat
measure fields and an ``input`` telemetry key as fallbacks so old simulator
captures can be displayed.
"""

from __future__ import annotations

import csv
import re
from pathlib import Path
from typing import Any, Iterable, Mapping

from .protocol import ProtocolError, normalize_channel

_DURATION_RE = re.compile(r"^([0-9]+(?:\.[0-9]+)?)\s*(ms|s)?$", re.IGNORECASE)

MEASURE_CSV_COLUMNS = [
    "channel",
    "samples",
    "start_ms",
    "end_ms",
    "duration_ms",
    "interval_ms",
    "avg_mv",
    "min_mv",
    "max_mv",
    "last_mv",
    "avg_ma",
    "min_ma",
    "max_ma",
    "last_ma",
    "avg_mw",
    "min_mw",
    "max_mw",
    "last_mw",
    "range",
    "range_mode",
    "range_switches",
]

TELEMETRY_CSV_COLUMNS = [
    "ts_ms",
    "target_mv",
    "target_ma",
    "target_mw",
    "ext_mv",
    "ext_ma",
    "ext_mw",
    "ext_range",
    "pd_mv",
    "pd_ma",
    "pd_mw",
]


def parse_duration_ms(value: str | int | float) -> int:
    """Parse a CLI duration such as ``2s``, ``250ms`` or ``500`` (milliseconds).

    A bare number is interpreted as milliseconds. Returns a non-negative integer
    number of milliseconds; raises ``ValueError`` on malformed input.
    """

    if isinstance(value, bool):
        raise ValueError("duration must be a number with optional 'ms'/'s' suffix")
    if isinstance(value, (int, float)):
        milliseconds = float(value)
    else:
        text = str(value).strip()
        match = _DURATION_RE.match(text)
        if not match:
            raise ValueError(
                f"invalid duration {value!r}; use e.g. '500ms', '2s' or a bare "
                "millisecond value"
            )
        number = float(match.group(1))
        unit = (match.group(2) or "ms").lower()
        milliseconds = number * 1000.0 if unit == "s" else number
    if milliseconds < 0:
        raise ValueError("duration must not be negative")
    return int(round(milliseconds))


def parse_channels_arg(value: str | Iterable[str]) -> list[str]:
    """Parse CLI channel lists into canonical wire channels.

    ``pd`` is canonical; ``input`` is accepted as a host alias. Duplicates are
    removed for CLI convenience (the device itself rejects duplicates on the
    wire, so the CLI never sends them).
    """

    if isinstance(value, str):
        raw_items = value.split(",")
    else:
        raw_items = list(value)
    channels: list[str] = []
    for item in raw_items:
        name = str(item).strip()
        if not name:
            continue
        try:
            channel = normalize_channel(name)
        except ProtocolError as exc:
            raise ValueError(exc.message) from None
        if channel not in channels:
            channels.append(channel)
    if not channels:
        raise ValueError("at least one channel is required")
    return channels


def flatten_measure_result(result: Mapping[str, Any]) -> dict[str, Any]:
    """Normalize a ``measure.read`` result for host rendering / CSV export.

    Firmware shape (canonical):
    ``{channel, samples, start_ms, end_ms, duration_ms, interval_ms,
    avg:{mv,ma,mw}, min:{...}, max:{...}, last:{...}, range, range_mode,
    range_switches}``. Legacy host-flat fields (``start_ts_ms``, ``avg_mv``,
    ``range_switched`` ...) are accepted as fallbacks.
    """

    flat: dict[str, Any] = {}
    for key in ("channel", "samples", "duration_ms", "interval_ms"):
        flat[key] = result.get(key)
    flat["start_ms"] = result.get("start_ms", result.get("start_ts_ms"))
    flat["end_ms"] = result.get("end_ms", result.get("end_ts_ms"))
    for group in ("avg", "min", "max", "last"):
        nested = result.get(group)
        for quantity in ("mv", "ma", "mw"):
            if isinstance(nested, Mapping):
                flat[f"{group}_{quantity}"] = nested.get(quantity)
            else:
                flat[f"{group}_{quantity}"] = result.get(f"{group}_{quantity}")
    flat["range"] = result.get("range")
    flat["range_mode"] = result.get("range_mode")
    if "range_switches" in result:
        flat["range_switches"] = result.get("range_switches")
    elif "range_switched" in result:
        flat["range_switches"] = 1 if result.get("range_switched") else 0
    else:
        flat["range_switches"] = None
    return flat


def _cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _write_csv(path: str | Path, header: list[str], rows: Iterable[Iterable[Any]]) -> None:
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(header)
        for row in rows:
            writer.writerow([_cell(value) for value in row])


def write_measure_csv(path: str | Path, result: Mapping[str, Any]) -> None:
    """Write the aggregate statistics returned by ``measure.read``.

    ``measure.read`` deliberately does not retain raw samples, so this file has
    one data row with average/min/max/last (flattened), sample count and timing.
    For a time-series capture use ``write_telemetry_csv`` / ``udbctl telemetry
    --csv``.
    """

    flat = flatten_measure_result(result)
    row = [flat.get(column) for column in MEASURE_CSV_COLUMNS]
    _write_csv(path, MEASURE_CSV_COLUMNS, [row])


def _telemetry_row(event: Mapping[str, Any]) -> list[Any]:
    data = event.get("data")
    if not isinstance(data, Mapping):
        data = {}
    target = data.get("target") if isinstance(data.get("target"), Mapping) else None
    ext = data.get("ext") if isinstance(data.get("ext"), Mapping) else None
    pd_data = data.get("pd")
    if not isinstance(pd_data, Mapping):
        # Legacy host simulator emitted "input"; accept it as a fallback.
        pd_data = data.get("input") if isinstance(data.get("input"), Mapping) else None

    def value(mapping: Mapping[str, Any] | None, key: str) -> Any:
        return None if mapping is None else mapping.get(key)

    return [
        event.get("ts_ms"),
        value(target, "mv"),
        value(target, "ma"),
        value(target, "mw"),
        value(ext, "mv"),
        value(ext, "ma"),
        value(ext, "mw"),
        value(ext, "range"),
        value(pd_data, "mv"),
        value(pd_data, "ma"),
        value(pd_data, "mw"),
    ]


def write_telemetry_csv(path: str | Path, events: Iterable[Mapping[str, Any]]) -> int:
    """Write ``telemetry.sample`` events as a wide CSV; returns the row count.

    Columns match the firmware sample keys (``target``, ``ext``, ``pd``). Cells
    for channels that were not subscribed (protocol ``null``) are left empty.
    """

    rows = [
        _telemetry_row(event)
        for event in events
        if event.get("event") == "telemetry.sample"
    ]
    _write_csv(path, TELEMETRY_CSV_COLUMNS, rows)
    return len(rows)
