# SPDX-License-Identifier: MIT
"""Studio Files tab (APL file transfer), headless (offscreen Qt), against the two-radio SIMULATION. No RF."""
import os
import pathlib
import sys
import time

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "host/sdk/python"), str(ROOT / "studio")]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

QtWidgets = pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def pump(app, cond, timeout=15.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return False


def cell(v, row, col):
    it = v.table.item(row, col)
    return it.text() if it else ""


def test_files_tab_sends_receives_and_shows_progress(app, tmp_path):
    from m17link_studio.file_view import FileTransferView
    v = FileTransferView(output_dir=str(tmp_path / "rx"), timer_ms=50)
    v.resize(1250, 900)
    v.show()
    try:
        assert v.port.currentText() == "simulation" and not v.send_btn.isEnabled()
        src = tmp_path / "photo.jpg"
        src.write_bytes(bytes(range(256)) * 12)                       # 3 KB
        v.set_file(str(src))
        assert "3072 B, 1 fragment(s)" in v.estimate.text() and "estimated" in v.estimate.text()
        assert v.preview.toPlainText()
        v.toggle_connection()
        assert pump(app, lambda: v.session.snapshot()["connection"] == "connected")
        assert pump(app, lambda: v.simbox.isVisible() and "SIMULATION" in v.banner.text())
        v.arm_btn.click()
        pump(app, lambda: False, 0.3)
        v.simbox.findChildren(QtWidgets.QPushButton)[0].click()        # the simulated operator confirms
        assert pump(app, lambda: v.session.sim["ra"].armed, 3)
        assert pump(app, lambda: v.send_btn.isEnabled())
        v.send_btn.click()
        assert pump(app, lambda: cell(v, 0, 5) == "DELIVERED", 30), cell(v, 0, 5)
        assert cell(v, 0, 6) == "100%" and cell(v, 0, 2) == "photo.jpg" and cell(v, 0, 13) != "-"
        v.simbox.findChildren(QtWidgets.QPushButton)[1].click()        # the peer sends us a file
        assert pump(app, lambda: cell(v, 0, 1) == "in", 30)
        assert (tmp_path / "rx" / "peer-notes.txt").exists() and "CRC-32 good" in v.info.text()
        assert "fragments sent" in v.totals.text()
        if os.environ.get("M17LINK_SCREENSHOTS"):
            v.grab().save(str(ROOT / "docs/ui-ux/studio/files_tab.png"))
    finally:
        t0 = time.monotonic()
        assert v.shutdown()
        assert time.monotonic() - t0 < 3
        v.close()


def test_main_window_has_the_files_tab(app):
    from m17link_studio.app import MainWindow
    w = MainWindow("dark")
    try:
        tabs = [w.tabs.tabText(i) for i in range(w.tabs.count())]
        msg = w.tabs.widget(tabs.index("Messenger"))
        assert "Files" in [msg.tabText(i) for i in range(msg.count())]
        assert w.files.port.currentText() == "simulation"
    finally:
        w.close()
        app.processEvents()
        assert not w.files.session._worker.is_alive()
