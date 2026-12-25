# SPDX-License-Identifier: MIT
"""The serial port of a diagnostic tool: locked first, opened afterwards (contract C3, fp31.lease).

The two gateways, Studio, the CPS and the updater take the same lock file, so a diagnostic never writes between their
bytes. A port that another program holds is not opened, and nothing here asks for it: stop that program first.
The lock is taken in this user's default folder and in every folder that a gateway on this computer uses. A folder in
which we may not lock counts as held: we could not tell whether the gateway has the port."""
from __future__ import annotations

import os

from m17link.devlock import DeviceBusy, DeviceLock, default_run_dir, key_for
from m17link.transport import SerialTransport, TransportError

GATEWAY_LOCK_DIRS = ("/run/m17link", "/var/lib/m17link-gateway/run")


def lock_dirs() -> list[str]:
    found = {os.path.realpath(d): d for d in (default_run_dir(), *(d for d in GATEWAY_LOCK_DIRS if os.path.isdir(d)))}
    return list(found.values())            # one folder once: two locks on one file would block ourselves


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
