# SPDX-License-Identifier: MIT
"""Studio "SDR monitor (RX)" tab, headless (offscreen Qt), on SYNTHETIC IQ and the stand-in SDRconnect. No RF,
no hardware, no Telegram."""
import os
import pathlib
import sys
import time

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "host/sdk/python"), str(ROOT / "studio"), str(ROOT / "sdr")]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

QtWidgets = pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def pump(app, cond, timeout=30.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return False


def _view():
    from m17link_studio.app import DARK
    from m17link_studio.sdr_monitor_view import SdrMonitorView
    v = SdrMonitorView(DARK)
    v.resize(1300, 850)
    return v


def test_monitor_decodes_synthetic_and_never_forwards(app, tmp_path, monkeypatch):
    from m17link_sdr import config, synth
    monkeypatch.setattr(config.Config, "log_dir", lambda self: tmp_path / "sessions")
    v = _view()
    cfg = config.Config()
    cfg.receiver.source, cfg.receiver.channel_hz = "synthetic", 433_475_000.0
    cfg.filters.allowed_sources = ["4Z5ABC"]
    v.start(cfg, realtime=False)
    assert pump(app, lambda: v.status.text() == "SOURCE ENDED")
    v.refresh()
    texts = [v.msgs.item(r, 6).text().strip("\u202b\u202c") for r in range(v.msgs.rowCount())]
    assert texts == synth.FIELD_MESSAGES
    assert all(v.msgs.item(r, 1).text() == "SYNTHETIC" for r in range(v.msgs.rowCount()))
    assert "TELEGRAM_DISABLED" in v.details.toPlainText() and v.run.api is None
    assert v.spectrum.avg is not None and v.wf.lines > 0
    assert v.btn_start.isEnabled()
    v.shutdown()


def test_monitor_lna_control_and_bounded_recording(app, tmp_path, monkeypatch):
    from m17link_sdr import config
    from m17link_sdr.fake_sdrconnect import FakeSdrConnect
    monkeypatch.setattr(config.Config, "log_dir", lambda self: tmp_path / "sessions")
    ch = 433_475_000.0
    srv = FakeSdrConnect([{"kind": "sms", "text": "TEST 001"}, {"kind": "silence", "seconds": 4.0}], channel_hz=ch)
    try:
        v = _view()
        cfg = config.Config()
        cfg.receiver.source, cfg.receiver.channel_hz, cfg.receiver.port = "sdrconnect", ch, srv.port
        v.start(cfg)
        assert pump(app, lambda: v.run is not None and v.run.decoder is not None and v.antenna.count() >= 0
                    and v.lna.maximum() == 9)
        assert v.btn_apply.isEnabled()
        v.lna.setValue(5)
        v.apply_sdr()
        assert pump(app, lambda: srv.props["lna_state"] == "5")
        v.lna.setMaximum(20)
        v.lna.setValue(15)
        with pytest.raises(ValueError):
            v.run.src.request("lna_state", "15")                 # outside the device's 0..9
        with pytest.raises(ValueError):
            v.run.src.request("device_stream_enable", "false")   # not a receive-path setting
        v.rec_s.setValue(1)
        v.record()
        assert pump(app, lambda: v._rec is None and v.rec_path.exists())
        v.stop()
        assert v.status.text() == "STOPPED"
        sent = [(m["event_type"], m["property"]) for m in srv.log]
        assert ("set_property", "lna_state") in sent
        assert not any(e in ("start_recording", "apply_device_profile") for e, _ in sent)
    finally:
        srv.close()
    import json
    meta = json.loads(v.rec_path.read_text())
    # the stand-in speaks SDRconnect's protocol, so the source cannot tell it from the real one: LIVE
    assert meta["global"]["m17link:label"] == "LIVE" and meta["global"]["core:datatype"] == "ci16_le"
    data = v.rec_path.with_name(v.rec_path.name.replace(".sigmf-meta", ".sigmf-data"))
    assert data.stat().st_size == 250_000 * 4                     # exactly the 1 s limit


def test_monitor_follows_the_active_sdrplay_receiver(app, tmp_path, monkeypatch):
    """RSP1A first, then the operator switches SDRconnect to an RSP1B: label, LNA range and antennas follow."""
    from m17link_sdr import config
    from m17link_sdr.fake_sdrconnect import FakeSdrConnect
    monkeypatch.setattr(config.Config, "log_dir", lambda self: tmp_path / "sessions")
    ch = 433_475_000.0
    a, b = "RSP1A (SIMULATED)", "RSP1B (SIMULATED)"
    caps = {a: {"lna_max": 9, "antennas": "", "serial": "SIM1"}, b: {"lna_max": 8, "antennas": "Antenna A,Antenna B",
                                                                       "serial": "SIM2"}}
    srv = FakeSdrConnect([{"kind": "silence", "seconds": 5.0}], channel_hz=ch, devices=f"{a},{b}", caps=caps,
                         switch_device_after_s=(1.0, b))
    try:
        v = _view()
        cfg = config.Config()
        cfg.receiver.source, cfg.receiver.channel_hz, cfg.receiver.port = "sdrconnect", ch, srv.port
        v.start(cfg)
        assert pump(app, lambda: a in v.label.text() and v.lna.maximum() == 9 and not v.antenna.isEnabled())
        assert pump(app, lambda: b in v.label.text() and v.lna.maximum() == 8 and v.antenna.count() == 2)
        v.stop()
    finally:
        srv.close()


def test_monitor_separates_candidates_from_validated(app, tmp_path, monkeypatch):
    """Phase 12.4: the details pane keeps candidates (noise can make them) apart from validated counts, and the
    session summary appears when the source ends. SYNTHETIC IQ from the decoder dataset."""
    from m17link_sdr import config, dataset
    monkeypatch.setattr(config.Config, "log_dir", lambda self: tmp_path / "sessions")
    ds = dataset.make(tmp_path / "ds", only=["experiment_two_msgs_SYNTHETIC"])
    v = _view()
    cfg = config.Config()
    cfg.receiver.source, cfg.receiver.channel_hz = "file", 433_475_000.0
    cfg.receiver.file = str(ds / "experiment_two_msgs_SYNTHETIC.sigmf-meta")
    v.start(cfg, realtime=False, label="SYNTHETIC")
    assert pump(app, lambda: v.status.text() == "SOURCE ENDED")
    v.refresh()
    d = v.details.toPlainText()
    assert d.index("CANDIDATES") < d.index("VALIDATED") < d.index("NOT VALIDATED")
    assert "MESSAGES         2" in d and "SESSION SUMMARY: 2 message(s) validated" in d
    assert "not a lost message" in d and "TELEGRAM_DISABLED" in d
    assert v.source.currentIndex() == 3 and v.msgs.horizontalHeaderItem(5).text() == "dBFS (uncal.)"
    assert v.run.status()["summary"]["validated"]["messages"] == 2
    v.shutdown()
