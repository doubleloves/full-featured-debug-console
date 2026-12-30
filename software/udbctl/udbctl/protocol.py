"""UDB-CTL JSONL protocol primitives and shared validation helpers.

Reference: ``docs/report_v0.5.html`` sections 6.2-6.4, with the changes
documented in v0.6-v0.9 (input telemetry, auto range, external supply 0-30 V /
5 A, target 2 A continuous / 3 A limit, ``ilim_ma`` 500-3000 mA).

The committed firmware core (``firmware/src/udb_core.c`` and
``firmware/README.md``) is canonical for the shared UDB-CTL subset:

* request ``id`` is required (1..4294967295); malformed requests / invalid ids
  get a response with ``id: 0``;
* unknown request *args* are ignored (unknown top-level fields too);
* channels are ``target``, ``ext`` and ``pd`` on the wire. This host also
  accepts ``input`` as a local alias of ``pd`` and maps it before sending;
* max request line length is 1024 bytes, and blank lines are ignored;
* error codes are ``E_ARG``/``E_RANGE``/``E_STATE``/``E_SAFETY``/``E_HW``/
  ``E_UNKNOWN`` (``E_BUSY``/``E_TIMEOUT`` are reserved).

Wire format
-----------
One UTF-8 JSON object per line, terminated by LF. Requests and responses are
matched by ``id``; events are pushed asynchronously and carry no request id.

    -> {"id":1,"cmd":"info"}
    <- {"id":1,"ok":true,"result":{...}}
    <- {"event":"telemetry.sample","ts_ms":1234,"data":{...}}
    <- {"id":2,"ok":false,"error":{"code":"E_STATE","message":"..."}}
"""

from __future__ import annotations

import json
from typing import Any, Iterable, Mapping

PROTOCOL_NAME = "UDB-CTL/1"
MAX_REQUEST_ID = 2**32 - 1
LINE_MAX_BYTES = 1024  # excluding trailing CR/LF, as in firmware

# Error codes defined by the UDB-CTL specification.
E_ARG = "E_ARG"
E_RANGE = "E_RANGE"
E_STATE = "E_STATE"
E_BUSY = "E_BUSY"
E_HW = "E_HW"
E_TIMEOUT = "E_TIMEOUT"
E_SAFETY = "E_SAFETY"
E_UNKNOWN = "E_UNKNOWN"
DEVICE_ERROR_CODES = (
    E_ARG,
    E_RANGE,
    E_STATE,
    E_BUSY,
    E_HW,
    E_TIMEOUT,
    E_SAFETY,
    E_UNKNOWN,
)

# Host-side (not emitted by a device) error codes used by the CLI/client.
E_IO = "E_IO"
E_HOST = "E_HOST"

# Canonical wire channel names, matching firmware. "input" (the v0.6/v0.7 host
# name) is accepted as a host-side alias and mapped to "pd" before sending.
CHANNELS = ("target", "ext", "pd")
CHANNEL_ALIASES = {
    "target": "target",
    "ext": "ext",
    "pd": "pd",
    "input": "pd",
}
MAX_TELEMETRY_CHANNELS = 3


class ProtocolError(Exception):
    """A malformed request or a command rejected by the device.

    ``request_id`` is the request id that could be correlated. Uncorrelatable
    requests (invalid JSON, non-object root, missing/invalid id) use ``0``,
    matching firmware.
    """

    def __init__(self, code: str, message: str, request_id: int = 0):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.request_id = request_id


# ---------------------------------------------------------------------------
# Envelope helpers
# ---------------------------------------------------------------------------


def encode_message(message: Mapping[str, Any]) -> str:
    """Encode one JSONL frame without embedded newlines."""

    if not isinstance(message, Mapping):
        raise TypeError("a protocol frame must be a mapping")
    return json.dumps(
        message,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    )


def ok_response(request_id: int, result: Any) -> dict[str, Any]:
    return {"id": request_id, "ok": True, "result": result}


def error_response(request_id: int, code: str, message: str) -> dict[str, Any]:
    return {
        "id": request_id,
        "ok": False,
        "error": {"code": code, "message": str(message)},
    }


def event_message(event: str, ts_ms: int, data: Mapping[str, Any]) -> dict[str, Any]:
    return {"event": event, "ts_ms": int(ts_ms), "data": dict(data)}


def is_valid_request_id(value: Any) -> bool:
    return (
        isinstance(value, int)
        and not isinstance(value, bool)
        and 1 <= value <= MAX_REQUEST_ID
    )


# ---------------------------------------------------------------------------
# Request decoding
# ---------------------------------------------------------------------------


def validate_request(obj: Any) -> dict[str, Any]:
    """Validate a decoded request object and return ``{"id","cmd","args"}``.

    Unknown top-level fields and unknown argument keys are ignored for forward
    compatibility (matching firmware). ``args: null`` is rejected like any
    non-object args. Requests that cannot be correlated use id ``0``.
    """

    if not isinstance(obj, dict):
        raise ProtocolError(E_ARG, "request must be a JSON object", 0)
    if "id" not in obj:
        raise ProtocolError(E_ARG, "id must be an integer in 1..4294967295", 0)
    request_id = obj["id"]
    if not is_valid_request_id(request_id):
        raise ProtocolError(E_ARG, "id must be an integer in 1..4294967295", 0)
    cmd = obj.get("cmd")
    if not isinstance(cmd, str) or cmd == "":
        raise ProtocolError(E_ARG, "cmd must be a non-empty string", request_id)
    args = obj.get("args", {})
    if not isinstance(args, dict):
        raise ProtocolError(E_ARG, "args must be an object", request_id)
    return {"id": request_id, "cmd": cmd, "args": args}


def _reject_json_constant(token: str) -> Any:
    raise ValueError(f"invalid JSON constant {token}")


def parse_request_line(line: str) -> dict[str, Any]:
    """Parse and validate one JSONL request line.

    Applies the firmware framing rules: trailing CR/LF is stripped, blank /
    whitespace-only lines are rejected here (the server skips them before
    calling), lines longer than 1024 bytes are rejected with id 0, and
    NaN/Infinity are not valid JSON.
    """

    if not isinstance(line, str):
        raise ProtocolError(E_ARG, "request line must be text", 0)
    raw = line.rstrip("\r\n")
    if len(raw.encode("utf-8")) > LINE_MAX_BYTES:
        raise ProtocolError(E_ARG, "line too long", 0)
    text = raw.strip()
    if not text:
        raise ProtocolError(E_ARG, "empty request line", 0)
    try:
        obj = json.loads(text, parse_constant=_reject_json_constant)
    except (json.JSONDecodeError, ValueError):
        raise ProtocolError(E_ARG, "invalid JSON", 0) from None
    return validate_request(obj)


# ---------------------------------------------------------------------------
# Argument validation helpers (used by the simulator and YAML validator)
# ---------------------------------------------------------------------------

_MISSING = object()


def is_int(value: Any) -> bool:
    """True for JSON integers; booleans are not accepted as integers."""

    return isinstance(value, int) and not isinstance(value, bool)


def require_int(
    args: Mapping[str, Any],
    name: str,
    *,
    minimum: int | None = None,
    maximum: int | None = None,
    default: Any = _MISSING,
) -> int:
    if name not in args:
        if default is _MISSING:
            raise ProtocolError(E_ARG, f"missing required argument '{name}'")
        return default
    value = args[name]
    if not is_int(value):
        raise ProtocolError(E_ARG, f"argument '{name}' must be an integer")
    if minimum is not None and value < minimum:
        raise ProtocolError(
            E_RANGE, f"argument '{name}' must be in {minimum}..{maximum} (got {value})"
        )
    if maximum is not None and value > maximum:
        raise ProtocolError(
            E_RANGE, f"argument '{name}' must be in {minimum}..{maximum} (got {value})"
        )
    return value


def require_enum(
    args: Mapping[str, Any],
    name: str,
    allowed: Iterable[str],
    *,
    default: Any = _MISSING,
) -> str:
    choices = tuple(allowed)
    if name not in args:
        if default is _MISSING:
            raise ProtocolError(E_ARG, f"missing required argument '{name}'")
        return default
    value = args[name]
    if not isinstance(value, str) or value not in choices:
        raise ProtocolError(
            E_ARG, f"argument '{name}' must be one of: {', '.join(choices)}"
        )
    return value


def require_str(
    args: Mapping[str, Any],
    name: str,
    *,
    default: Any = _MISSING,
    allow_empty: bool = False,
) -> str:
    if name not in args:
        if default is _MISSING:
            raise ProtocolError(E_ARG, f"missing required argument '{name}'")
        return default
    value = args[name]
    if not isinstance(value, str) or (not allow_empty and not value):
        raise ProtocolError(E_ARG, f"argument '{name}' must be a non-empty string")
    return value


def reject_unknown_keys(args: Mapping[str, Any], allowed: Iterable[str]) -> None:
    unknown = sorted(set(args) - set(allowed))
    if unknown:
        raise ProtocolError(E_ARG, "unknown argument(s): " + ", ".join(unknown))


def normalize_channel(value: Any) -> str:
    """Return the canonical wire channel name (``input`` is an alias of ``pd``)."""

    if not isinstance(value, str) or value not in CHANNEL_ALIASES:
        raise ProtocolError(
            E_ARG, "channel must be one of: target, ext, pd (alias: input)"
        )
    return CHANNEL_ALIASES[value]


def normalize_channels(values: Any) -> list[str]:
    """Validate a telemetry channel list like firmware (order preserved).

    Must be a non-empty array of at most 3 channel names from target/ext/pd
    (``input`` is accepted as a host alias for pd); duplicates are rejected.
    """

    if not isinstance(values, list) or not values:
        raise ProtocolError(E_ARG, "channels must be a non-empty array")
    if len(values) > MAX_TELEMETRY_CHANNELS:
        raise ProtocolError(E_ARG, "channels must contain at most 3 entries")
    channels: list[str] = []
    for item in values:
        channel = normalize_channel(item)
        if channel in channels:
            raise ProtocolError(E_ARG, "duplicate channel")
        channels.append(channel)
    return channels


# ---------------------------------------------------------------------------
# Unit helpers
# ---------------------------------------------------------------------------


def milliwatts(mv: int, ma: int) -> int:
    """Power in mW from mV and mA, rounded half up (inputs are non-negative)."""

    return (int(mv) * int(ma) + 500) // 1000


def mean_int(values: Iterable[int]) -> int:
    """Arithmetic mean rounded half up; empty input yields 0."""

    items = [int(v) for v in values]
    if not items:
        return 0
    return (2 * sum(items) + len(items)) // (2 * len(items))
