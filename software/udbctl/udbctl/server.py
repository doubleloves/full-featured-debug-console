"""JSONL stdin/stdout server loop for a UDB-CTL device object.

Run ``python -m udbctl serve`` to expose the simulator on stdin/stdout. The
loop is single-threaded with respect to requests (one outstanding request at a
time, executed in order) and uses a small reader thread so that telemetry
events can be emitted while waiting for the next request.
"""

from __future__ import annotations

import queue
import sys
import threading
from typing import Any, IO

from .protocol import ProtocolError, encode_message, error_response, parse_request_line


class _Eof:
    pass


class _ReadFailure:
    def __init__(self, message: str):
        self.message = message


_EOF = _Eof()


class ServerOutputClosed(Exception):
    """The downstream reader closed its end of the output pipe."""


class JsonlServer:
    """Bridge a device object (``handle_request``/``drain_events``) to JSONL."""

    def __init__(
        self,
        device: Any,
        in_stream: IO[str] | None = None,
        out_stream: IO[str] | None = None,
    ) -> None:
        self.device = device
        self.in_stream = in_stream if in_stream is not None else sys.stdin
        self.out_stream = out_stream if out_stream is not None else sys.stdout
        self._write_lock = threading.Lock()
        self._queue: "queue.Queue[Any]" = queue.Queue()
        self._output_closed = False

    # -- output ---------------------------------------------------------

    def _write(self, message: dict[str, Any]) -> None:
        if self._output_closed:
            raise ServerOutputClosed()
        line = encode_message(message) + "\n"
        with self._write_lock:
            try:
                self.out_stream.write(line)
                self.out_stream.flush()
            except (BrokenPipeError, OSError, ValueError) as exc:
                self._output_closed = True
                raise ServerOutputClosed() from exc

    def _flush_events(self) -> None:
        events = self.device.drain_events()
        for event in events:
            self._write(event)

    # -- input ----------------------------------------------------------

    def _reader(self) -> None:
        try:
            while True:
                line = self.in_stream.readline()
                if line == "":
                    break
                self._queue.put(line)
        except Exception as exc:  # pragma: no cover - platform/pipe dependent
            self._queue.put(_ReadFailure(f"{type(exc).__name__}: {exc}"))
        finally:
            self._queue.put(_EOF)

    def _next_timeout_s(self) -> float | None:
        next_deadline = getattr(self.device, "next_deadline_ms", None)
        now_ms = getattr(self.device, "now_ms", None)
        if next_deadline is None or now_ms is None:
            return None
        deadline = next_deadline()
        if deadline is None:
            return None
        return max(0.0, (deadline - now_ms()) / 1000.0)

    # -- main loop ------------------------------------------------------

    def run(self) -> int:
        """Serve until stdin reaches EOF. Returns 0 on clean shutdown."""

        reader = threading.Thread(
            target=self._reader, name="udbctl-jsonl-reader", daemon=True
        )
        reader.start()
        try:
            self._serve_loop()
        except ServerOutputClosed:
            return 0
        try:
            self._flush_events()
        except ServerOutputClosed:
            return 0
        return 0

    def _serve_loop(self) -> None:
        while True:
            self._flush_events()
            timeout = self._next_timeout_s()
            try:
                item = self._queue.get(timeout=timeout)
            except queue.Empty:
                continue
            if item is _EOF:
                return
            if isinstance(item, _ReadFailure):
                print(
                    f"udbctl serve: input read error: {item.message}",
                    file=sys.stderr,
                )
                return
            line = item
            if not line.strip():
                continue
            try:
                request = parse_request_line(line)
            except ProtocolError as exc:
                self._write(error_response(exc.request_id, exc.code, exc.message))
                continue
            try:
                response = self.device.handle_request(request)
            except Exception as exc:  # simulator should never leak here
                response = error_response(
                    request["id"], "E_HW", f"internal error: {exc}"
                )
            self._write(response)


def serve(
    device: Any,
    in_stream: IO[str] | None = None,
    out_stream: IO[str] | None = None,
) -> int:
    """Convenience wrapper used by tests and the CLI."""

    return JsonlServer(device, in_stream=in_stream, out_stream=out_stream).run()
