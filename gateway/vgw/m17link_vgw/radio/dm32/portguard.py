# SPDX-License-Identifier: MIT
"""Is the serial port really closed? (FP3.1 S4-3)

The layers above swallow a failed close, so the cable could be handed to another program while this process still has
the port open. Every transport the backend makes is wrapped here, and the lease asks before it says ``released``."""
from __future__ import annotations

import os


class PortGuard:
    """A transport proxy that remembers whether its port was closed without an error."""

    def __init__(self, inner, registry: set):
        self.inner, self._registry = inner, registry

    def open(self) -> None:
        self.inner.open()
        self._registry.add(self)

    def close(self) -> None:
        self.inner.close()                 # an error leaves the guard registered: closed is then not proven
        self._registry.discard(self)

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def __setattr__(self, name, value):
        if name in ("inner", "_registry"):
            object.__setattr__(self, name, value)
        else:
            setattr(self.inner, name, value)


def open_in_this_process(port: str) -> bool | None:
    """The operating system's answer, where there is one (Linux, a port that exists); else None."""
    real = os.path.realpath(port)
    if not port or not os.path.exists(real) or not os.path.isdir("/proc/self/fd"):
        return None
    for fd in os.listdir("/proc/self/fd"):
        try:
            if os.readlink(f"/proc/self/fd/{fd}") == real:
                return True
        except OSError:
            continue
    return False
