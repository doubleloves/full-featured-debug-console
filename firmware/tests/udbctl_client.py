"""Minimal UDB-CTL JSONL client used by the host unittest suite.

Spawns firmware/build-host/udb_host and speaks JSONL over stdin/stdout. The
harness is single-threaded and strictly ordered, so a request's response is
matched by id and any events emitted while waiting are collected in
`Reply.events`. Events emitted just after the response (the normal order for
power.state / telemetry caused by a command) are drained with a short
non-blocking wait.

Only the standard library is used (pytest is not required).
"""

import json
import os
import select
import subprocess
import time

_DEFAULT_BINARY = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "build-host",
    "udb_host",
)


class UdbClientError(RuntimeError):
    """Harness/protocol transport failure (not a protocol error response)."""


class UdbTimeout(UdbClientError):
    pass


class Reply:
    def __init__(self, raw, events):
        self.raw = raw
        self.events = events

    @property
    def ok(self):
        return self.raw.get("ok") is True

    @property
    def result(self):
        return self.raw.get("result")

    @property
    def error(self):
        return self.raw.get("error")

    @property
    def code(self):
        return (self.raw.get("error") or {}).get("code")

    @property
    def id(self):
        return self.raw.get("id")

    def __repr__(self):
        return "Reply(%r, events=%r)" % (self.raw, self.events)


class UdbClient:
    def __init__(self, binary=None, timeout=10.0):
        self.binary = binary or os.environ.get("UDB_HOST_BIN") or _DEFAULT_BINARY
        if not os.path.isfile(self.binary):
            raise UdbClientError(
                "host harness not found at %s; run `make -C firmware host` first" % self.binary
            )
        self.proc = subprocess.Popen(
            [self.binary],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            bufsize=0,
        )
        self.timeout = timeout
        self._buf = b""
        self._next_id = 0
        self.stderr = ""
        self.returncode = None

    # -- low level ---------------------------------------------------------

    def _send_raw(self, line):
        self.proc.stdin.write(line.encode("utf-8") + b"\n")
        self.proc.stdin.flush()

    def _read_line(self, timeout):
        deadline = time.monotonic() + timeout
        while b"\n" not in self._buf:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise UdbTimeout("timed out waiting for harness output")
            ready, _, _ = select.select([self.proc.stdout], [], [], remaining)
            if not ready:
                raise UdbTimeout("timed out waiting for harness output")
            chunk = os.read(self.proc.stdout.fileno(), 65536)
            if not chunk:
                self._collect_stderr()
                raise UdbClientError(
                    "harness exited unexpectedly (rc=%r, stderr=%r)"
                    % (self.proc.poll(), self.stderr)
                )
            self._buf += chunk
        raw, self._buf = self._buf.split(b"\n", 1)
        return raw.decode("utf-8")

    def _read_object(self, timeout):
        return json.loads(self._read_line(timeout))

    def _collect_stderr(self):
        try:
            if self.proc.poll() is not None:
                self.stderr = self.proc.stderr.read().decode("utf-8", "replace")
        except Exception:  # pragma: no cover - best effort diagnostics
            pass

    def _drain_events(self, events, timeout=0.02):
        """Pick up events written immediately after a response."""
        while True:
            try:
                obj = self._read_object(timeout)
            except UdbTimeout:
                return
            if "event" in obj:
                events.append(obj)
            else:
                raise UdbClientError("unexpected response while draining events: %r" % (obj,))

    def _read_until_response(self, timeout):
        deadline = time.monotonic() + timeout
        events = []
        while True:
            remaining = max(0.001, deadline - time.monotonic())
            obj = self._read_object(remaining)
            if "event" in obj:
                events.append(obj)
            else:
                return obj, events

    # -- public API --------------------------------------------------------

    def send_raw(self, line):
        """Send a raw line (without newline) and do not read a response."""
        self._send_raw(line)

    def read_object(self, timeout=None):
        """Read one JSON object emitted by the harness (response or event)."""
        return self._read_object(self.timeout if timeout is None else timeout)

    def request(self, cmd, args=None, timeout=None, drain=True):
        self._next_id += 1
        rid = self._next_id
        message = {"id": rid, "cmd": cmd}
        if args is not None:
            message["args"] = args
        self._send_raw(json.dumps(message, separators=(",", ":")))
        obj, events = self._read_until_response(self.timeout if timeout is None else timeout)
        if obj.get("id") != rid:
            raise UdbClientError(
                "response id mismatch: expected %r, got %r (events=%r)" % (rid, obj, events)
            )
        if drain:
            self._drain_events(events)
        return Reply(obj, events)

    def request_raw(self, raw, timeout=None, drain=True):
        """Send an arbitrary line and return the first response object.

        Used for framing tests where the response id is 0 or intentionally
        invalid. Events preceding the response are collected.
        """
        self._send_raw(raw)
        obj, events = self._read_until_response(self.timeout if timeout is None else timeout)
        if drain:
            self._drain_events(events)
        return Reply(obj, events)

    def control(self, line, timeout=None):
        """Send a harness control line, then use info as a barrier.

        Returns the barrier Reply; events produced by the control (e.g. a
        SOURCE-change power.state) are in Reply.events.
        """
        self._send_raw(line)
        return self.request("info", timeout=timeout)

    def advance(self, ms, timeout=None):
        """Advance virtual time deterministically, then use info as a barrier."""
        self._send_raw("@advance %d" % int(ms))
        return self.request("info", timeout=timeout)

    def close(self):
        if self.proc.poll() is None:
            try:
                self.proc.stdin.close()
            except Exception:  # pragma: no cover
                pass
            try:
                self.proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        try:
            self.stderr = self.proc.stderr.read().decode("utf-8", "replace")
        except Exception:  # pragma: no cover
            pass
        for stream in (self.proc.stdout, self.proc.stderr):
            try:
                stream.close()
            except Exception:  # pragma: no cover
                pass
        self.returncode = self.proc.returncode
        return self.returncode, self.stderr
