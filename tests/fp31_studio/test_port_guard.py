# SPDX-License-Identifier: MIT
"""Every Studio view that opens a serial port takes the machine-wide device lock first; startup opens nothing.
SIMULATION: `serial.Serial` is replaced, so no port of the machine is ever touched."""
import os
import re
from pathlib import Path

import pytest

from m17link.devlock import DeviceBusy, DeviceLock
from m17link.ports import PortBusy, PortRegistry
from m17link_studio.port_guard import GuardedRegistry

STUDIO = Path(__file__).resolve().parents[2] / "studio" / "m17link_studio"


def taken(d, key="COM99"):
    try:
        DeviceLock(str(d), key, "other").acquire().release()
        return False
    except DeviceBusy:
        return True


def test_a_claim_locks_the_port_for_the_whole_machine_until_the_last_tab_lets_go(tmp_path):
    reg = GuardedRegistry(PortRegistry(), run_dir=str(tmp_path))
    reg.claim("COM99", "Conversations", shared=True)
    reg.claim("COM99", "DATA ONLY", shared=True)
    assert taken(tmp_path)
    reg.release("COM99", "Conversations")
    assert taken(tmp_path)
    reg.release_all("DATA ONLY")
    assert not taken(tmp_path)


def test_a_port_held_by_another_program_is_refused(tmp_path):
    other = DeviceLock(str(tmp_path), "COM99", "m17link-vgw").acquire()
    reg = GuardedRegistry(PortRegistry(), run_dir=str(tmp_path))
    with pytest.raises(PortBusy) as e:
        reg.claim("COM99", "Quick replies")
    assert "m17link-vgw" in str(e.value) and reg.owner("COM99") is None
    other.release()


def test_simulation_and_tcp_need_no_lock(tmp_path):
    reg = GuardedRegistry(PortRegistry(), run_dir=str(tmp_path))
    for target in ("simulation", "tcp:127.0.0.1:8001", ""):
        reg.claim(target, "Conversations")
    assert not list(tmp_path.iterdir())


def test_no_studio_view_uses_the_unguarded_registry():
    opens = [p for p in STUDIO.rglob("*.py") if re.search(r"SerialTransport|DataOnlySession\(|FileTransferSession\(",
                                                          p.read_text(encoding="utf-8"))]
    assert {p.name for p in opens} >= {"messenger_view.py", "quick_replies_view.py", "data_only_view.py",
                                       "file_view.py"}
    for p in opens:
        src = p.read_text(encoding="utf-8")
        assert "from .port_guard import REGISTRY" in src, p.name
        assert not re.search(r"from m17link\.ports import[^\n]*REGISTRY", src), p.name


def test_studio_startup_and_port_listing_open_nothing(monkeypatch, tmp_path):
    serial = pytest.importorskip("serial")
    pytest.importorskip("PySide6.QtWidgets")

    def refuse(*a, **kw):
        raise AssertionError("a serial port was opened")
    monkeypatch.setattr(serial, "Serial", refuse)
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("M17LINK_RUN_DIR", str(tmp_path))
    from PySide6 import QtWidgets
    from m17link_studio.data_only_view import DataOnlyView
    from m17link_studio.file_view import FileTransferView
    from m17link_studio.messenger_view import MessengerClientView, serial_ports
    from m17link_studio.quick_replies_view import QuickRepliesView
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    serial_ports()
    views = [MessengerClientView(timer_ms=0), QuickRepliesView(), DataOnlyView(), FileTransferView()]
    app.processEvents()
    for v in views:
        v.close()
    assert not [n for n in os.listdir(tmp_path) if n.endswith(".lock")]
