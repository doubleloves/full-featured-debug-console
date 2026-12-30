"""Host-side UDB-CTL JSONL client.

The client owns a background reader thread so that asynchronous events are
buffered while requests are in flight and can be consumed afterwards. Only one
request is outstanding at a time, as required by the protocol.
"""

from __future__ import annotations

import json
import threading
import time
from collections import deque
from typing import Any, Mapping

from .protocol import (
    E_IO,
    E_TIMEOUT,
    MAX_REQUEST_ID,
    encode_message,
    is_valid_request_id,
)
from .transport import Transport, TransportError


class UdbError(Exception):
    """A device error envelope or a host-side transport failure.

    ``code`` uses the documented device error codes (``E_STATE`` ...). Host-side
    failures use ``E_IO``/``E_TIMEOUT``. For device errors, ``response`` holds
    the complete error envelope (useful for JSONL output).
    """

    def __init__(
        self,
        code: str,
        message: str,
        request_id: int | None = None,
        response: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.request_id = request_id
        self.response = response


class UdbClient:
    """Synchronous JSONL request/event client over a transport."""

    def __init__(self, transport: Transport, *, default_timeout: float = 10.0) -> None:
        self._transport = transport
        self._default_timeout = float(default_timeout)
        self._condition = threading.Condition()
        self._responses: dict[Any, dict[str, Any]] = {}
        self._events: deque[dict[str, Any]] = deque()
        self._closed = False
        self._io_error: BaseException | None = None
        self._bad_lines = 0
        self._request_lock = threading.Lock()
        self._started = False
        self._reader_thread: threading.Thread | None = None
        self._next_id = 1

    # -- lifecycle ------------------------------------------------------

    def start(self) -> "UdbClient":
        if self._started:
            return self
        if self._closed:
            raise UdbError(E_IO, "client is closed")
        self._transport.open()
        self._started = True
        self._reader_thread = threading.Thread(
            target=self._read_loop, name="udbctl-client-reader", daemon=True
        )
        self._reader_thread.start()
        return self

    def close(self) -> None:
        was_started = self._started
        self._started = False
        try:
            self._transport.close()
        except Exception:
            pass
        with self._condition:
            self._closed = True
            self._condition.notify_all()
        thread = self._reader_thread
        if was_started and thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2.0)

    def __enter__(self) -> "UdbClient":
        return self.start()

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    # -- reader thread --------------------------------------------------

    def _read_loop(self) -> None:
        try:
            while True:
                line = self._transport.readline()
                if line is None:
                    break
                text = line.strip()
                if not text:
                    continue
                try:
                    message = json.loads(text)
                except (json.JSONDecodeError, ValueError):
                    with self._condition:
                        self._bad_lines += 1
                    continue
                if not isinstance(message, dict):
                    with self._condition:
                        self._bad_lines += 1
                    continue
                with self._condition:
                    if isinstance(message.get("event"), str):
                        self._events.append(message)
                    elif "id" in message and isinstance(message.get("ok"), bool):
                        self._responses[message["id"]] = message
                    else:
                        self._bad_lines += 1
                    self._condition.notify_all()
        except Exception as exc:
            with self._condition:
                self._io_error = exc
        finally:
            with self._condition:
                self._closed = True
                self._condition.notify_all()

    # -- errors ---------------------------------------------------------

    @property
    def bad_lines(self) -> int:
        """Number of unparseable or unrecognised lines ignored so far."""

        return self._bad_lines

    @property
    def closed(self) -> bool:
        return self._closed

    def _closed_message(self, detail: str = "device connection closed") -> str:
        parts = [detail]
        with self._condition:
            io_error = self._io_error
        if io_error is not None:
            parts.append(f"io error: {io_error}")
        try:
            stderr = self._transport.stderr_text()
        except Exception:
            stderr = ""
        if stderr and stderr.strip():
            parts.append(f"device stderr: {stderr.strip()}")
        return "; ".join(parts)

    # -- low-level writes ----------------------------------------------

    def send_raw_line(self, line: str) -> None:
        """Write one line without waiting for a response.

        For advanced use and test-harness controls (the firmware host harness
        accepts ``@source``/``@advance`` control lines). Do not call this while
        another request is in flight. Newlines inside ``line`` are rejected.
        """

        if not isinstance(line, str) or "\n" in line or "\r" in line:
            raise ValueError("raw line must be a single line of text")
        with self._request_lock:
            if not self._started:
                self.start()
            try:
                self._transport.send_line(line)
            except TransportError as exc:
                raise UdbError(E_IO, str(exc)) from exc

    # -- requests -------------------------------------------------------

    def _allocate_id(self) -> int:
        request_id = self._next_id
        self._next_id = 1 if request_id >= MAX_REQUEST_ID else request_id + 1
        return request_id

    def call(
        self,
        cmd: str,
        args: Mapping[str, Any] | None = None,
        *,
        timeout: float | None = None,
        request_id: int | None = None,
    ) -> dict[str, Any]:
        """Send one request and return the full successful response envelope.

        Raises :class:`UdbError` for device error envelopes and transport
        failures. If the request times out the connection is closed (the
        protocol allows only one outstanding request, so the stream can no
        longer be trusted) and ``E_TIMEOUT`` is raised.
        """

        if not isinstance(cmd, str) or not cmd:
            raise ValueError("cmd must be a non-empty string")
        if args is not None and not isinstance(args, Mapping):
            raise ValueError("args must be a mapping or None")
        if request_id is not None and not is_valid_request_id(request_id):
            raise ValueError("request_id must be an integer in 1..4294967295")
        effective_timeout = self._default_timeout if timeout is None else float(timeout)
        if effective_timeout <= 0:
            raise ValueError("timeout must be positive")

        with self._request_lock:
            if not self._started:
                self.start()
            if request_id is None:
                request_id = self._allocate_id()
            else:
                if request_id >= self._next_id:
                    self._next_id = (
                        1 if request_id >= MAX_REQUEST_ID else request_id + 1
                    )
            request: dict[str, Any] = {"id": request_id, "cmd": cmd}
            if args:
                request["args"] = dict(args)
            try:
                self._transport.send_line(encode_message(request))
            except TransportError as exc:
                raise UdbError(E_IO, str(exc), request_id) from exc
            except Exception as exc:
                raise UdbError(
                    E_IO, f"cannot send request: {exc}", request_id
                ) from exc

            deadline = time.monotonic() + effective_timeout
            response: dict[str, Any] | None = None
            timed_out = False
            with self._condition:
                while True:
                    if request_id in self._responses:
                        response = self._responses.pop(request_id)
                        break
                    if self._closed:
                        break
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        timed_out = True
                        break
                    self._condition.wait(remaining)
                if response is None and not timed_out and self._closed:
                    pass  # handled below

            if timed_out:
                self.close()
                raise UdbError(
                    E_TIMEOUT,
                    f"no response to {cmd!r} within {effective_timeout:g}s",
                    request_id,
                )
            if response is None:
                raise UdbError(
                    E_IO, self._closed_message(), request_id
                )

            if not response.get("ok"):
                error = response.get("error")
                if not isinstance(error, dict):
                    error = {}
                code = str(error.get("code") or "E_HW")
                message = str(error.get("message") or "device returned ok=false")
                raise UdbError(
                    code,
                    message,
                    response.get("id") if isinstance(response.get("id"), int) else request_id,
                    response,
                )
            return response

    def request(
        self,
        cmd: str,
        args: Mapping[str, Any] | None = None,
        *,
        timeout: float | None = None,
    ) -> Any:
        """Send one request and return only its ``result`` value."""

        return self.call(cmd, args, timeout=timeout).get("result")

    # -- events ---------------------------------------------------------

    def poll_event(self, timeout: float = 0.0) -> dict[str, Any] | None:
        """Return the next asynchronous event, or None if none arrives in time."""

        deadline = time.monotonic() + max(0.0, float(timeout))
        with self._condition:
            while not self._events:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return None
                self._condition.wait(remaining)
            return self._events.popleft()

    def drain_events(self) -> list[dict[str, Any]]:
        """Return and clear all currently buffered events."""

        with self._condition:
            events = list(self._events)
            self._events.clear()
            return events

    def event_count(self) -> int:
        with self._condition:
            return len(self._events)
