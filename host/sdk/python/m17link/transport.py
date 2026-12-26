# SPDX-License-Identifier: MIT
"""Byte transports for the KISS link: serial (CH340 cable), TCP, simulator.

All transports have the same small interface: open(), close(), write(bytes),
read(timeout) -> bytes (may be empty), and `is_open`. Errors are raised as
TransportError so the client can reconnect.
"""
from __future__ import annotations

import contextlib
import errno
import os
import socket
import time


class TransportError(OSError):
    pass


class Transport:
    is_open = False

    def open(self) -> None: ...
    def close(self) -> None: ...
    def write(self, data: bytes) -> None: ...
    def read(self, timeout: float) -> bytes: ...
    def describe(self) -> str: return type(self).__name__


def _close_port(s) -> None:
    """Close a pyserial port. Raises while the port may still be open.

    Linux gives a descriptor back even when close() reports an error, and pyserial keeps the number: closing again
    would close whatever file has it by then. So after a failure the number is looked at: if it is no longer the
    port, it is forgotten without another close (POSIX; elsewhere the error stands)."""
    fd = getattr(s, "fd", None) if os.name == "posix" else None
    port = None
    if isinstance(fd, int):
        with contextlib.suppress(OSError):
            port = os.fstat(fd).st_rdev
    try:
        s.close()
    except Exception:
        if not port:
            raise
        try:
            if os.fstat(fd).st_rdev == port:
                raise
        except OSError as e:
            if e.errno != errno.EBADF:
                raise
        s.fd, s.is_open = None, False
        for name in ("pipe_abort_read_r", "pipe_abort_read_w", "pipe_abort_write_r", "pipe_abort_write_w"):
            pipe = getattr(s, name, None)          # ours, and pyserial did not reach them
            if pipe is not None:
                setattr(s, name, None)
                with contextlib.suppress(OSError):
                    os.close(pipe)


class SerialTransport(Transport):
    """UART link. DM32: 115200 8N1 on the programming cable.

    Warning for the DM32: the cable's serial line doubles as the PTT line.
    The firmware gates this (RadioFoundry 'sharedptt'); the host must never
    rely on line states to key the radio.

    The port is locked before it is opened (contract C3, m17link.portlock): a port that another program holds is not
    opened. A process that already holds the lock (hold_port, a lease) opens as before.
    """

    def __init__(self, port: str, baudrate: int = 115200, write_timeout: float = 1.0):
        self.port, self.baudrate, self.write_timeout = port, baudrate, write_timeout
        self._s = None
        self._locked: list[str] = []

    def open(self) -> None:
        try:
            import serial  # pyserial, optional dependency
        except ImportError as e:  # pragma: no cover - depends on the environment
            raise TransportError("pyserial is not installed (pip install pyserial)") from e
        if self._s is not None:
            raise TransportError(f"{self.port} did not close before; it is not opened again")
        from .portlock import LockUnavailable, give_port, take_port
        try:
            taken = take_port(self.port)
        except LockUnavailable as e:
            raise TransportError(f"{self.port} was not opened: {e}") from None
        try:
            # the modem-control lines are inactive before the port opens, not a moment after: on the DM32's cable they are next to the PTT line.
            # (Linux itself may still raise them for an instant while it opens the port)
            # also exclusive at the device itself (POSIX; Windows always is): a lock file can be missed, where programs
            # use other folders, or it was deleted (S8-32)
            s = serial.Serial(None, self.baudrate, timeout=0, write_timeout=self.write_timeout, rtscts=False, dsrdtr=False,
                              **({"exclusive": True} if os.name == "posix" else {}))
            s.dtr = False
            s.rts = False
            s.port = self.port
            s.open()
            self._s = s
            self._locked += taken
        except Exception as e:
            give_port(taken)
            raise TransportError(f"cannot open {self.port}: {e}") from e
        self.is_open = True

    def close(self) -> None:
        self.is_open = False
        if self._s is not None:
            _close_port(self._s)         # an error leaves it: the next close tries again, and the lock is kept
            self._s = None
        if self._locked:                 # not reached when closing failed: a port that may be open stays locked
            from .portlock import give_port
            taken, self._locked = self._locked, []
            give_port(taken)

    def write(self, data: bytes) -> None:
        if self._s is None:
            raise TransportError("not open")
        try:
            self._s.write(data)
        except Exception as e:
            raise TransportError(str(e)) from e

    def read(self, timeout: float) -> bytes:
        if self._s is None:
            raise TransportError("not open")
        self._s.timeout = timeout
        try:
            first = self._s.read(1)
            if not first:
                return b""
            return first + self._s.read(self._s.in_waiting or 0)
        except Exception as e:
            raise TransportError(str(e)) from e

    def describe(self) -> str:
        return f"serial:{self.port}@{self.baudrate}"


class TcpTransport(Transport):
    """KISS over TCP (for example a TNC exposed by another program)."""

    def __init__(self, host: str, port: int, connect_timeout: float = 3.0):
        self.host, self.port, self.connect_timeout = host, port, connect_timeout
        self._s: socket.socket | None = None

    def open(self) -> None:
        try:
            self._s = socket.create_connection((self.host, self.port), timeout=self.connect_timeout)
        except OSError as e:
            raise TransportError(f"cannot connect to {self.host}:{self.port}: {e}") from e
        self.is_open = True

    def close(self) -> None:
        if self._s is not None:
            try:
                self._s.close()
            finally:
                self._s = None
        self.is_open = False

    def write(self, data: bytes) -> None:
        if self._s is None:
            raise TransportError("not open")
        try:
            self._s.sendall(data)
        except OSError as e:
            raise TransportError(str(e)) from e

    def read(self, timeout: float) -> bytes:
        if self._s is None:
            raise TransportError("not open")
        self._s.settimeout(timeout)
        try:
            b = self._s.recv(4096)
        except socket.timeout:
            return b""
        except OSError as e:
            raise TransportError(str(e)) from e
        if not b:
            raise TransportError("connection closed")
        return b

    def describe(self) -> str:
        return f"tcp:{self.host}:{self.port}"


class SimTransport(Transport):
    """In-process link to a SimulatedTNC (synthetic)."""

    def __init__(self, tnc=None, fail_after_writes: int | None = None):
        from .tnc_sim import SimulatedTNC
        self.tnc = tnc or SimulatedTNC()
        self.fail_after_writes = fail_after_writes  # fault injection for reconnect tests
        self.writes = 0
        import threading
        self._lock = threading.Lock()  # SimulatedTNC is not thread-safe

    def open(self) -> None:
        self.is_open = True

    def close(self) -> None:
        self.is_open = False

    def write(self, data: bytes) -> None:
        if not self.is_open:
            raise TransportError("not open")
        self.writes += 1
        if self.fail_after_writes is not None and self.writes > self.fail_after_writes:
            self.fail_after_writes = None
            self.is_open = False
            raise TransportError("simulated cable unplug")
        with self._lock:
            self.tnc.write(data)

    def read(self, timeout: float) -> bytes:
        if not self.is_open:
            raise TransportError("not open")
        with self._lock:
            b = self.tnc.read()
        if not b and timeout > 0:
            time.sleep(min(timeout, 0.005))
        return b

    def describe(self) -> str:
        return "sim:synthetic"
