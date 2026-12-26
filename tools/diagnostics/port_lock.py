# SPDX-License-Identifier: MIT
"""The serial port of a diagnostic tool: locked first, opened afterwards (contract C3, fp31.lease).

The two gateways, Studio, the CPS and the updater take the same lock file, so a diagnostic never writes between their
bytes. A port that another program holds is not opened, and nothing here asks for it: stop that program first.
The lock is taken in this user's default folder and in every folder that a gateway on this computer uses. A folder in
which we may not lock counts as held: we could not tell whether the gateway has the port."""
from __future__ import annotations

import contextlib
import os
import sys
from pathlib import Path

for _SDK in (Path(__file__).resolve().parents[2] / d for d in ("host/sdk/python", "sdk/python")):     # the repository; the Phase 9 kit
    if _SDK.is_dir():
        if str(_SDK) not in sys.path:
            sys.path.insert(0, str(_SDK))
        break

try:
    from m17link.devlock import DeviceBusy, DeviceLock, default_run_dir, key_for
    from m17link.lease import hold_port
    from m17link.transport import SerialTransport, TransportError
except ImportError:                 # a copy of the tools alone: what works offline still works, and no port is opened (hold, below)
    hold_port = None

GATEWAY_LOCK_DIRS = ("/run/m17link", "/var/lib/m17link-gateway/run")


def lock_dirs() -> list[str]:
    found = {os.path.realpath(d): d for d in (default_run_dir(), *(d for d in GATEWAY_LOCK_DIRS if os.path.isdir(d)))}
    return list(found.values())            # one folder once: two locks on one file would block ourselves


@contextlib.contextmanager
def hold(port: str, purpose: str):
    """For a tool that lets RadioFoundry's client open the port: that client knows no lock, so the tool holds it around the client.
    Raises PortHeld, before anything is opened. Do not start a tool that locks by itself (tnc_status.py) inside the block."""
    if hold_port is None:
        raise PortHeld(f"{port} was not opened: without the M17Link SDK beside this tool nobody can tell whether another program has it")
    global _fds
    lock = hold_port(port, "diagnostics", purpose)
    try:
        fds = lock.__enter__().fds
    except (DeviceBusy, OSError) as e:
        raise PortHeld(f"{port} was not opened: {e}") from None
    _fds = fds
    try:
        yield
    finally:
        _fds = ()
        lock.__exit__(None, None, None)


_fds: tuple = ()


def client_keeps_the_lock() -> dict:
    """For subprocess, for a client started inside ``hold``: it inherits the locks. If this tool is killed, the client goes on writing; the port
    then stays locked until the client ends as well (S8-55). Windows opens a COM port for one program only and needs nothing."""
    return {"pass_fds": _fds} if _fds and os.name == "posix" else {}


class PortHeld(RuntimeError):
    """Another program has the port, or we cannot tell. Nothing was sent."""


if hold_port is not None:
    class LockedSerial(SerialTransport):
        def __init__(self, port: str, baudrate: int = 115200):
            super().__init__(port, baudrate)
            self._locks: list[DeviceLock] = []

        def open(self) -> None:
            try:
                for d in lock_dirs() if not self._locks else ():
                    self._locks.append(DeviceLock(d, key_for(self.port), "m17link-diagnostics").acquire())
                super().open()
            except (DeviceBusy, OSError) as e:
                self.close()
                raise e if isinstance(e, TransportError) else TransportError(f"{self.port} was not opened: {e}") from None

        def close(self) -> None:
            try:
                super().close()
            finally:
                while self._locks:
                    self._locks.pop().release()
