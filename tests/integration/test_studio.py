# SPDX-License-Identifier: MIT
"""M17Link Studio: headless (offscreen Qt) tests of engine, views and CPS. SYNTHETIC data only."""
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
        cps.Codeplug.from_json(j.replace('"version": 1', '"version": 2'))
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
