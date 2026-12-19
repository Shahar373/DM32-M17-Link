# SPDX-License-Identifier: MIT
"""[REAL Gateway code, PR #23 ``m17link_vgw`` at 32a04ce, read only] Round 6: the Gateway's own ``M17Demodulator`` wrapper on the
merged SDR receiver, firmware-generated packets (HOST SIMULATION of the firmware logic) as synthetic IQ, voice loss in the real
VoiceService record. Mandatory with ``M17LINK_REQUIRE_REAL=1`` (a missing Gateway tree FAILS, never skips). SYNTHETIC IQ; no hardware,
no RF, no Telegram."""
import asyncio
import json
import pathlib

import numpy as np
import pytest

from .test_gateway_vgw_real import (GW, OFF, RATE, ST, Gateway, SignalReport, _feed, _gw_demod, burst, cfg, spy, until)  # noqa: F401
from m17link_sdr import channel, modem_tx, voice  # noqa: E402

VEC = json.loads((pathlib.Path(__file__).parents[1] / "firmware_vectors" / "firmware_reliable_vectors.json").read_text())


def fw_air(p, src=None, dst=None):
    """One firmware packet -> IQ via the SDR transmitter's raw packet path (the firmware text has no VD DST: the LSF addresses it).
    ``src``/``dst`` re-address the LSF to the Gateway's callsign when the real Gateway must act on it; the VD bytes are untouched."""
    from m17link import core
    return modem_tx.M17Transmitter(RATE, OFF).packet(src or core.addr_decode(p["src"])[0], dst or core.addr_decode(p["dst"])[0],
                                                     bytes([p["ptype"]]) + bytes.fromhex(p["hex"])).iq


def test_wrapper_option_vd_repeats_report_is_active_and_default_is_suppress():
    dem, _ = _gw_demod("report")
    assert dem.vd_repeats_requested == "report" and dem.vd_repeats_active == "report" and dem.ack_rx_supported
    dem0, _ = _gw_demod()
    assert dem0.vd_repeats_active == "suppress"


@pytest.mark.parametrize("result", [0, 1, 2])
def test_ack_results_0_1_2_reach_the_gateway_frame_through_the_wrapper(result):
    dem, got = _gw_demod()
    _feed(dem, [burst(ST, GW, "ack", acked=0x4242, result=result)])
    (a,) = [f for f in got if f.kind == "ack"]
    assert (a.ack_for, a.ack_result, a.src, a.dst) == (0x4242, result, ST, GW) and isinstance(a.signal, SignalReport)
    assert isinstance(a.vd_id, int) and isinstance(a.text_crc, int)


@pytest.mark.parametrize("result,state_ok", [(0, True), (1, True), (2, False)])
def test_gateway_reaction_to_each_ack_result(tmp_path, result, state_ok):
    """The real Gateway sender role: ok and duplicate acknowledge the message; a rejected receipt (2) must NOT mark it delivered."""
    async def go():
        gw = Gateway(cfg(tmp_path, simulation={"time_scale": 100.0, "message_interval_s": 1e6, "position_interval_s": 1e6,
                                               "ack_probability": 0.0, "stations": [{"callsign": ST, "acks": False}]}))
        await gw.start()
        try:
            frames = spy(gw)
            gw.reliable.caps.set(ST, "yes", "operator")
            mid = gw.messages.create(ST, "ack me", origin="web")["id"]
            await until(lambda: any(x.kind == "text" and x.ackreq for x in frames))
            wid = next(x for x in frames if x.kind == "text").vd_id
            dem, got = _gw_demod()
            _feed(dem, [burst(ST, GW, "ack", acked=wid, result=result)])
            await gw._dispatch(next(f for f in got if f.kind == "ack"))
            await asyncio.sleep(0.5)
            return gw.messages.get(mid)["state"]
        finally:
            await gw.stop()
    st = asyncio.run(go())
    assert (st == "ACKNOWLEDGED") == state_ok, st


def test_text_crc_and_vd_dst_are_preserved_by_the_wrapper():
    dem, got = _gw_demod("report")
    _feed(dem, [burst(ST, GW, "text", text="crc check", wire_id=0x0A0B)])
    (t,) = [f for f in got if f.kind == "text"]
    wire = modem_tx.vd_text_wire("crc check", 0x0A0B, dst=GW, ackreq=True)
    assert t.text_crc == int.from_bytes(wire[-2:], "big") and t.dst == GW and t.vd_id == 0x0A0B


@pytest.mark.parametrize("scenario", ["delivery", "lost_ack_then_duplicate_ack", "utf8", "gateway_form_text_to_firmware"])
def test_firmware_generated_packets_through_the_gateway_wrapper(scenario):
    pk = [p for p in VEC["packets"] if p["scenario"] == scenario]
    dem, got = _gw_demod("report")
    _feed(dem, [fw_air(p) for p in pk])
    texts = [f for f in got if f.kind == "text"]
    acks = [f for f in got if f.kind == "ack"]
    assert len(texts) == sum(p["event"] in ("text", "text_retry") for p in pk)
    assert len(acks) == sum(p["event"] == "ack" for p in pk)
    for f, p in zip(texts, [p for p in pk if p["event"] in ("text", "text_retry")]):
        raw = bytes.fromhex(p["hex"])
        assert f.text.encode() == raw[6:-2] and f.text_crc == int.from_bytes(raw[-2:], "big") and f.ackreq is True
    for f, p in zip(acks, [p for p in pk if p["event"] == "ack"]):
        raw = bytes.fromhex(p["hex"])
        assert (f.ack_for, f.ack_result) == (int.from_bytes(raw[-5:-3], "big"), raw[-3])


def test_firmware_retry_and_duplicate_receipts_through_the_wrapper_and_the_real_gateway(tmp_path):
    """Radio-owned receiver: a text retry is delivered as a repeat (report mode) and the real Gateway acknowledges it again with
    result 1 (the radio would do the same); the duplicate receipts from the radio are results 0 then 1 for the same id."""
    sc = [p for p in VEC["packets"] if p["scenario"] == "lost_ack_then_duplicate_ack"]
    texts = [p for p in sc if p["event"] in ("text", "text_retry")]
    dem, got = _gw_demod("report")
    _feed(dem, [fw_air(p, ST, GW) for p in texts])
    ft = [f for f in got if f.kind == "text"]
    assert [bool(f.vd_repeat) for f in ft] == [False, True] and ft[0].text_crc == ft[1].text_crc

    async def go():
        gw = Gateway(cfg(tmp_path))
        await gw.start()
        try:
            frames = spy(gw)
            for i, f in enumerate(ft):
                await gw._dispatch(f)
                await until(lambda: sum(x.kind == "ack" for x in frames) == i + 1)
            await asyncio.sleep(0.2)
            return [x.payload[0] for x in frames if x.kind == "ack"]
        finally:
            await gw.stop()
    assert asyncio.run(go()) == [0, 1]
    dem2, got2 = _gw_demod("report")
    _feed(dem2, [fw_air(p) for p in sc if p["event"] == "ack"])
    assert [(f.ack_for, f.ack_result) for f in got2 if f.kind == "ack"] == [(1, 0), (1, 1)]


def test_host_owned_radio_retries_are_seen_as_repeats_and_the_gateway_is_the_only_acknowledger(tmp_path):
    """PR #45/#46 ownership: a radio with a gateway-role host attached airs no receipt. The sender radio's retries reach the
    Gateway as repeats of one id; the Gateway (host) is the sole acknowledger, the SDR layer sends nothing."""
    sc = [p for p in VEC["packets"] if p["scenario"] == "host_owned_radio_text"]
    dem, got = _gw_demod("report")
    _feed(dem, [fw_air(p, ST, GW) for p in sc])
    ft = [f for f in got if f.kind == "text"]
    assert len(ft) == 3 and [bool(f.vd_repeat) for f in ft] == [False, True, True] and not [f for f in got if f.kind == "ack"]

    async def go():
        gw = Gateway(cfg(tmp_path))
        await gw.start()
        try:
            frames = spy(gw)
            for i, f in enumerate(ft):
                await gw._dispatch(f)
                await until(lambda: sum(x.kind == "ack" for x in frames) == i + 1)
            await asyncio.sleep(0.2)
            return [x.payload[0] for x in frames if x.kind == "ack"]
        finally:
            await gw.stop()
    assert asyncio.run(go()) == [0, 1, 1]


def test_signal_metadata_is_present_on_text_ack_and_voice_frames_but_not_confused_with_get_device():
    dem, got = _gw_demod()
    _feed(dem, [burst(ST, GW, "text", text="sig", wire_id=0x3131), burst(ST, GW, "ack", acked=0x3131)], cnr=22.0)
    for f in got:
        s = f.signal
        assert isinstance(s, SignalReport) and s.snr_db is not None and s.rssi_dbm is None or s.level_dbfs is not None
        d = s.to_dict()
        assert "level_dbfs" in d and "snr_db" in d


def _voice_record(tmp_path, drops=(), nfr=75, seed=2, cut_tail=False, cut_head=0.0):
    from m17link_vgw.radio.modem import M17Demodulator
    codec = bytes((i * 7 + 3) & 255 for i in range(nfr * 16))
    z, n = voice.stream_iq(codec, 3200, src=ST, dst=GW, rate=RATE, offset_hz=OFF)
    z = z[int(cut_head * RATE): len(z) - (int(0.5 * RATE) if cut_tail else 0)]
    pad = np.zeros(int(0.3 * RATE), np.complex64)
    y = channel.apply(np.concatenate([pad, z, pad]), RATE, channel.Impairments(cnr_db=25.0, dropouts=list(drops)), seed=seed,
                      signal_power=0.09)
    got = []
    dem = M17Demodulator(RATE, OFF, got.append, receiver="modem", simulated=True)
    for c in channel.chunks(y, "variable", seed=seed):
        dem.feed(c)
    dem.flush()
    gw = Gateway(cfg(tmp_path, voice={"engine": "dv", "codec_mode": 3200}))
    return gw, got, n


def test_voice_loss_reaches_the_gateway_record_and_what_it_omits(tmp_path):
    """FINDING (32a04ce): the whole receiver stats dict is kept in ``evidence.receiver`` (so ``frames_lead_missing``, ``tail_unknown``,
    ``frames_lost_min`` ARE in the stored record); ``evidence.engine.stats.lost`` counts interior ``frames_missing`` only and its ``rx``
    summary omits the head/tail fields. A call with a lost head and no EOS therefore shows ``lost`` too low unless the reader uses
    ``evidence.receiver``."""
    gw, got, n = _voice_record(tmp_path, drops=[(1.0, 0.12)], cut_tail=True, cut_head=0.2)
    try:
        (f,) = [x for x in got if x.kind == "voice"]
        assert f.voice_rx["tail_unknown"] is True and f.voice_rx["frames_lead_missing"] >= 4
        rec = gw.voice.inbound(f)
        ev = rec["evidence"] if isinstance(rec["evidence"], dict) else json.loads(rec["evidence"])
        rx = ev["receiver"]
        assert rx["tail_unknown"] is True and rx["frames_lead_missing"] >= 4 and rx["frames_lost_min"] >= rx["frames_missing"]
        stats = ev["engine"]["stats"]
        assert stats["lost"] == rx["frames_missing"] < rx["frames_lost_min"]                       # head loss not in ``lost``
        assert "tail_unknown" not in stats["rx"] and "frames_lead_missing" not in stats["rx"]       # summary omits them
    finally:
        gw.db.close()


def test_g6_the_gateway_record_of_an_inflated_stream_is_bounded_now(tmp_path):
    """PR #44 G-6 through the real Gateway VoiceService: a 60 ms dropout in a 3 s call no longer yields a record longer than the call."""
    for seed in range(1, 7):
        gw, got, n = _voice_record(tmp_path / str(seed), drops=[(0.5 + 0.3 * seed, 0.06)], seed=seed)
        try:
            for f in (x for x in got if x.kind == "voice"):
                rec = gw.voice.inbound(f)
                assert rec["duration_s"] <= 0.040 * n + 0.5, (seed, rec["duration_s"])
        finally:
            gw.db.close()
