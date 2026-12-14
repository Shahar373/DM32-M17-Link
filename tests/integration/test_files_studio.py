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
        # the session lists the file before it emits "received", which reaches the label through a queued signal:
        # the row can show one event earlier than the label (CI run 49302148605)
        assert (tmp_path / "rx" / "peer-notes.txt").exists()
        assert pump(app, lambda: "CRC-32 good" in v.info.text(), 30), v.info.text()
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


def test_quick_replies_tab_counts_bytes_and_saves_only_what_fits(app, tmp_path):
    from m17link import quick_replies as Q
    from m17link_studio.quick_replies_view import QuickRepliesView
    v = QuickRepliesView()
    try:
        assert v.table.rowCount() == 6 and v.table.item(0, 2).text() == "10/24"
        assert "fits" in v.status.text()
        v.table.item(1, 1).setText("אצור קשר בהמשך")                      # 26 bytes (Session 3 doc says 28)
        assert v.table.item(1, 2).text() == "26/24" and "26 bytes" in v.status.text()
        if os.environ.get("M17LINK_SCREENSHOTS"):
            v.resize(860, 460)
            v.grab().save(str(ROOT / "docs/ui-ux/studio/quick_replies_tab.png"))
        assert not v.save(str(tmp_path / "q.json")) and not (tmp_path / "q.json").exists()
        v.limits.setCurrentIndex(1)                                        # proposed 48 B: fits
        assert v.save(str(tmp_path / "q.json"))
        doc = Q.loads((tmp_path / "q.json").read_bytes())
        assert doc["replies"][1]["text"] == "אצור קשר בהמשך" and doc["max_bytes"] == 48
        v.limits.setCurrentIndex(0)
        v.load(str(tmp_path / "q.json"))
        assert "Loaded with problems" in v.status.text()
    finally:
        v.close()


def test_quick_replies_tab_reads_and_writes_the_simulated_radio(app):
    """Phase 9.5: Write sends QR_SET to the radio (the simulated one here), waits until it is applied and compares
    the readback; Read takes the list and the limits the radio reports. Firmware without the capability is named."""
    from m17link import peer_sim as S
    from m17link_studio.quick_replies_view import QuickRepliesView
    v = QuickRepliesView()
    try:
        assert v.target.currentText() == "simulation"
        assert v.read_radio() and v.table.rowCount() == 8 and v.texts()[0] == "QSL"
        assert v.status.text().startswith("SIMULATION:") and "24 bytes, 8 replies" in v.limits.currentText()
        v.set_texts(["התקבל", "בדרך"], [4, 9])
        assert v.write_radio(), v.status.text()
        assert "read them back unchanged" in v.status.text() and "until it is turned off" in v.status.text()
        assert v._sim.quick == [(4, "התקבל".encode()), (9, "בדרך".encode())]
        if os.environ.get("M17LINK_SCREENSHOTS"):
            v.resize(860, 460)
            v.grab().save(str(ROOT / "docs/ui-ux/studio/quick_replies_radio_sync.png"))
        v.set_texts(["x"])
        assert v.read_radio() and v.texts() == ["התקבל", "בדרך"] and v.ids() == [4, 9]
        v.set_texts(["אצור קשר בהמשך"])                                    # 26 bytes: refused before sending
        seq = v._sim.qr_seq
        assert not v.write_radio() and v._sim.qr_seq == seq and "Write failed" in v.status.text()
        _, v._sim, _ = S.pair("N0SIM", "N0PEER")                           # firmware without QR_GET / QR_SET
        assert not v.read_radio() and "cannot exchange quick replies" in v.status.text()
    finally:
        v.close()
