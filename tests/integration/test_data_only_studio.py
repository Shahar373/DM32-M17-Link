# SPDX-License-Identifier: MIT
"""Studio DATA ONLY tab, headless (offscreen Qt), against the two-peer SIMULATION. No radio, no RF."""
import os
import pathlib
import sys
import time

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "host/sdk/python"), str(ROOT / "studio")]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from m17link.ports import REGISTRY  # noqa: E402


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


@pytest.fixture
def view(app, tmp_path):
    from m17link_studio.data_only_view import DataOnlyView
    answers = []
    v = DataOnlyView(settings_path=str(tmp_path / "s.json"), output_dir=str(tmp_path / "out"), timer_ms=50,
                     confirm=lambda title, text: answers.pop(0) if answers else False)
    v.answers = answers
    v.resize(1200, 900)
    v.show()
    yield v
    t0 = time.monotonic()
    assert v.shutdown()
    assert time.monotonic() - t0 < 3
    v.close()
    REGISTRY.release_all("DATA ONLY")
    REGISTRY.release_all("Conversations")


def connect(app, v):
    v.port.setCurrentText("simulation")
    v.own.setText("N0AAA")
    v.toggle_connection()
    assert pump(app, lambda: v.session.snapshot()["connection"] == "connected" and v.simbox.isVisible(), 5)
    assert "SIMULATION" in v.banner.text() and v.send_btn.isEnabled()


def arm(app, v):
    v.arm_btn.click()
    assert pump(app, lambda: v.session.snapshot()["arm_pending"], 3)
    v.session.sim_confirm()
    assert pump(app, lambda: v.session.snapshot()["armed"], 3)


def test_send_hebrew_text_to_submitted(app, view):
    v = view
    connect(app, v)
    arm(app, v)
    v.dest.setCurrentText("N0PEER")
    v.kind.setCurrentIndex(v.kind.findData("hebrew"))
    v.text.setPlainText("שלום עולם")
    app.processEvents()
    assert "Payload 17 B of 3836 B" in v.capacity.text() and "2 frames" in v.capacity.text()
    assert v.text.document().defaultTextOption().textDirection() == v.text.document().defaultTextOption(
        ).textDirection().RightToLeft
    v.send_btn.click()
    v.send_btn.click()                                   # a second click must not create a second transfer
    assert pump(app, lambda: v.state.text() == "SUBMITTED", 10), v.state.text()
    assert len(v.session.transfers) == 1
    assert v.history.rowCount() == 1 and v.history.item(0, 6).text() == "SUBMITTED"
    assert "(measured)" in v.xlab["Measured elapsed"].text()
    assert "radio_completed" in v.xlab["Milestones"].text()
    assert "DELIVERED" not in v.state.text()
    assert pump(app, lambda: "1 datagram" in v.peer_label.text(), 3)


def test_broadcast_needs_confirmation(app, view):
    v = view
    connect(app, v)
    v.dest.setCurrentText("@ALL")
    v.text.setPlainText("to all")
    v.answers.append(False)
    v.send_btn.click()
    assert "not confirmed" in v.info.text() and not v.session.transfers
    v.answers.append(True)
    v.send_btn.click()
    assert pump(app, lambda: len(v.session.transfers) == 1, 2)
    assert v.session.transfers[0].dst == "@ALL"
    v.cancel_btn.click()
    assert pump(app, lambda: v.state.text() == "CANCELLED", 5)


def test_validation_messages(app, view):
    v = view
    connect(app, v)
    v.dest.setCurrentText("bad call!")
    app.processEvents()
    assert "not a valid" in v.dest_hint.text()
    v.dest.setCurrentText("N0PEER")
    v.kind.setCurrentIndex(v.kind.findData("hex"))
    v.text.setPlainText("zz")
    v.send_btn.click()
    assert "HEX" in v.info.text() and not v.session.transfers
    v.kind.setCurrentIndex(v.kind.findData("json"))
    v.text.setPlainText("{oops")
    v.send_btn.click()
    assert "JSON" in v.info.text()


def test_binary_file_too_large_and_ok(app, view, tmp_path):
    v = view
    connect(app, v)
    big = tmp_path / "big.bin"
    big.write_bytes(bytes(3837))
    v.kind.setCurrentIndex(v.kind.findData("binary-file"))
    v.set_file(str(big))
    assert "3836" in v.capacity.text()
    v.send_btn.click()
    assert not v.session.transfers
    ok = tmp_path / "ok.bin"
    ok.write_bytes(bytes(range(256)))
    v.set_file(str(ok))
    assert "Payload 256 B" in v.capacity.text()


def test_receive_save_without_overwrite_and_export(app, view, tmp_path):
    v = view
    connect(app, v)
    v.session.sim_control("peer_send", "בדיקה ABC 123 שלום".encode())
    assert pump(app, lambda: v.rx_table.rowCount() == 1, 5)
    assert v.rx_table.item(0, 2).text() == "N0PEER"
    v.rx_table.selectRow(0)
    app.processEvents()
    assert v.rx_view.toPlainText() == "בדיקה ABC 123 שלום"
    p1 = v.save_received()
    p2 = v.save_received()
    assert p1 != p2 and p1.read_bytes() == p2.read_bytes() == "בדיקה ABC 123 שלום".encode()
    log = v.export_log(str(tmp_path / "log.json"))
    assert log and (tmp_path / "log.json").read_text(encoding="utf-8").startswith("{")
    v.answers.append(False)
    assert v.export_log(str(tmp_path / "log.json")) is None   # existing file kept unless confirmed


def test_serial_port_is_exclusive_with_conversations(app, view):
    from m17link_studio.messenger_view import MessengerClientView
    v = view
    REGISTRY.claim("COM42", "Conversations")
    v.port.setCurrentText("COM42")
    v.toggle_connection()
    assert "in use by Conversations" in v.info.text()
    assert v.session.snapshot()["connection"] == "disconnected"
    REGISTRY.release("COM42", "Conversations")
    m = MessengerClientView(history=None, timer_ms=0)
    REGISTRY.claim("COM43", "DATA ONLY")
    m.port.setCurrentText("COM43")
    m.toggle_connection()
    assert "in use by DATA ONLY" in m.info.text()
    REGISTRY.release("COM43", "DATA ONLY")
    m.close()


def test_main_window_has_the_data_only_tab(app):
    from m17link_studio.app import MainWindow
    w = MainWindow("dark")
    try:
        tabs = [w.tabs.tabText(i) for i in range(w.tabs.count())]
        msg = w.tabs.widget(tabs.index("Messenger"))
        assert "DATA ONLY" in [msg.tabText(i) for i in range(msg.count())]
    finally:
        w.close()
        app.processEvents()
        assert not w.data_only.session._worker.is_alive()


def test_shared_mode_conversations_and_data_only_on_one_radio(app, view, monkeypatch):
    """CR-007 in Studio: with the switch on, both tabs connect to the same (simulated) serial port through one
    connection and both can transmit; the radio never sees a packet inside a stream."""
    from m17link import peer_sim as S, transport as T
    from m17link.connection import HUB
    from m17link.messenger import State
    from m17link_studio import messenger_view as MV, shared_link
    medium, ra, rb = S.pair("N0AAA", "N0BBB")
    ra.armed = True
    ra.cfg.ext_status = True        # as the firmware: its status numbers each packet; without a number "sent" is never said (S8-80)
    opened = []

    def fake_serial(port, *a, **k):
        opened.append(port)
        return S.PeerTransport(ra)
    monkeypatch.setattr(T, "SerialTransport", fake_serial)
    monkeypatch.setattr(MV, "SerialTransport", fake_serial)
    v = view
    m = MV.MessengerClientView(history=None, timer_ms=0)
    try:
        v.share_cb.setChecked(True)
        assert shared_link.mode().enabled and m.share_cb.isChecked()       # one Studio-wide switch
        v.port.setCurrentText("COM77")
        v.own.setText("N0AAA")
        v.toggle_connection()
        assert pump(app, lambda: v.session.snapshot()["connection"] == "connected", 5)
        m.own.setText("N0AAA")
        m.port.setCurrentText("COM77")
        m.toggle_connection()
        assert "cannot connect" not in m.info.text(), m.info.text()
        assert len(opened) == 1 and sorted(HUB.users("COM77")) == ["Conversations", "DATA ONLY"]
        assert REGISTRY.owners("COM77") == {"DATA ONLY": True, "Conversations": True}
        v.kind.setCurrentIndex(v.kind.findData("hebrew"))
        v.dest.setCurrentText("N0BBB")
        v.text.setPlainText("שלום " * 60)
        assert pump(app, v.send_btn.isEnabled, 3)
        v.send()
        assert v.session.snapshot()["current"] is not None, v.info.text()
        local = m.m.compose("N0BBB", "hello while DATA ONLY sends", receipt=False)
        m.m.submit(local)

        def done():
            m.m.process()
            cur = v.session.snapshot()["current"]
            return cur and cur["state"] in ("SUBMITTED", "FAILED", "TIMEOUT") and \
                m.m.find(local).state in (State.SENT, State.FAILED)
        ok = pump(app, done, 25)
        assert ok, (v.session.snapshot()["current"], m.m.find(local).state, m.m.find(local).error, v.info.text(),
                    m.m.last_error)
        assert v.session.snapshot()["current"]["state"] == "SUBMITTED", v.session.snapshot()["current"]["error"]
        assert m.m.find(local).state == State.SENT
        assert ra.c.protocol_violations == 0 and ra.c.tx_refused == 0
    finally:
        m.m and m.m.disconnect()
        m.release_port()
        m.close()
        v.session.disconnect()
        pump(app, lambda: v.session.snapshot()["connection"] == "disconnected", 3)
        shared_link.mode().set(False)
        assert HUB.users("COM77") == []


def test_status_fields_name_their_source():
    """S1-7 (Session 2): a field the radio does not report is never shown as a value."""
    from m17link_studio.data_only_view import inhibit_text, result_text
    assert "KISS control v1" in inhibit_text({"status_ext": None, "tx_inhibit": None})
    assert "valid bit clear" in inhibit_text({"status_ext": 2, "tx_inhibit": None})
    assert inhibit_text({"status_ext": 2, "tx_inhibit": False}) == "off (radio reports)"
    assert inhibit_text({"status_ext": 2, "tx_inhibit": True}).startswith("ON")
    assert "needs status extension v2" in result_text({"status_ext": 1})
    assert result_text({"status_ext": 2, "last_result": "sent", "result_seq": 3}) == "sent (radio reports, seq 3)"


def test_history_never_lags_the_state_label(app, view):
    """The label is read from the session on the timer, the table used to change only on a queued 'transfer' event.
    With the event delivery held back, label and table must still agree (they come from the same session state)."""
    v = view
    connect(app, v)
    arm(app, v)
    v.dest.setCurrentText("N0PEER")
    v.text.setPlainText("hello")
    v.event.disconnect(v._on_event)                      # the queued event never arrives: only the timer refreshes
    v.send_btn.click()
    assert pump(app, lambda: v.state.text() == "SUBMITTED", 10), v.state.text()
    assert v.history.rowCount() == 1 and v.history.item(0, 6).text() == "SUBMITTED"
