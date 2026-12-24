# SPDX-License-Identifier: MIT
"""Exclusive ownership of a serial port for every Studio view that opens one (FP3.1 contract C3).

`m17link.ports.REGISTRY` keeps the tabs of one Studio apart. This adds the machine-wide `devlock` that the gateways,
the SDR receiver, the CPS and an updater take, so Studio never opens a port that another program holds, and they see
that Studio holds it. The lock is taken at claim time, before the port is opened, and dropped when the last tab
releases the port. Nothing here opens a port. TCP targets and simulations need no lock."""
from __future__ import annotations

import os
import threading

from m17link.domain.lease import LeaseError, SerialLease
from m17link.ports import REGISTRY as _TABS
from m17link.ports import PortBusy, needs_claim, normalize

PHASE10_LOCK_DIR = "/var/lib/m17link-gateway/run"      # the old gateway locks its port there, not in the shared one


def _extra_dirs() -> tuple:
    return (PHASE10_LOCK_DIR,) if os.path.isdir(PHASE10_LOCK_DIR) and os.access(PHASE10_LOCK_DIR, os.W_OK) else ()


class GuardedRegistry:
    """The interface of `PortRegistry` (claim, release, release_all, owner, owners, snapshot)."""

    def __init__(self, tabs=_TABS, run_dir: str | None = None):
        self.tabs, self.run_dir = tabs, run_dir
        self._held: dict[str, SerialLease] = {}
        self._mutex = threading.RLock()

    def claim(self, port: str, owner: str, shared: bool = False) -> None:
        with self._mutex:
            self.tabs.claim(port, owner, shared=shared)
            key = normalize(port)
            if not needs_claim(port) or key.startswith("tcp:") or key in self._held:
                return
            try:
                self._held[key] = SerialLease(key, f"Studio: {owner}", run_dir=self.run_dir, extra_dirs=_extra_dirs(),
                                              owner="studio").acquire()
            except LeaseError as e:
                self.tabs.release(port, owner)
                raise PortBusy(port, f"another program ({e.detail})") from e

    def _drop_unused(self) -> None:
        for key in [k for k in self._held if self.tabs.owner(k) is None]:
            self._held.pop(key).release()

    def release(self, port: str, owner: str) -> None:
        with self._mutex:
            self.tabs.release(port, owner)
            self._drop_unused()

    def release_all(self, owner: str) -> None:
        with self._mutex:
            self.tabs.release_all(owner)
            self._drop_unused()

    def owner(self, port: str) -> str | None:
        return self.tabs.owner(port)

    def owners(self, port: str) -> dict:
        return self.tabs.owners(port)

    def snapshot(self) -> dict:
        return self.tabs.snapshot()


REGISTRY = GuardedRegistry()
