# SPDX-License-Identifier: MIT
"""SIMULATION (a pty, never a radio). The vehicle gateway opens the port with DTR and RTS inactive, as the SDK does (S8-33)."""
from __future__ import annotations

import os

import pytest

serial = pytest.importorskip("serial")
pytestmark = pytest.mark.skipif(os.name != "posix", reason="a pty")


@pytest.fixture
def cable():
    import pty
    import tty
    m, s = pty.openpty()
    tty.setraw(s)
    yield os.ttyname(s)
    os.close(m)
    os.close(s)


@pytest.fixture
def lines(monkeypatch):
    """Every level written to DTR or RTS, in order (a pty has no lines; what pyserial asks for is what counts)."""
    seen: list = []
    monkeypatch.setattr(serial.Serial, "_update_dtr_state", lambda s: seen.append(("DTR", s._dtr_state)))
    monkeypatch.setattr(serial.Serial, "_update_rts_state", lambda s: seen.append(("RTS", s._rts_state)))
    return seen


def test_neither_line_is_ever_raised(cable, lines, tmp_path):
    from m17link_gateway.radio import ExclusiveSerialTransport
    t = ExclusiveSerialTransport(cable, lock_dir=str(tmp_path))
    t.open()
    t.close()
    assert lines and not any(level for _, level in lines), lines


def test_the_open_is_still_exclusive(cable, tmp_path):
    from m17link_gateway.radio import ExclusiveSerialTransport
    from m17link.transport import TransportError
    t = ExclusiveSerialTransport(cable)          # no lock folder: the device's own exclusive open alone
    t.open()
    try:
        with pytest.raises((TransportError, OSError)):
            serial.Serial(cable, exclusive=True)
    finally:
        t.close()
