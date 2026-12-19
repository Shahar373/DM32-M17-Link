# SPDX-License-Identifier: MIT
"""Backend adapters for reliable messaging (R-TX-1, R-SDR-1, Q1): capability detection and the frame encoding, with the fake IIO
device and mocked SDR hand-over (SIMULATION / SYNTHETIC; no hardware)."""
from __future__ import annotations

import inspect
import sys

import numpy as np
import pytest
from vgw_fakes import FakePluto, fake_adi_module, wait_for

from m17link_vgw.core.gateway import Gateway
from m17link_vgw.radio import modem
from m17link_vgw.radio.base import TxFrame
from m17link_vgw.radio.modem import M17Demodulator, M17Modulator, vd_raw
from m17link_vgw.radio.pluto import TX_SCALE, PlutoBackend


HAS_REAL_ACKS = "on_ack" in inspect.signature(__import__("m17link_sdr.decoder", fromlist=["Decoder"]).Decoder).parameters


class _Msg:
    pass


def vd_text(**kw):
    return TxFrame("text", "GW1TST", "4X1ABC", text="hi", vd_id=77, ackreq=True, airtime_s=0.2, **kw)


def test_vd_raw_rules():
    assert vd_raw(TxFrame("text", "GW1TST", "4X1ABC", text="plain")) is None            # a plain SMS stays an SMS
    raw = vd_raw(vd_text())
    from m17link import vdata
    m = vdata.decode(raw)
    assert m.type == vdata.TEXT and m.id == 77 and m.flags & vdata.F_ACKREQ and m.flags & vdata.F_DST
    a = vdata.decode(vd_raw(TxFrame("ack", "GW1TST", "4X1ABC", vd_id=77, payload=bytes([1]))))
    assert a.type == vdata.ACK and a.body == (77).to_bytes(2, "big") + bytes([1]) and not a.flags & vdata.F_ACKREQ
    for bad in (TxFrame("text", "GW1TST", "@ALL", text="x", vd_id=5, ackreq=True),        # never a receipt request to a broadcast
                TxFrame("ack", "GW1TST", "@ALL", vd_id=5, payload=bytes([0])),
                TxFrame("ack", "GW1TST", "4X1ABC", payload=bytes([0]))):                    # a receipt needs the id it acknowledges
        with pytest.raises(ValueError):
            vd_raw(bad)


def _fake_receiver():
    """The SDR's ModemReceiver as it will look once R-SDR-1 is answered: the real one plus an ``on_ack`` callback."""
    from m17link_sdr.modem_rx import ModemReceiver

    class FakeModemReceiver(ModemReceiver):
        def __init__(self, rate, offset_hz, *, on_ack=None, **kw):
            super().__init__(rate, offset_hz, **kw)
            self.on_ack = on_ack
    return FakeModemReceiver


def test_demodulator_adapter_detects_on_ack_and_hands_over_receipts(monkeypatch):
    got = []
    dem = M17Demodulator(250_000.0, 50_000.0, got.append, receiver="modem", simulated=True)
    assert dem.ack_rx_supported is HAS_REAL_ACKS                 # the real SDR: on_ack only with contract v1.4 (PR #48)
    parts = modem.sdr_modem_parts()
    monkeypatch.setattr(modem, "sdr_modem_parts", lambda: {**parts, "ModemReceiver": _fake_receiver()})
    dem = M17Demodulator(250_000.0, 50_000.0, got.append, receiver="modem", simulated=True)
    assert dem.ack_rx_supported is True
    a = _Msg()
    a.src, a.dst, a.acked_id, a.result = "4X1ABC", "GW1TST", 77, 1
    dem.rx.on_ack(a)
    f = got[-1]
    assert (f.kind, f.src, f.dst, f.ack_for, f.ack_result) == ("ack", "4X1ABC", "GW1TST", 77, 1)


async def test_pluto_capability_matrix_and_vd_transmit(make_cfg, monkeypatch):
    monkeypatch.setitem(sys.modules, "adi", fake_adi_module())
    parts = modem.sdr_modem_parts()
    monkeypatch.setattr(modem, "sdr_modem_parts", lambda: {**parts, "ModemReceiver": _fake_receiver()})

    def cfg(allow):
        return make_cfg(f"pm{allow}", radio={"backend": "pluto", "tx_enabled": True, "receiver": "modem",
                                             "pluto": {"sample_rate": 1_000_000, "lo_offset_hz": 100_000, "tx_attenuation_db": -30.0}},
                        messaging={"reliable": {"enabled": True, "allow_physical": allow}})
    off = PlutoBackend(cfg(False))
    await off.start()
    try:
        await wait_for(lambda: off.state == "connected", what="connected")
        assert off.capabilities().reliable_owner == "none" and "allow_physical" in off.capabilities().reliable_reason
    finally:
        await off.stop()
    on = PlutoBackend(cfg(True))
    await on.start()
    try:
        await wait_for(lambda: on.state == "connected", what="connected")
        cap = on.capabilities()
        assert cap.reliable_owner == "gateway" and cap.reliable_reason == ""
        gw = Gateway(cfg(True), backend=on)
        gw.reliable.caps.set("4X1ABC", "yes", "operator")
        p = gw.reliable.plan("4X1ABC", "hi")
        assert p.mode == "vd_ack" and p.owner == "gateway" and p.retries is True
        gw.db.close()
        dev = FakePluto.instances[-1]
        r = await on.transmit(vd_text())
        assert r.ok and len(dev.tx_buffers) == 1
        iq, _ = dev.tx_buffers[0]
        assert np.abs(iq).max() <= TX_SCALE * 1.01
        out = []
        dem = M17Demodulator(1_000_000, 0.0, out.append, receiver="baseline")
        dem.feed(np.concatenate([iq / np.float32(TX_SCALE) * np.float32(0.3), np.zeros(200_000, np.complex64)]).astype(np.complex64))
        dem.flush()
        assert [(f.text, f.vd_id, f.ackreq) for f in out] == [("hi", 77, True)]            # the real SDR decoder reads it back
        bad = await on.transmit(TxFrame("ack", "GW1TST", "@ALL", vd_id=5, payload=bytes([0]), airtime_s=0.1))
        assert not bad.ok and "rejected" in bad.detail and len(dev.tx_buffers) == 1       # nothing keys
    finally:
        await on.stop()


def test_dm32_stays_plain_and_says_why(make_cfg):
    """Round 10 (G-5): the DM32 is no longer "plain because of Q1"; it owns retries only when every requirement holds (see
    tests/integration/test_dm32_reliable.py). Unconnected and by default it owns nothing and names the first unmet requirement."""
    from m17link_vgw.radio.dm32 import Dm32SerialBackend
    be = Dm32SerialBackend(make_cfg("dm", radio={"backend": "dm32"}))
    c = be.capabilities()
    assert c.reliable_owner == "none" and c.reliable_reason and "not connected" in c.reliable_reason


async def test_pluto_with_the_real_sdr_interface_is_gateway_owned_only_when_allowed(make_cfg, monkeypatch):
    """Real m17link_sdr (PR #48 interface present): allow_physical + open TX -> "gateway"; without allow_physical -> "none"."""
    if not HAS_REAL_ACKS:
        pytest.skip("this m17link_sdr has no reliable interface")
    monkeypatch.setitem(sys.modules, "adi", fake_adi_module())
    for allow, owner in ((False, "none"), (True, "gateway")):
        cfg = make_cfg(f"real{allow}", radio={"backend": "pluto", "tx_enabled": True, "receiver": "modem",
                                              "pluto": {"sample_rate": 1_000_000, "lo_offset_hz": 100_000, "tx_attenuation_db": -30.0}},
                       messaging={"reliable": {"enabled": True, "allow_physical": allow}})
        be = PlutoBackend(cfg)
        await be.start()
        try:
            await wait_for(lambda: be.state == "connected", what="connected")
            assert be.capabilities().reliable_owner == owner
            assert be.demod.vd_repeats_active == ("report" if allow else "suppress")
        finally:
            await be.stop()
