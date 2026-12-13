# SPDX-License-Identifier: MIT
"""M17Link Studio: headless (offscreen Qt) tests of engine, views and CPS. SYNTHETIC data only."""
import json
import os
import pathlib
import sys
import time

import numpy as np
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "host/sdk/python"), str(ROOT / "studio")]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from m17link import cps  # noqa: E402
from m17link_studio import engine as E  # noqa: E402

QtWidgets = pytest.importorskip("PySide6.QtWidgets")


def run_engine(src, timeout=30):
    e = E.Engine()
    e.start(src)
    t0 = time.time()
    while e.running and time.time() - t0 < timeout:
        time.sleep(0.02)
    evs = []
    while True:
        d = e.drain()
        if not d:
            break
        evs += d
    return e, evs


def test_engine_demo_decodes_packets_and_streams():
    e, evs = run_engine(E.DemoSource(realtime=False, bursts=4))
    assert e.error == ""
    texts = [bytes.fromhex(x["data"]) for x in evs if x["event"] == "packet"]
    assert texts == [b"\x05Demo message 0 from W1AW\x00", b"\x05Demo message 2 from M17LNK-1\x00"]
    streams = [x for x in evs if x["event"] == "stream" and x["trusted"]]
    assert len(streams) == 50


def test_engine_bounded_event_queue():
    e = E.Engine(max_events=10)
    e.start(E.DemoSource(realtime=False, bursts=2))
    while e.running:
        time.sleep(0.02)
    assert len(e.events) == 10 and e.dropped_events > 0


def test_engine_file_replay_iq(tmp_path):
    from m17link import core
    import ctypes as C
    lsf = core.lsf_bytes(core.addr_encode("@ALL"), core.addr_encode("N0CALL"), 0x02)
    bb = core.synth_packet_baseband(lsf, b"\x05file\x00")
    n = len(bb)
    iq = (C.c_float * (2 * n))()
    ph = C.c_double(0)
    core.lib.m17_fm_iq((C.c_float * n)(*bb), n, 48000.0, 2000.0, C.byref(ph), iq)
    a = np.concatenate([np.zeros(20000, np.float32), np.frombuffer(iq, np.float32), np.zeros(20000, np.float32)])
    p = tmp_path / "x.cf32"
    a.tofile(p)
    e, evs = run_engine(E.FileSource(str(p), "cf32", 48000.0, 2000.0))
    assert [bytes.fromhex(x["data"]) for x in evs if x["event"] == "packet"] == [b"\x05file\x00"]


def test_eye_and_histogram_find_four_levels():
    from m17link import core
    lsf = core.lsf_bytes(core.addr_encode("@ALL"), core.addr_encode("N0CALL"), 5)
    pay = bytes(np.random.default_rng(1).integers(0, 256, 16 * 30, dtype=np.uint8))
    x = np.frombuffer(core.synth_stream_baseband(lsf, pay, 30), dtype=np.float32)
    h, edges = E.symbol_histogram(x)
    centres = (edges[:-1] + edges[1:]) / 2
    for level in (-2400, -800, 800, 2400):
        near = np.abs(centres - level) < 250
        assert h[near].sum() > 0.15 * h.sum() / 1.0 / 4, level
    assert E.eye_traces(x).shape[1] == 21
    assert E.eye_traces(np.zeros(5000, np.float32)).shape[0] == 0


def test_cps_validation_rules():
    cp = cps.demo_codeplug()
    assert [i for i in cps.validate(cp) if i.level == "error"] == []
    cp.channels.append(cps.Channel("Bad air", 121_500_000, 121_500_000, "AM-RX"))
    cp.channels.append(cps.Channel("Air FM", 125_000_000, None, "FM"))
    cp.channels.append(cps.Channel("Bcast TX", 98_000_000, 98_000_000, "WFM-RX"))
    cp.channels.append(cps.Channel("Out of band", 300_000_000, 300_000_000, "FM"))
    cp.channels.append(cps.Channel("DMR no CC", 438_000_000, 438_000_000, "DMR", timeslot=3))
    cp.channels.append(cps.Channel("M17 bad", 433_000_000, 433_000_000, "M17", can=16, contact="#BAD"))
    msgs = [i.message for i in cps.validate(cp) if i.level == "error"]
    assert sum("receive-only" in m for m in msgs) == 2
    assert any("must use mode AM-RX" in m for m in msgs)
    assert any("outside the DM-32UV" in m for m in msgs)
    assert any("color code" in m for m in msgs) and any("timeslot" in m for m in msgs)
    assert any("CAN" in m for m in msgs) and any("destination" in m for m in msgs)


def test_cps_roundtrip_csv_json_and_versioning():
    cp = cps.demo_codeplug()
    j = cp.to_json()
    assert cps.Codeplug.from_json(j).to_json() == j
    cp2 = cps.Codeplug()
    assert cp2.channels_from_csv(cp.channels_to_csv()) == []
    assert [c.__dict__ for c in cp2.channels] == [c.__dict__ for c in cp.channels]
    errs = cp2.channels_from_csv("name,rx_hz\nok,145000000\n,1\nx,notanumber\n")
    assert len(cp2.channels) == 1 and len(errs) == 2
    with pytest.raises(ValueError):
        cps.Codeplug.from_json(j.replace('"version": 2', '"version": 3'))
    y = cp.to_qdmr_yaml()
    assert "rxOnly: true" in y and "Tower 118.1" in y


def test_cps_write_gate():
    cp = cps.demo_codeplug()
    with pytest.raises(cps.WriteRefused):
        cps.write_to_radio(cp, "/dev/null", "N0CALL", None)
    with pytest.raises(cps.WriteRefused):   # approval for different content does not count
        other = cps.demo_codeplug()
        other.callsign = "W1AW"
        cps.write_to_radio(cp, "/dev/null", "N0CALL", cps.approval_token(other, "N0CALL"))
    bad = cps.demo_codeplug()
    bad.channels[0].tx_hz = 125_000_000
    with pytest.raises(cps.WriteRefused):
        cps.write_to_radio(bad, "/dev/null", "N0CALL", cps.approval_token(bad, "N0CALL"))
    with pytest.raises(NotImplementedError):  # even fully approved: no hardware path exists
        cps.write_to_radio(cp, "/dev/null", "N0CALL", cps.approval_token(cp, "N0CALL"))


def test_main_window_offscreen(tmp_path):
    from m17link_studio import app as A
    qapp = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    A.apply_theme(qapp, A.DARK)
    w = A.MainWindow()
    w.show()
    w.engine.start(E.DemoSource(realtime=False, bursts=4))
    t0 = time.time()
    while (w.engine.running or w.engine.events) and time.time() - t0 < 30:
        qapp.processEvents()
        w.tick()
        time.sleep(0.01)
    w.tick()
    assert w.banner.isVisible() and "SYNTHETIC" in w.banner.text()
    assert w.packet_table.rowCount() == 2
    assert w.packet_table.item(0, 5).text() == "Demo message 0 from W1AW"
    assert w.packet_table.item(0, 1).text() == "W1AW"
    assert w.timeline.rowCount() > 50
    assert len(w.eye.traces) > 0 and w.hist.h.sum() > 0
    w.timeline.selectRow(1)
    assert '"decoded"' in w.inspector.toPlainText()
    assert [i for i in w.cps.validate() if i.level == "error"] == []
    out = os.environ.get("M17LINK_STUDIO_SHOTS")
    if out:
        pathlib.Path(out).mkdir(parents=True, exist_ok=True)
        for i in range(w.tabs.count()):
            w.tabs.setCurrentIndex(i)
            qapp.processEvents()
            w.grab().save(f"{out}/studio_{i}_{w.tabs.tabText(i).replace(' ', '_').lower()}.png")
    w.close()


# ---- Phase 3: extended CPS, communication, networking, research panels ------------------------------------------------
def _qapp():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def test_cps_v2_scan_lists_contacts_talkgroups_and_v1_upgrade():
    cp = cps.demo_codeplug()
    assert cps.validate(cp) == [] and cp.scan_lists
    j = cp.to_json()
    assert cps.Codeplug.from_json(j).to_json() == j
    v1 = j.replace('"version": 2', '"version": 1')
    assert cps.Codeplug.from_json(v1).scan_lists == []          # v1 has no scan lists: read, upgraded on save
    with pytest.raises(ValueError):
        cps.Codeplug.from_json(j.replace('"version": 2', '"version": 3'))
    cp.scan_lists.append({"name": "Bad", "channels": ["Local FM", "Local FM", "Nope"], "priority": "VHF RPT"})
    cp.contacts.append({"name": "Bad M17", "kind": "M17", "address": "not a call!"})
    cp.contacts.append({"name": "Bad DMR", "kind": "DMR", "address": "0"})
    cp.contacts.append({"name": "W1AW", "kind": "M17", "address": "W1AW"})          # duplicate name
    cp.talkgroups.append({"name": "Huge", "id": 99_999_999, "timeslot": 3})
    cp.channels[2].contact = "Nowhere"
    iss = cps.validate(cp)
    msgs = [i.message for i in iss if i.level == "error"]
    for frag in ("channel listed twice", "unknown channel 'Nope'", "priority channel", "M17 destination",
                 "DMR ID", "duplicate contact", "talkgroup id", "talkgroup timeslot"):
        assert any(frag in m for m in msgs), frag
    assert any(i.level == "warning" and "Nowhere" in i.message for i in iss)


def test_cps_list_csv_and_verified_backup(tmp_path):
    cp = cps.demo_codeplug()
    cp2 = cps.Codeplug()
    for kind in ("contacts", "talkgroups"):
        assert cp2.list_from_csv(kind, cp.list_to_csv(kind)) == []
    assert cp2.talkgroups == cp.talkgroups and cp2.contacts == cp.contacts
    assert len(cp2.list_from_csv("talkgroups", "name,id,timeslot\nA,1,1\n,2,1\nB,x,1\n")) == 2
    b = cps.make_backup(cp, "lab", when="2026-01-01T00:00:00Z")
    got, meta = cps.read_backup(b)
    assert got.digest() == cp.digest() and meta["note"] == "lab"
    with pytest.raises(cps.BackupCorrupt):
        cps.read_backup(b.replace("Local FM", "Lokal FM"))
    with pytest.raises(cps.BackupCorrupt):
        cps.read_backup(b[:-20])
    with pytest.raises(cps.BackupCorrupt):
        cps.read_backup(cp.to_json())                            # a plain codeplug is not a backup


def test_cps_panel_editors_backup_restore(tmp_path):
    from m17link_studio import panels as P
    _qapp()
    v = P.CpsView()
    assert v.validate() == [] and v.scans.table.rowCount() == 2 and v.sub.count() == 5
    v.add_template("FM RPT", 145_600_000, 145_000_000, "FM")
    v.add_template("AIR", 118_000_000, None, "AM-RX")
    v.scans.add_row()
    r = v.scans.table.rowCount() - 1
    for c, val in enumerate(("Mine", "Local FM, AIR 8", "AIR 8")):
        v.scans.table.setItem(r, c, QtWidgets.QTableWidgetItem(val))
    assert [i for i in v.validate() if i.level == "error"] == [], v.issues.toPlainText()
    f = tmp_path / "cp.m17bak.json"
    v.backup(str(f))
    assert "verified" in v.issues.toPlainText()
    v.cp = cps.demo_codeplug()
    v.load_table()
    v.restore(str(f))
    assert v.scans.table.rowCount() == 3 and v.table.rowCount() == 8
    f.write_text(f.read_text().replace("Mine", "Mime"))
    v.restore(str(f))
    assert "NOT restored" in v.issues.toPlainText()
    # an airband channel with a TX frequency stays an error through the panel too
    v.table.setItem(7, 2, QtWidgets.QTableWidgetItem("118000000"))
    assert any("receive-only" in i.message for i in v.validate() if i.level == "error")


def test_comm_panel_text_file_progress_cancel(tmp_path):
    from m17link_studio import panels as P
    qapp = _qapp()
    v = P.CommView()
    try:
        v.text.setText("shalom from Studio")
        v.send_text()
        f = tmp_path / "blob.bin"
        f.write_bytes(bytes(range(256)) * 40)                    # 10 KiB: 13 fragments
        v.send_file(str(f))
        t0 = time.time()
        while time.time() - t0 < 20 and not all(m.done for m in v.out):
            qapp.processEvents()
            v.tick()
            time.sleep(0.02)
        assert [m.state for m in v.out] == [P.A.MsgState.DELIVERED] * 2
        for _ in range(50):                                       # the simulated peer's reply
            v.tick()
            if v.history.rowCount() >= 3:
                break
            time.sleep(0.05)
        rows = [[v.history.item(r, c).text() for c in range(6)] for r in range(v.history.rowCount())]
        assert any(r[1] == "received" and "got 18 B" in r[5] for r in rows)
        assert any(r[1] == "sent" and r[5] == "blob.bin" for r in rows)
        assert v.queue.item(1, 6).text() == "100%" and "SIMULATION" in v.stats.text()
        assert v.link.peer_log[1].data == f.read_bytes()
        # cancel a long transfer mid-way
        v.link.set_loss(0.0)
        f2 = tmp_path / "big.bin"
        f2.write_bytes(bytes(200_000))
        v.send_file(str(f2))
        v.queue.setRowCount(len(v.out))
        v.tick()
        v.queue.selectRow(2)
        v.cancel_sel()
        assert v.out[2].wait(5) and v.out[2].state == P.A.MsgState.CANCELLED
    finally:
        v.close_link()


def test_net_panel_sim_model_unavailable_and_ip_sim():
    from m17link_studio import panels as P
    _qapp()
    v = P.NetView()
    v.read_sim()
    assert v.sim_banner.isHidden() is False or v.model["simulated"]
    vals = {(v.status.item(r, 0).text(), v.status.item(r, 1).text()): v.status.item(r, 2).text()
            for r in range(v.status.rowCount())}
    assert vals[("M17 host link", "rx_only_image")] == "1"
    assert vals[("Power", "supply_mv")] == "unavailable"
    v.url.setText("http://127.0.0.1:9")                           # nothing listens: every value unavailable
    v.read_radio()
    vals = [v.status.item(r, 2).text() for r in range(v.status.rowCount())]
    assert set(vals) == {"unavailable"} and not v.model["simulated"]
    v.ip_size.setValue(3000)
    v.run_ip_sim()
    assert "delivered intact" in v.ip_out.text() and "4 IP fragment" in v.ip_out.text()


def test_research_panel_analyze_export_raw_bits(tmp_path):
    from m17link_studio import panels as P
    cli = ROOT / "build" / "tools" / "cli" / "m17link"
    if not cli.exists():
        pytest.skip("m17link CLI not built")
    import subprocess
    cap = tmp_path / "p.cf32"
    subprocess.run([str(cli), "gen", "--format", "cf32", "--rate", "240000", "--out", str(cap), "--mode", "packet",
                    "--text", "research", "--dst", "AB1CD"], check=True, capture_output=True)
    _qapp()
    v = P.ResearchView(dict(fg="#fff"))
    assert v.mod is not None
    v.rate.setText("240000")
    res = v.run(str(cap))
    assert len(res["transmissions"]) == 1 and v.txt.item(0, 14).text() == "research"
    assert "SYNTHETIC" in v.label.text()
    v.txt.selectRow(0)
    raw = v.raw.toPlainText()
    assert "packet 0" in raw and "01110010" in raw              # 'r' = 0x72 in the bit view
    v.export_jsonl(str(tmp_path / "e.jsonl"))
    v.export_csv(str(tmp_path / "t.csv"))
    v.export_payloads(str(tmp_path / "pay"))
    assert (tmp_path / "t.csv").read_text().count("\n") == 2
    assert any(json.loads(x).get("transmission") for x in (tmp_path / "e.jsonl").read_text().splitlines())
    assert list((tmp_path / "pay").glob("*_packet0.bin"))
    assert P.bits_text(b"\x00\xff") == "000000  00 ff                    00000000 11111111"


def test_waterfall_push_bounded():
    from m17link_studio import panels as P
    _qapp()
    w = P.WaterfallView({"fg": "#fff"}, rows=50, bins=64)
    for i in range(120):
        w.push(np.linspace(-120, 0, 1024) + i % 3)
    assert w.img.shape == (50, 64) and w.lines == 120 and w.img[0, -1] == 255 and w.img[0, 0] == 0
    w.resize(200, 100)
    w.grab()


def test_apps_panels_health_messenger_linktest(tmp_path):
    from PySide6 import QtWidgets
    from m17link_studio import apps_panels as AP
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    h = AP.HealthView()
    h.pick_csv(str(tmp_path / "h.csv"))
    h.read_sim()
    assert h.banner.isVisibleTo(h) and h.table.rowCount() > 20
    vals = {h.table.item(r, 0).text(): h.table.item(r, 1).text() for r in range(h.table.rowCount())}
    assert vals["Battery (V)"] == "7.65" and vals["Least free task stack (B)"] == "unavailable"
    h.close_logs()
    assert "simulation" in (tmp_path / "h.csv").read_text()
    m = AP.MessengerView()
    m.dst.setText("N0PEER")
    m.ack.setChecked(True)
    m.encode()
    assert "voice+data slots" in m.out.toPlainText()
    m.decode()
    assert "Meet at the repeater" in m.out.toPlainText()
    m.hex.setText("d1ff")
    m.decode()
    assert "not a valid" in m.out.toPlainText()
    lt = AP.LinkTestView()
    d = tmp_path / "dump.txt"
    d.write_text("lt.state=done\nlt.sent=10\nlt.echoes=9\nlt.rtt_avg_ms=-\n")
    lt.replay(str(d))
    rows = {lt.table.item(r, 0).text(): lt.table.item(r, 1).text() for r in range(lt.table.rowCount())}
    assert rows["round_trip_loss"] == "0.1" and rows["rtt_avg_ms"] == "unavailable" and rows["source"] == "replay"
    lt.export(str(tmp_path / "r.csv"))
    assert (tmp_path / "r.csv").read_text().startswith("state,")
    del app


def test_messenger_client_view_simulation(tmp_path):
    """The live Messenger tab against the offline SIMULATION: nothing leaves without Send and the radio's own
    confirmation; receipts, incoming messages, contacts and history."""
    import time as _t
    from PySide6 import QtWidgets
    from m17link_studio import messenger_view as MV
    from m17link.messenger import State
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    v = MV.MessengerClientView(history=str(tmp_path / "m.json"), timer_ms=0)
    v.port.setCurrentText("simulation")
    v.toggle_connection()
    assert "SIMULATION" in v.banner.text() and v.simbox.isVisibleTo(v)

    def spin(sec, cond=None):
        end = _t.monotonic() + sec
        while _t.monotonic() < end:
            v.tick()
            app.processEvents()
            if cond is not None and cond():
                return True
            _t.sleep(0.01)
        return cond() if cond else True

    v.to.setText("N0PEER")
    v.text.setText("x" * 81)
    v.queue_message()
    assert "too long" in v.info.text()
    v.text.setText("Meet at 6")
    v.queue_message()
    m = v.m
    local = m.messages[-1].local
    spin(0.3)
    assert m.find(local).state == State.QUEUED and m.sim.heard == []
    v.table.selectRow(v._shown.index(local))
    v.send_selected()
    assert spin(1.0, lambda: m.find(local).state == State.FAILED)      # not armed on the radio
    assert m.sim.heard == []
    v.ask_arm()
    assert "answer it on the radio" in v.info.text()
    m.sim.confirm()
    v.table.selectRow(v._shown.index(local))
    v.resend_selected()
    v.table.selectRow(v._shown.index(local))
    v.send_selected()
    assert spin(3.0, lambda: m.find(local).state == State.DELIVERED)
    m.sim.say("Hello from the simulated peer")
    assert spin(2.0, lambda: m.unread() == 1)
    v.c_call.setText("AB1CD")
    v.c_name.setText("Dana")
    v.add_contact()
    assert any("AB1CD" in v.contacts.item(i).text() for i in range(v.contacts.count()))
    v.resize(1100, 560)
    v.show()
    spin(0.2)
    out = os.path.join(os.path.dirname(__file__), "..", "..", "docs", "ui-ux", "studio", "messenger_live.png")
    if os.environ.get("M17LINK_SCREENSHOTS"):
        v.grab().save(out)
    v.toggle_connection()
    assert (tmp_path / "m.json").exists()
    v.close()
