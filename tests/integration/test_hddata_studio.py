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


def test_hebrew(app, view):
    v = view
    v.set_language("he")
    v.toggle()
    v.link.setCurrentIndex(v.link.findData(None))
    v.text.setText("Hello מהשטח")
    v.send_text()
    assert pump(app, lambda: cell(v.table, 0, 3) == "לא ידוע"), [cell(v.table, 0, i) for i in range(8)]
    assert "ייתכן שהגיע" in cell(v.table, 0, 7) and "Hello מהשטח" in cell(v.table, 0, 1)
    v.link.setCurrentIndex(v.link.findData("strong"))
    v.table.selectRow(0)
    v.actions["send_again"].click()
    assert pump(app, lambda: cell(v.table, 1, 3) == "נמסר")
    assert "סימולציה" in v.banner.text() and v.start_btn.text() == "עצירת סימולציה" and v.sendbox.title() == "שליחה"
    shown = [w.text() for w in v.findChildren(QtWidgets.QLabel) + v.findChildren(QtWidgets.QPushButton)] + [v.table.horizontalHeaderItem(i).text() for i in range(1, 8)]
    assert not [x for x in shown if x.strip() and not any("\u05d0" <= c <= "\u05ea" for c in x)], shown      # nothing was left in English
    v.set_language("en")
    assert cell(v.table, 1, 3) == "DELIVERED" and v.start_btn.text() == "Stop simulation"


def test_the_ends_of_a_transfer_differ(app, view):
    v = view
    v.toggle()
    v.session.set_link("refusing")
    v.text.setText("no")
    v.send_text()
    assert pump(app, lambda: cell(v.table, 0, 3) == "FAILED") and "Solve the reason" in cell(v.table, 0, 7) and "not_accepted" in cell(v.table, 0, 7)
    assert len({HV.COLOUR[s] for s in ("DELIVERED", "INTERRUPTED", "REJECTED", "UNKNOWN")}) == 4


def test_receive_only(app, view, tmp_path):
    """The Gateway's receive class over a simulated radio that has no transmitter."""
    from m17link_hd import voice
    v = view
    v.mode.setCurrentIndex(v.mode.findData("rx"))
    v.toggle()
    assert v.session.receive_only and not v.sendbox.isEnabled() and "RECEIVE ONLY" in v.banner.text()
    assert pump(app, lambda: v.state.text() == "Listening")
    for i, (kind, want) in enumerate((("text", "שלום"), ("position", "32.08530, 34.78180"), ("telemetry", "76 %"), ("file", "example-simulation.txt"))):
        v.partner_sends(kind)
        assert pump(app, lambda: want in cell(v.inbox, i, 3)), (kind, v.info.text(), cell(v.inbox, i, 3))
        assert cell(v.inbox, i, 4) == "not sent"
    v.text.setText("x")
    v.send_text()
    assert v.info.text() and v.table.rowCount() == 0                       # there is no way to send
    if voice.available("imbe_4400"):
        v.partner_sends("voice_imbe")
        assert pump(app, lambda: v.inbox.rowCount() == 5)
        v.inbox.selectRow(4)
        v.play_received()
        assert v._player is not None or "WAV" in v.info.text()
        v.save_received(path=str(tmp_path / "v.wav"))
        with wave.open(str(tmp_path / "v.wav")) as w:
            assert w.getframerate() == 8000 and w.getnframes() == 19200
    d = os.environ.get("M17LINK_SHOT_DIR")
    if d:
        v.grab().save(os.path.join(d, "studio_hddata_rx.png"))
