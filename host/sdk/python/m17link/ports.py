# SPDX-License-Identifier: MIT
"""Exclusive ownership of a radio link within one process (Studio's tabs share one registry).

A serial port can be opened by one owner at a time; two tabs that each opened COM4 would split the radio's KISS
frames between them and confuse both. Every view claims its port before it opens it and releases it when it closes.
Simulation targets are per owner and need no claim.

    from m17link.ports import REGISTRY, PortBusy
    REGISTRY.claim("COM4", "DATA ONLY")      # raises PortBusy("COM4 is in use by Conversations")
    REGISTRY.release("COM4", "DATA ONLY")
"""
from __future__ import annotations

import sys
import threading


class PortBusy(RuntimeError):
    def __init__(self, port: str, owner: str):
        super().__init__(f"{port} is in use by {owner}. Disconnect it there first.")
        self.port, self.owner = port, owner


def normalize(port: str) -> str:
    p = port.strip()
    if p.lower().startswith("tcp:"):
        return p.lower()
    return p.upper() if sys.platform == "win32" or p.upper().startswith("COM") else p


def needs_claim(target: str) -> bool:
    return bool(target.strip()) and target.strip().lower() != "simulation"


class PortRegistry:
    def __init__(self):
        self._lock = threading.Lock()
        self._owners: dict[str, str] = {}

    def claim(self, port: str, owner: str) -> None:
        if not needs_claim(port):
            return
        key = normalize(port)
        with self._lock:
            cur = self._owners.get(key)
            if cur is not None and cur != owner:
                raise PortBusy(port, cur)
            self._owners[key] = owner

    def release(self, port: str, owner: str) -> None:
        key = normalize(port)
        with self._lock:
            if self._owners.get(key) == owner:
                del self._owners[key]

    def release_all(self, owner: str) -> None:
        with self._lock:
            for k in [k for k, v in self._owners.items() if v == owner]:
                del self._owners[k]

    def owner(self, port: str) -> str | None:
        with self._lock:
            return self._owners.get(normalize(port))

    def snapshot(self) -> dict[str, str]:
        with self._lock:
            return dict(self._owners)


REGISTRY = PortRegistry()
