# SPDX-License-Identifier: MIT
"""Phase 12: SDRplay receivers are interchangeable (RSP1A, RSP1B, ...). Against the SDRconnect stand-in only.

SYNTHETIC: the receivers are simulated entries in the stand-in, with made-up LNA ranges, antennas and serials. These
tests check our side of the documented API 1.0.3 (valid_devices, active_device, selected_device_name,
selected_device_serial, property_changed), not SDRconnect, an RSP1A or an RSP1B."""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import time

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "sdr"))

from m17link_sdr import config as CFG, sources, telegram  # noqa: E402
from m17link_sdr.fake_sdrconnect import FakeSdrConnect  # noqa: E402
from m17link_sdr.runner import ReceiverRun  # noqa: E402

CH = 433_475_000.0
A, B = "RSP1A (SIMULATED)", "RSP1B (SIMULATED)"
TWO = {A: {"lna_max": 9, "antennas": "", "serial": "SIM1A0001"},
       B: {"lna_max": 8, "antennas": "Antenna A,Antenna B", "serial": "SIM1B0002"}}


def _src(srv, **kw):
    s = sources.SdrConnectSource("127.0.0.1", srv.port, rate=250_000, centre_hz=CH - 50_000, **kw)
    s.label = "SYNTHETIC"
    return s


def _cfg(me="4Z5ABC"):
    c = CFG.Config()
    c.receiver.channel_hz, c.receiver.lo_offset_hz, c.receiver.reconnect_s = CH, 50_000, 0.5
    c.filters.allowed_sources = [me]
    c.telegram.enabled, c.telegram.chat_id, c.telegram.token_file = True, 12345, "(mock)"
    return c


def _events(summary):
    return [json.loads(ln) for ln in (pathlib.Path(summary["log_dir"]) / "events.jsonl").read_text("utf-8")
            .splitlines()]


def _run_until(run, n, limit=20.0):
    t0 = time.time()
    while time.time() - t0 < limit and len(run.messages) < n:
        run.step(0.5)


def test_defaults_assume_no_particular_receiver():
    r = CFG.Config().receiver
    assert r.receiver_name == "" and r.device_name == "" and r.device_serial == ""
    for f in (ROOT / "sdr" / "m17link_sdr").glob("*.py"):
        if f.name != "fake_sdrconnect.py":
            assert '"RSP1B"' not in f.read_text("utf-8"), f


def test_active_rsp1a_is_used_and_named_in_status_log_and_telegram():
    srv = FakeSdrConnect([{"kind": "sms", "text": "hello from the DM32", "src": "4Z5ABC"}], channel_hz=CH,
                         realtime=False, devices=f"{A},{B}", caps=TWO)
    api = telegram.MockBotApi()
    try:
        run = ReceiverRun(_cfg(), _src(srv), api, log_root=pathlib.Path(tempfile.mkdtemp()))
        run.open()
        _run_until(run, 1)
        st = run.status()
        summary = run.close()
    finally:
        srv.close()
    assert st["device"] == A and st["caps"]["lna_state_max"] == 9 and st["caps"]["antennas"] == []
    assert not any(m.get("event_type", "").startswith("selected_device") for m in srv.log)   # nothing switched
    ev = _events(summary)
    dev = [e for e in ev if e["event"] == "DEVICE"]
    assert dev and dev[0]["device"] == A
    assert len(api.sent) == 1 and f"Receiver: {A} via SDRconnect" in api.sent[0]["text"]


def test_select_by_name_and_by_serial():
    srv = FakeSdrConnect([], realtime=False, devices=f"{A},{B}", caps=TWO)
    try:
        s = _src(srv, device_name=B)
        s.open()
        assert s.device == B and s.caps["lna_state_max"] == 8 and s.caps["antennas"] == ["Antenna A", "Antenna B"]
        s.close()
        s = _src(srv, device_serial="SIM1A0001")
        s.open()
        assert s.device == A and s.serial == "SIM1A0001"
        s.close()
    finally:
        srv.close()
    sel = [(m["event_type"], m["value"]) for m in srv.log if m["event_type"].startswith("selected_device")]
    assert sel == [("selected_device_name", B), ("selected_device_serial", "SIM1A0001")]


def test_missing_or_unswitchable_receiver_is_reported_not_replaced():
    srv = FakeSdrConnect([], realtime=False, devices=A, caps={A: TWO[A]})
    try:
        with pytest.raises(sources.SourceError) as e:
            _src(srv, device_name=B).open()
        assert e.value.status == sources.NO_DEVICE and "available: " + A in str(e.value)
        with pytest.raises(sources.SourceError) as e:     # a serial that cannot be confirmed is not assumed
            _src(srv, device_serial="NOSUCH").open()
        assert e.value.status == "CONFIG" and "cannot be confirmed" in str(e.value)
    finally:
        srv.close()
    srv = FakeSdrConnect([], realtime=False, devices=f"{A},{B}", caps=TWO)
    try:
        with pytest.raises(sources.SourceError) as e:          # control off: we may not switch receivers
            sources.SdrConnectSource("127.0.0.1", srv.port, control=False, device_name=B).open()
        assert e.value.status == "CONFIG"
    finally:
        srv.close()


def test_no_active_receiver():
    srv = FakeSdrConnect([], realtime=False, devices=A, caps={A: TWO[A]}, active="")
    try:
        s = _src(srv)                         # one receiver connected, none active: that one is opened
        s.open()
        assert s.device == A
        s.close()
    finally:
        srv.close()
    srv = FakeSdrConnect([], realtime=False, devices=f"{A},{B}", caps=TWO, active="")
    try:
        with pytest.raises(sources.SourceError) as e:   # two and none active: the operator chooses
            _src(srv).open()
        assert e.value.status == sources.NO_DEVICE and A in str(e.value) and B in str(e.value)
    finally:
        srv.close()


def test_gain_and_antenna_follow_the_receivers_capabilities():
    srv = FakeSdrConnect([], realtime=False, devices=f"{A},{B}", caps=TWO)
    try:
        with pytest.raises(sources.SourceError) as e:
            _src(srv, device_name=B, lna_state=9).open()
        assert "0..8" in str(e.value) and B in str(e.value)
        s = _src(srv, device_name=A, lna_state=9)          # the same state is fine on the other receiver
        s.open()
        s.close()
        with pytest.raises(sources.SourceError) as e:
            _src(srv, device_name=A, antenna="Antenna B").open()
        assert "no selectable antenna" in str(e.value)
        s = _src(srv, device_name=B, antenna="Antenna B")
        s.open()
        s.close()
    finally:
        srv.close()


def test_receiver_switched_in_sdrconnect_mid_run():
    items = [{"kind": "sms", "text": "on the RSP1A", "src": "4Z5ABC"}, {"kind": "silence", "seconds": 2.0},
             {"kind": "sms", "text": "on the RSP1B", "src": "4Z5ABC"}]
    srv = FakeSdrConnect(items, channel_hz=CH, realtime=True, devices=f"{A},{B}", caps=TWO,
                         switch_device_after_s=(1.5, B))
    api = telegram.MockBotApi()
    try:
        # gap_s: a computer that pauses for half a second is "samples lost" to the receiver, which then rightly drops the
        # frame under way. That is not what is tested here (test_a_pause_... below), and a busy ci machine does it
        run = ReceiverRun(_cfg(), _src(srv, gap_s=30.0), api, log_root=pathlib.Path(tempfile.mkdtemp()))
        run.open()
        _run_until(run, 2)
        st = run.status()
        summary = run.close()
    finally:
        srv.close()
    ev = _events(summary)
    ch = [e for e in ev if e["event"] == "DEVICE_CHANGED"]
    assert ch and ch[0]["device"] == B, [e["event"] for e in ev]
    assert st["device"] == B and st["caps"]["lna_state_max"] == 8
    assert [m.text for m in run.messages] == ["on the RSP1A", "on the RSP1B"], [e["event"] for e in ev]
    assert f"Receiver: {A} via" in api.sent[0]["text"] and f"Receiver: {B} via" in api.sent[1]["text"]


def test_a_pause_in_the_middle_of_a_message_loses_it_and_says_so():
    """The computer stands still for longer than gap_s while a message arrives: never stitched, always in the log."""
    items = [{"kind": "silence", "seconds": 0.5}, {"kind": "sms", "text": "cut by the pause", "src": "4Z5ABC"},
             {"kind": "silence", "seconds": 2.0}, {"kind": "sms", "text": "after the pause", "src": "4Z5ABC"}]
    srv = FakeSdrConnect(items, channel_hz=CH, realtime=True, devices=A, caps={A: TWO[A]})
    try:
        src = _src(srv)
        run = ReceiverRun(_cfg(), src, telegram.MockBotApi(), log_root=pathlib.Path(tempfile.mkdtemp()))
        run.open()
        t0 = time.time()
        while not run.decoder.stages.c["lsf_valid"] and time.time() - t0 < 20:
            run.step(0.5)
        src._last_iq -= 2 * src.gap_s                    # as if the last block had come that much earlier
        _run_until(run, 1)
        summary = run.close()
    finally:
        srv.close()
    ev = [e["event"] for e in _events(summary)]
    assert [m.text for m in run.messages] == ["after the pause"], ev
    assert "DISCONTINUITY" in ev and src.stats["late_deliveries"] >= 1, ev


def test_lost_connection_is_retried_and_reception_resumes():
    items = [{"kind": "sms", "text": "before the loss", "src": "4Z5ABC"}, {"kind": "silence", "seconds": 2.0},
             {"kind": "sms", "text": "after reconnecting", "src": "4Z5ABC"}]
    srv = FakeSdrConnect(items, channel_hz=CH, realtime=True, disconnect_after_s=1.5)
    try:
        run = ReceiverRun(_cfg(), _src(srv), telegram.MockBotApi(), log_root=pathlib.Path(tempfile.mkdtemp()))
        run.open()
        _run_until(run, 2, limit=25)
        summary = run.close()
    finally:
        srv.close()
    names = [e["event"] for e in _events(summary)]
    assert "DEVICE_LOST" in names and "DEVICE_RECONNECTED" in names, names
    assert names.index("DEVICE_LOST") < names.index("DEVICE_RECONNECTED")
    assert [m.text for m in run.messages] == ["before the loss", "after reconnecting"]
    assert srv.connections == 2


def test_file_and_synthetic_sources_never_reconnect():
    c = _cfg()
    run = ReceiverRun(c, sources.SyntheticSource([], rate=250_000, offset_hz=50_000, centre_hz=CH - 50_000),
                      None, log_root=pathlib.Path(tempfile.mkdtemp()))
    assert run.reconnect_s == 0
