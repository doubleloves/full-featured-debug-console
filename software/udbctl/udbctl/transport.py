"""Byte/line transports used by the UDB-CTL host client.

Two transports are provided:

* :class:`SubprocessTransport` - spawn a JSONL device process (by default the
  built-in simulator: ``python -m udbctl serve``) and talk over its
  stdin/stdout pipes. This is what ``udbctl --device sim`` uses, so even the
  simulator path exercises the real JSONL protocol.
* :class:`SerialTransport` - talk to a UDB-CTL USB CDC ACM serial port using
  pyserial (optional dependency).
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
from typing import Sequence


class TransportError(Exception):
    """Transport-level failure (cannot open, write, or read the link)."""


class Transport:
    """Minimal line-oriented transport interface."""

    def open(self) -> None:  # pragma: no cover - interface
        raise NotImplementedError

    def send_line(self, line: str) -> None:  # pragma: no cover - interface
        raise NotImplementedError

    def readline(self) -> str | None:  # pragma: no cover - interface
        """Return the next line without its line ending, or None on EOF."""

        raise NotImplementedError

    def close(self) -> None:  # pragma: no cover - interface
        raise NotImplementedError

    def describe(self) -> str:  # pragma: no cover - interface
        return "transport"

    def stderr_text(self) -> str:
        return ""


class SubprocessTransport(Transport):
    """Talk JSONL to a child process over stdin/stdout pipes."""

    def __init__(
        self,
        argv: Sequence[str],
        *,
        env: dict[str, str] | None = None,
        cwd: str | None = None,
    ) -> None:
        self.argv = [str(a) for a in argv]
        self._env = env
        self._cwd = cwd
        self._proc: subprocess.Popen[str] | None = None
        self._stderr = ""
        self._lock = threading.Lock()

    def open(self) -> None:
        if self._proc is not None:
            return
        try:
            self._proc = subprocess.Popen(
                self.argv,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                env=self._env,
                cwd=self._cwd,
            )
        except OSError as exc:
            raise TransportError(
                f"cannot start device process {' '.join(self.argv)!r}: {exc}"
            ) from exc

    def _require_proc(self) -> subprocess.Popen[str]:
        if self._proc is None:
            raise TransportError("transport is not open")
        return self._proc

    def _collect_stderr(self) -> str:
        proc = self._proc
        if proc is None or proc.stderr is None:
            return self._stderr
        with self._lock:
            if self._stderr:
                return self._stderr
            if proc.poll() is None:
                return ""
            try:
                self._stderr = proc.stderr.read() or ""
            except (OSError, ValueError):
                self._stderr = ""
            return self._stderr

    def stderr_text(self) -> str:
        return self._collect_stderr()

    def send_line(self, line: str) -> None:
        proc = self._require_proc()
        if proc.stdin is None:
            raise TransportError("device stdin is closed")
        try:
            proc.stdin.write(line + "\n")
            proc.stdin.flush()
        except (BrokenPipeError, OSError, ValueError) as exc:
            detail = self._collect_stderr().strip()
            suffix = f": {detail}" if detail else ""
            raise TransportError(f"cannot write to device process{suffix}") from exc

    def readline(self) -> str | None:
        proc = self._require_proc()
        if proc.stdout is None:
            return None
        try:
            line = proc.stdout.readline()
        except (OSError, ValueError) as exc:
            if proc.poll() is not None:
                self._collect_stderr()
                return None
            raise TransportError(f"cannot read from device process: {exc}") from exc
        if line == "":
            # Device closed stdout / exited. Give it a moment to flush stderr.
            try:
                proc.wait(timeout=0.5)
            except subprocess.TimeoutExpired:
                pass
            self._collect_stderr()
            return None
        return line.rstrip("\r\n")

    def close(self) -> None:
        proc = self._proc
        if proc is None:
            return
        self._proc = None
        try:
            if proc.stdin is not None:
                proc.stdin.close()
        except (OSError, ValueError):
            pass
        try:
            proc.wait(timeout=1.0)
        except subprocess.TimeoutExpired:
            proc.terminate()
            try:
                proc.wait(timeout=1.0)
            except subprocess.TimeoutExpired:
                proc.kill()
                try:
                    proc.wait(timeout=1.0)
                except subprocess.TimeoutExpired:
                    pass
        if proc.stderr is not None:
            try:
                self._stderr = proc.stderr.read() or self._stderr
            except (OSError, ValueError):
                pass
        for stream in (proc.stdout, proc.stderr):
            try:
                if stream is not None:
                    stream.close()
            except (OSError, ValueError):
                pass

    def describe(self) -> str:
        return "subprocess:" + " ".join(self.argv)


class SerialTransport(Transport):
    """Talk JSONL to a UDB-CTL serial/USB-CDC port via pyserial."""

    def __init__(
        self,
        port: str,
        baudrate: int = 115200,
        *,
        read_timeout: float = 0.05,
        write_timeout: float = 2.0,
    ) -> None:
        self.port = port
        self.baudrate = baudrate
        self._read_timeout = read_timeout
        self._write_timeout = write_timeout
        self._serial = None
        self._buffer = bytearray()
        self._closed = False
        self._lock = threading.Lock()

    def open(self) -> None:
        if self._serial is not None:
            return
        try:
            import serial  # type: ignore[import-untyped]
        except ImportError as exc:  # pragma: no cover - depends on environment
            raise TransportError(
                "pyserial is required for --device serial; install it with "
                "'python -m pip install pyserial'"
            ) from exc
        try:
            self._serial = serial.Serial(
                port=self.port,
                baudrate=self.baudrate,
                timeout=self._read_timeout,
                write_timeout=self._write_timeout,
            )
        except Exception as exc:
            raise TransportError(
                f"cannot open serial port {self.port!r}: {exc}"
            ) from exc
        self._closed = False
        self._buffer = bytearray()

    def send_line(self, line: str) -> None:
        if self._serial is None or self._closed:
            raise TransportError("serial transport is not open")
        data = (line + "\n").encode("utf-8")
        with self._lock:
            try:
                self._serial.write(data)
                self._serial.flush()
            except Exception as exc:
                raise TransportError(
                    f"cannot write to serial port {self.port!r}: {exc}"
                ) from exc

    def readline(self) -> str | None:
        while True:
            newline = self._buffer.find(b"\n")
            if newline >= 0:
                raw = bytes(self._buffer[:newline])
                del self._buffer[: newline + 1]
                return raw.decode("utf-8", errors="replace").rstrip("\r")
            if self._closed or self._serial is None:
                return None
            try:
                waiting = int(getattr(self._serial, "in_waiting", 0) or 0)
                chunk = self._serial.read(waiting if waiting > 0 else 1)
            except Exception as exc:
                if self._closed:
                    return None
                raise TransportError(
                    f"cannot read from serial port {self.port!r}: {exc}"
                ) from exc
            if chunk:
                self._buffer.extend(chunk)

    def close(self) -> None:
        self._closed = True
        serial_port = self._serial
        self._serial = None
        if serial_port is not None:
            try:
                serial_port.close()
            except Exception:
                pass

    def describe(self) -> str:
        return f"serial:{self.port}@{self.baudrate}"


def simulator_env() -> dict[str, str]:
    """Environment for a child simulator that imports this package checkout.

    The package parent directory is prepended to ``PYTHONPATH`` so
    ``python -m udbctl serve`` works even when ``udbctl`` is not installed and
    the CLI was invoked from another working directory.
    """

    package_parent = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    env = os.environ.copy()
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = (
        package_parent + (os.pathsep + existing if existing else "")
    )
    return env


def simulator_transport(
    *,
    source: str | None = None,
    state_file: str | None = None,
    fresh: bool = False,
    extra_argv: Sequence[str] | None = None,
) -> SubprocessTransport:
    """Build a subprocess transport running the built-in JSONL simulator."""

    argv = [sys.executable, "-m", "udbctl", "serve"]
    if source:
        argv += ["--source", source]
    if state_file:
        argv += ["--state-file", state_file]
    if fresh:
        argv += ["--fresh"]
    if extra_argv:
        argv += list(extra_argv)
    return SubprocessTransport(argv, env=simulator_env())
