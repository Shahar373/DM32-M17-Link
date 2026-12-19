# SPDX-License-Identifier: MIT
"""Radio backends without hardware: ADALM-PLUTO and split SDR against a fake ``adi`` (pyadi-iio) module and a fake
IQ source fed with IQ from the gateway's own modem (HOST / SYNTHETIC), DM32 against the Phase 10 virtual radios
(m17link.peer_sim, SIMULATION).

Pluto: receives a text; ``transmit`` refuses when tx_enabled is false even when called directly; with tx_enabled a
transmission writes exactly one buffer (which decodes back to the text), at the configured attenuation, and the
attenuation goes back to -89.75 dB after; a missing ``adi`` makes the backend 'unavailable'.
Split SDR: receives a text through the RX source factory; without ``adi`` TX is unavailable and reported so in the
capabilities and device readiness; with the fake ``adi`` TX opens.
DM32: armed gateway -> TRANSMITTED (radio_reported) -> ACKNOWLEDGED from the addressed station; without the radio
operator's Host TX the message stays QUEUED with "waiting: device_not_ready" (the gateway never arms the radio);
text from a station arrives as RECEIVED; capabilities are what the firmware offers.
"""
from __future__ import annotations

import asyncio
import sys

import numpy as np
import pytest
from vgw_fakes import FakePluto, FakeRxSource, fake_adi_module, wait_for

from m17link_vgw.radio.base import TxFrame
from m17link_vgw.radio.modem import M17Demodulator, M17Modulator
from m17link_vgw.radio.pluto import IDLE_ATTEN, RX_FULL_SCALE, TX_SCALE, PlutoBackend
from m17link_vgw.radio.split_sdr import SplitSdrBackend


def pluto_cfg(make_cfg, tx_enabled: bool, sub: str = "p"):
    return make_cfg(sub, radio={"backend": "pluto", "tx_enabled": tx_enabled,
                                "pluto": {"sample_rate": 1_000_000, "lo_offset_hz": 100_000,
                                          "tx_attenuation_db": -30.0}})


@pytest.fixture
def fake_adi(monkeypatch):
    m = fake_adi_module()
    monkeypatch.setitem(sys.modules, "adi", m)
    return m


async def started_pluto(cfg):
    be = PlutoBackend(cfg)
    got = []
    be.on_rx(got.append)
    await be.start()
    await wait_for(lambda: be.state == "connected", what="Pluto connected")
    return be, got, FakePluto.instances[-1]


async def test_pluto_receives_text(make_cfg, fake_adi):
    cfg = pluto_cfg(make_cfg, tx_enabled=False)
    be, got, dev = await started_pluto(cfg)
    try:
        assert dev.uri == cfg.radio.pluto.uri
        assert dev.rx_lo == cfg.radio.frequency_hz - 100_000
        assert dev.tx_lo == cfg.radio.frequency_hz
        assert dev.tx_hardwaregain_chan0 == IDLE_ATTEN              # idle at start: minimum power
        mod = M17Modulator(1_000_000, 100_000)
        z = mod.text_iq("4X1ABC", "GW1TST", "שלום מהפלוטו", 0.3) * np.float32(RX_FULL_SCALE)
        dev.feed(np.concatenate([np.zeros(100_000, np.complex64), z, np.zeros(200_000, np.complex64)]))
        await wait_for(lambda: got, timeout=10, what="RX frame")
        f = got[0]
        assert (f.kind, f.src, f.dst, f.text) == ("text", "4X1ABC", "GW1TST", "שלום מהפלוטו")
        assert f.signal.level_dbfs is not None
        assert be.counters["rx_text"] == 1
        caps = be.capabilities()
        assert caps.tx_packet and caps.rx_packet and not caps.simulated
        assert be.physical is True
    finally:
        await be.stop()
    assert be.state == "stopped"


async def test_pluto_transmit_refused_when_tx_disabled(make_cfg, fake_adi):
    be, got, dev = await started_pluto(pluto_cfg(make_cfg, tx_enabled=False))
    try:
        r = await be.transmit(TxFrame("text", "GW1TST", "4X1ABC", text="must not go out", airtime_s=0.3))
        assert r.ok is False and "tx_enabled" in r.detail and r.evidence == ""
        assert dev.tx_buffers == []
        assert -30.0 not in dev.atten_history                       # never raised the power
    finally:
        await be.stop()


async def test_pluto_transmit_one_buffer_with_attenuation(make_cfg, fake_adi):
    be, got, dev = await started_pluto(pluto_cfg(make_cfg, tx_enabled=True))
    try:
        r = await be.transmit(TxFrame("text", "GW1TST", "4X1ABC", text="שלום מהשער", airtime_s=0.3))
        assert r.ok and r.evidence == "iq_sent" and r.airtime_s > 0
        assert len(dev.tx_buffers) == 1
        iq, atten = dev.tx_buffers[0]
        assert atten == -30.0                                       # the configured attenuation during TX
        assert dev.tx_hardwaregain_chan0 == IDLE_ATTEN              # back to -89.75 dB after
        assert dev.atten_history[-2:] == [-30.0, IDLE_ATTEN]
        assert np.abs(iq).max() <= TX_SCALE * 1.01
        assert be.state == "connected"
        # the buffer is a valid M17 SMS (TX LO = channel, so the IQ is at 0 Hz offset)
        out = []
        dem = M17Demodulator(1_000_000, 0.0, out.append)
        dem.feed(np.concatenate([iq / np.float32(TX_SCALE) * np.float32(0.3),
                                 np.zeros(200_000, np.complex64)]).astype(np.complex64))
        dem.flush()
        assert [(f.src, f.dst, f.text) for f in out] == [("GW1TST", "4X1ABC", "שלום מהשער")]
        from m17link_vgw.radio.base import RadioError
        assert be._rx_guard_until > 0                               # RX stays blanked briefly after the burst
        # K14: a kind the modem cannot send is a failed result, not an exception, and nothing keys
        bad = await be.transmit(TxFrame("location", "GW1TST", "4X1ABC", airtime_s=0.1))
        assert not bad.ok and "unsupported" in bad.detail and bad.airtime_s == 0.0
        assert len(dev.tx_buffers) == 1 and dev.tx_hardwaregain_chan0 == IDLE_ATTEN
        # memory guard: a burst whose IQ would exceed radio.pluto.max_tx_iq_mb is refused before keying
        assert 10 < be.iq_mb(int(1.44 * 48_000)) < 13         # an 821-byte SMS at 1 MS/s is about 11.5 MB of IQ
        be.cfg.radio.pluto.sample_rate = 30_000_000            # same SMS at 30 MS/s: about 350 MB > 256 MB
        big = await be.transmit(TxFrame("text", "GW1TST", "4X1ABC", text="x" * 800, airtime_s=1.5))
        assert not big.ok and "max_tx_iq_mb" in big.detail
        assert len(dev.tx_buffers) == 1 and dev.tx_hardwaregain_chan0 == IDLE_ATTEN
    finally:
        await be.stop()


async def test_pluto_transmit_records_a_timeline_and_the_receiver_recovery(make_cfg, fake_adi):
    """Timing instrumentation (measurement only): every step of a burst is marked, in order, and after the burst the
    receive thread marks the first valid buffer and the receiver being ready again. The Pluto backend does not
    reconfigure the receive path, and says so."""
    from m17link_vgw.radio.timing import TxTimeline
    be, got, dev = await started_pluto(pluto_cfg(make_cfg, tx_enabled=True))
    try:
        fr = TxFrame("text", "GW1TST", "4X1ABC", text="timing", airtime_s=0.3)
        fr.timeline = TxTimeline("t1", "text")
        r = await be.transmit(fr)
        assert r.ok
        m = fr.timeline.marks
        order = ["encode_start", "encode_done", "rx_suspended", "tx_configured", "iq_submitted", "tx_done_est",
                 "tx_cleanup_done"]
        assert all(k in m for k in order), sorted(m)
        assert [m[k] for k in order] == sorted(m[k] for k in order)
        assert fr.timeline.waveform_s == pytest.approx(len(dev.tx_buffers[0][0]) / 1_000_000)
        assert fr.timeline.rx_reconfigured is False
        await wait_for(lambda: "first_rx_buffer" in fr.timeline.marks, what="first RX buffer after the burst")
        p = fr.timeline.phases()
        assert p["receiver_blind_s"] is not None and p["receiver_blind_s"] >= 0.2 - 0.05   # at least the RX guard
        assert p["tx_function_s"] >= fr.timeline.waveform_s                                  # waveform + cleanup
    finally:
        await be.stop()


async def test_pluto_without_adi_is_unavailable(make_cfg, monkeypatch):
    monkeypatch.setitem(sys.modules, "adi", None)                   # pyadi-iio not installed
    be = PlutoBackend(pluto_cfg(make_cfg, tx_enabled=True))
    await be.start()
    try:
        await wait_for(lambda: be.state == "unavailable", what="unavailable")
        assert "pyadi-iio is not installed" in be.last_error
        r = await be.transmit(TxFrame("text", "GW1TST", "4X1ABC", text="x", airtime_s=0.2))
        assert r.ok is False and "not ready" in r.detail
    finally:
        await be.stop()


async def test_pluto_rejects_frequency_outside_ad9364(make_cfg):
    from m17link_vgw.radio.base import RadioError
    with pytest.raises(RadioError):
        PlutoBackend(make_cfg("f", radio={"backend": "pluto", "frequency_hz": 50_000_000}))


async def test_pluto_configure_bounds(make_cfg, fake_adi):
    from m17link_vgw.radio.base import RadioError
    be, got, dev = await started_pluto(pluto_cfg(make_cfg, tx_enabled=False))
    try:
        with pytest.raises(RadioError):
            await be.configure(tx_attenuation_db=3.0)
        with pytest.raises(RadioError):
            await be.configure(tx_freq_correction_hz=60_000)
        with pytest.raises(RadioError):
            await be.configure(sample_rate=2)
        v = await be.configure(tx_freq_correction_hz=3600)
        assert v["tx_freq_correction_hz"] == 3600
        assert dev.tx_lo == be.cfg.radio.frequency_hz + 3600
    finally:
        await be.stop()


# ---- split SDR ---------------------------------------------------------------------------------------------------------
def split_cfg(make_cfg, tx_enabled=False, sub="s"):
    return make_cfg(sub, radio={"backend": "split_sdr", "tx_enabled": tx_enabled,
                                "split_sdr": {"rx_source": "synthetic", "rx_sample_rate": 250_000,
                                              "rx_lo_offset_hz": 50_000}})


def split_source(text: str):
    z = M17Modulator(250_000, 50_000).text_iq("4X5DEF", "GW1TST", text, 0.3)
    return FakeRxSource(np.concatenate([np.zeros(25_000, np.complex64), z, np.zeros(50_000, np.complex64)]))


async def test_split_sdr_receives_text_and_tx_unavailable_without_adi(make_cfg, monkeypatch):
    monkeypatch.setitem(sys.modules, "adi", None)
    src = split_source("RX דרך ה-RSP")
    be = SplitSdrBackend(split_cfg(make_cfg, tx_enabled=True), rx_source_factory=lambda: src)
    got = []
    be.on_rx(got.append)
    await be.start()
    try:
        await wait_for(lambda: got, timeout=10, what="split SDR RX")
        assert (got[0].src, got[0].text) == ("4X5DEF", "RX דרך ה-RSP")
        assert src.opened
        assert be.tx_state == "unavailable"
        caps = be.capabilities()
        assert caps.rx_packet is True and caps.tx_packet is False and caps.tx_voice is False
        ok, why = be.device_tx_ready()
        assert ok is False and "unavailable" in why
        r = await be.transmit(TxFrame("text", "GW1TST", "4X5DEF", text="x", airtime_s=0.2))
        assert r.ok is False
        assert be.state == "connected"                              # RX keeps working without TX
    finally:
        await be.stop()
    assert src.closed


async def test_split_sdr_tx_with_fake_adi(make_cfg, fake_adi):
    src = split_source("hello")
    be = SplitSdrBackend(split_cfg(make_cfg, tx_enabled=True, sub="s2"), rx_source_factory=lambda: src)
    await be.start()
    try:
        assert be.tx_state == "open"
        assert be.capabilities().tx_packet is True
        assert be.device_tx_ready() == (True, "")
        dev = FakePluto.instances[-1]
        r = await be.transmit(TxFrame("text", "GW1TST", "4X5DEF", text="שלום", airtime_s=0.2))
        assert r.ok and r.evidence == "iq_sent"
        assert len(dev.tx_buffers) == 1 and dev.tx_buffers[0][1] == -30.0
        assert dev.tx_hardwaregain_chan0 == IDLE_ATTEN
    finally:
        await be.stop()


async def test_split_sdr_transmit_refused_when_tx_disabled(make_cfg, fake_adi):
    src = split_source("hello")
    be = SplitSdrBackend(split_cfg(make_cfg, tx_enabled=False, sub="s3"), rx_source_factory=lambda: src)
    await be.start()
    try:
        r = await be.transmit(TxFrame("text", "GW1TST", "4X5DEF", text="no", airtime_s=0.2))
        assert r.ok is False and "tx_enabled" in r.detail
        assert FakePluto.instances[-1].tx_buffers == []
    finally:
        await be.stop()


# ---- DM32 over the Phase 10 adapter, against virtual radios --------------------------------------------------------------
class Dm32Rig:
    def __init__(self, make_cfg, auto: bool, sub: str, report_channel: bool = True):
        from m17link.peer_sim import PeerTransport
        from m17link_gateway.simworld import SimWorld

        from m17link_vgw.core.gateway import Gateway
        from m17link_vgw.radio.dm32 import Dm32SerialBackend
        self.cfg = make_cfg(sub, radio={"backend": "dm32", "tx_enabled": True})
        # report_channel: firmware F1 (preview-next with GW_META); False = RC1, which does not report the channel
        self.world = SimWorld("GW1TST", ["4X1ABC", "4X5DEF"], seed=3, gateway_operator_auto=auto,
                              gateway_radio={"report_channel": report_channel})
        self.be = Dm32SerialBackend(self.cfg, transport_factory=lambda: PeerTransport(self.world.gateway_radio),
                                    describe="peer_sim", device_simulated=True)
        self.gw = Gateway(self.cfg, backend=self.be)
        self.states: list[str] = []
        self.gw.bus.listen(lambda ev: self.states.append(ev.data["state"])
                           if ev.type == "message.state" and "state" in ev.data else None)
        self._tick = None

    async def __aenter__(self):
        async def ticker():
            while True:
                self.world.tick()
                await asyncio.sleep(0.02)
        self._tick = asyncio.create_task(ticker())
        await self.gw.start()
        await wait_for(lambda: self.be.state == "connected", timeout=10, what="DM32 connected")
        return self

    async def __aexit__(self, *a):
        self._tick.cancel()
        await self.gw.stop()
        self.world.close()


async def test_dm32_armed_text_transmitted_then_acknowledged(make_cfg):
    async with Dm32Rig(make_cfg, auto=True, sub="d1") as r:
        gw = r.gw
        assert gw.scheduler.check().reason == "not_armed"
        caps = r.be.capabilities()
        assert caps.tx_packet and caps.device_arming and not caps.tx_voice and caps.channel_occupancy
        assert gw.arm_tx("test").allowed
        m = gw.messages.create("4X1ABC", "שלום", origin="web")
        done = await wait_for(lambda: (gw.messages.get(m["id"]) or {}).get("state") == "ACKNOWLEDGED"
                              and gw.messages.get(m["id"]), timeout=15, what="ACKNOWLEDGED")
        assert done["evidence"]["transmitted"] == "radio_reported"
        assert done["evidence"]["ack_from"] == "4X1ABC"
        assert done["evidence"]["simulated"] is True
        assert r.states[:3] == ["QUEUED", "TRANSMITTING", "TRANSMITTED"] and r.states[-1] == "ACKNOWLEDGED"
        rx = r.world.station("4X1ABC").log.received
        assert any(e.get("text") == "שלום" for e in rx)


async def test_dm32_waits_for_radio_operator(make_cfg):
    async with Dm32Rig(make_cfg, auto=False, sub="d2") as r:
        gw = r.gw
        assert gw.arm_tx("test").allowed                            # the gateway's own arming...
        m = gw.messages.create("4X1ABC", "needs the operator", origin="web")
        q = await wait_for(lambda: (gw.messages.get(m["id"]) or {}).get("error") == "waiting: device_not_ready"
                           and gw.messages.get(m["id"]), timeout=5, what="waiting: device_not_ready")
        assert q["state"] == "QUEUED" and q["attempts"] == 0
        await asyncio.sleep(1.5)
        assert gw.messages.get(m["id"])["state"] == "QUEUED"        # ...is not enough: the radio is never armed
        assert r.be.adapter.armed is False
        assert gw.scheduler.check().reason == "device_not_ready"
        r.world.confirm_gateway_tx()                                # the operator answers "Host TX?" on the keypad
        done = await wait_for(lambda: gw.messages.get(m["id"])["state"] in ("TRANSMITTED", "ACKNOWLEDGED")
                              and gw.messages.get(m["id"]), timeout=15, what="transmitted after confirmation")
        assert done["evidence"]["transmitted"] == "radio_reported"


async def test_dm32_receives_text(make_cfg):
    async with Dm32Rig(make_cfg, auto=True, sub="d3") as r:
        r.world.station("4X5DEF").send("GW1TST", "מה נשמע?")
        m = await wait_for(lambda: r.gw.messages.list(direction="in"), timeout=15, what="inbound text")
        assert (m[0]["station_id"], m[0]["text"], m[0]["state"]) == ("4X5DEF", "מה נשמע?", "RECEIVED")
        assert m[0]["simulated"] is True
