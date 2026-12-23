# SPDX-License-Identifier: MIT
"""Studio's HD DATA tab, headless (offscreen Qt), over the prototype's SIMULATION. No RF, no port."""
import os
import pathlib
import sys
import time
import wave

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "host/sdk/python"), str(ROOT / "studio")]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from m17link_studio import hddata_view as HV  # noqa: E402

if not HV.available():
    pytest.skip("hddata/ is not in this checkout", allow_module_level=True)


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def pump(app, cond, timeout=15.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(.01)
    return False


def cell(table, r, c):
    it = table.item(r, c)
    return it.text() if it else ""


@pytest.fixture
def view(app):
    v = HV.HdDataView(timer_ms=30, speed=None)
    v.resize(1200, 900)
    v.show()
    yield v
    v.timer.stop()
    v.shutdown()


def test_send_receive_interrupt_resume(app, view, tmp_path):
    v = view
    assert not v.sendbox.isEnabled() and not v.actions["resume"].isEnabled()
    v.start_btn.click()
    assert v.session and v.sendbox.isEnabled() and not v.own.isEnabled(), v.info.text()
    v.text.setText("שלום מהאולפן")
    v.send_text()
    assert v.text.text() == "" and pump(app, lambda: cell(v.table, 0, 3) == "DELIVERED")
    assert "checked and stored" in cell(v.table, 0, 7)
    assert pump(app, lambda: "שלום מהאולפן" in cell(v.inbox, 0, 3))                     # the simulated partner answers
    v.lat.setValue(32.1)
    v.lon.setValue(34.8)
    v.send_position()
    f = tmp_path / "data.bin"
    f.write_bytes(bytes(range(256)) * 20)
    v.link.setCurrentIndex(v.link.findData(None))                                          # interrupted
    v.send_file(str(f))
    assert pump(app, lambda: cell(v.table, 2, 3) in ("INTERRUPTED", "UNKNOWN"))
    v.table.selectRow(2)
    assert v.actions["resume"].isEnabled() and not v.actions["cancel"].isEnabled()
    v.link.setCurrentIndex(v.link.findData("strong"))
    v.actions["resume"].click()
    assert pump(app, lambda: cell(v.table, 2, 3) == "DELIVERED")
    d = os.environ.get("M17LINK_SHOT_DIR")
    if d:
        v.grab().save(os.path.join(d, "studio_hddata.png"))


def test_received_file_and_voice_are_saved(app, view, tmp_path):
    from m17link_hd import objects, voice
    v = view
    v.toggle()
    v.session._do(lambda: v.session.remote.send(v.session.station.me, objects.file("note.txt", b"hello")))
    assert pump(app, lambda: cell(v.inbox, 0, 3) == "note.txt, 5 B")
    v.inbox.selectRow(0)
    v.save_received(path=str(tmp_path / "x"))
    assert (tmp_path / "x").read_bytes() == b"hello"
    if voice.available("imbe_4400"):
        w = tmp_path / "in.wav"
        with wave.open(str(w), "wb") as o:
            o.setparams((1, 2, 8000, 0, "NONE", ""))
            o.writeframes(bytes(16000))
        assert v.send_voice(str(w)), v.info.text()
        assert pump(app, lambda: cell(v.table, 0, 3) == "DELIVERED")


def test_errors_are_shown(app, view, tmp_path):
    v = view
    v.own.setText("A#B")
    v.toggle()
    assert v.session is None and v.info.text()
    v.own.setText("N0CALL")
    v.toggle()
    v.send_text()
    assert "text of 0 bytes" in v.info.text()
    big = tmp_path / "big"
    big.write_bytes(bytes(40000))
    v.send_file(str(big))
    assert "32 KB" in v.info.text() and v.table.rowCount() == 0


def test_the_tab_is_in_the_main_window(app):
    from m17link_studio.app import MainWindow
    w = MainWindow("dark", hub=False)
    try:
        assert w.hddata is not None
        i = next(i for i in range(w.tabs.count()) if w.tabs.tabText(i) == "Messenger")
        t = w.tabs.widget(i)
        assert "HD DATA (simulation)" in [t.tabText(k) for k in range(t.count())]
    finally:
        w.close()
