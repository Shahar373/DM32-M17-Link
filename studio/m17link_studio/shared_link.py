# SPDX-License-Identifier: MIT
"""Studio-wide switch for CR-007: Conversations and DATA ONLY on one shared radio connection.

Off by default: each tab then opens the port exclusively (m17link.ports.REGISTRY), as before. On: both tabs use
m17link.connection.HUB (one serial connection, one reader, per-tab event queues, one transmitter at a time). The
choice applies at the next Connect. Experimental until verified on hardware (docs/coordination/SESSION1_STATUS.md).
"""
from __future__ import annotations

from PySide6 import QtCore, QtWidgets

from m17link.connection import HUB

LABEL = "Share the radio between Conversations and DATA ONLY (experimental)"
TIP = ("One connection, one reader, one transmitter at a time. Applies at the next Connect. Off: each tab opens the "
       "port on its own and the other tab cannot use it.")


class _Mode(QtCore.QObject):
    changed = QtCore.Signal(bool)

    def __init__(self):
        super().__init__()
        self.enabled = False

    def set(self, on: bool) -> None:
        on = bool(on)
        if on != self.enabled:
            self.enabled = on
            self.changed.emit(on)


_MODE: _Mode | None = None


def mode() -> _Mode:
    global _MODE
    if _MODE is None:
        _MODE = _Mode()
    return _MODE


def hub_for(target: str):
    """The hub when sharing applies to this target (never to the per-tab simulations)."""
    return HUB if mode().enabled and target.strip().lower() != "simulation" else None


def checkbox(parent=None) -> QtWidgets.QCheckBox:
    cb = QtWidgets.QCheckBox(LABEL, parent)
    cb.setToolTip(TIP)
    m = mode()
    cb.setChecked(m.enabled)
    cb.toggled.connect(m.set)
    m.changed.connect(cb.setChecked)      # a bound slot: Qt drops it when the checkbox is deleted
    return cb
