# SPDX-License-Identifier: MIT
"""Reliable messaging through the ACTUAL Gateway scheduler / TX gate / VoiceService (real m17link_dv engine), with every frame
modulated by the Gateway's real M17 modulator and decoded by the REAL SDR receiver (m17link_sdr ModemReceiver) on a SYNTHETIC
channel. SIMULATION: no radio, no RF, no Telegram.

What is real here: the Gateway services and queue, the TX gate, the VD encoding of the Gateway's frames (``radio.modem.vd_raw``),
the SDR decoder of those frames, the Gateway's receive adapter (``M17Demodulator``), the datavoice engine.
What is MOCKED until the SDR owner delivers R-SDR-1: the hand-over of a decoded VD receipt (type 6). The real SDR decoder rejects
type 6 today (see ``test_the_real_sdr_decoder_does_not_hand_over_receipts_yet``), so the peer's receipt is decoded with
``m17link.vdata`` and handed to the Gateway through the adapter's ``_ack`` exactly as the interface describes.
"""
from __future__ import annotations

import asyncio
import time

import numpy as np
import pytest
from vgw_fakes import wait_for

pytest.importorskip("m17link_sdr.modem_rx")

from m17link import vdata  # noqa: E402

from m17link_vgw.audio import Codec, speech_like_pcm, wav_bytes  # noqa: E402
from m17link_vgw.core.gateway import Gateway  # noqa: E402
from m17link_vgw.radio.base import RxFrame, TxResult  # noqa: E402
from m17link_vgw.radio.modem import M17Demodulator, M17Modulator, vd_raw  # noqa: E402
from m17link_vgw.radio.simulator import SimulatorBackend  # noqa: E402
from m17link_vgw.sim import text_crc  # noqa: E402

GW, PEER, OLD = "GW1TST", "4X1ABC", "4X5OLD"
RATE, OFF = 250_000.0, 50_000.0


class _Ack:                                    # what R-SDR-1 hands over for a decoded VD type 6
    def __init__(self, src, dst, acked_id, result):
        self.src, self.dst, self.acked_id, self.result = src, dst, acked_id, result
        self.t_wall, self.level_dbfs, self.above_floor_db, self.id = time.time(), -30.0, 20.0, f"ack{acked_id}"


class Peer:
    """A handheld that follows the contract (section 8): shows a text once per (sender, id, CRC), acknowledges every copy that
    asks for a receipt (0 first time, 1 for a repeat) after ``delay``, or is an old radio that never does."""

    def __init__(self, call, acks=True):
        self.call, self.acks, self.delay, self.drop = call, acks, 0.05, 0
        self.seen, self.shown, self.copies, self.receipts_from_gw = set(), [], 0, []


class AirBackend(SimulatorBackend):
    """The simulator's radio with a real air path for the Gateway's frames: modulate (real), decode with the real SDR receiver,
    hand the result to the peer model; the peer's receipts come back through the adapter."""

    def __init__(self, cfg):
        super().__init__(cfg)
        self.peers = {PEER: Peer(PEER), OLD: Peer(OLD, acks=False)}
        self.mod = M17Modulator(RATE, OFF)
        self.air: list = []
        self._ack_in = M17Demodulator(RATE, OFF, self._to_gateway, simulated=True)
        self._tasks: list[asyncio.Task] = []
        self.sdr_kind = "modem"

    def _to_gateway(self, f):
        self._tasks.append(asyncio.get_running_loop().create_task(self.deliver(f)))

    @staticmethod
    def decode_with_real_sdr(z):
        got = []
        dem = M17Demodulator(RATE, OFF, got.append, receiver="modem", simulated=True)
        pad = np.zeros(int(0.2 * RATE), np.complex64)
        from m17link_sdr import channel
        zz = channel.apply(np.concatenate([pad, z, pad]), RATE, channel.Impairments(cnr_db=25.0), seed=3, signal_power=0.09)
        for c in channel.chunks(zz, "variable", seed=3):
            dem.feed(c)
        dem.flush()
        return got

    async def transmit(self, frame) -> TxResult:
        if not self.world.connected or self.fail_next_tx:
            self.fail_next_tx = max(0, self.fail_next_tx - 1)
            return TxResult(False, time.time(), time.time(), 0.0, "simulated radio failure", simulated=True)
        t0 = time.time()
        prev = self.state
        self.set_state("tx")
        try:
            self.air.append(frame)
            if frame.kind == "text":
                z = self.mod.iq(self.mod.frame_baseband(frame))                      # the real encoding of the Gateway's frame
                heard = await asyncio.to_thread(self.decode_with_real_sdr, z)
                for h in heard:
                    self._peer_hears(h)
            elif frame.kind == "ack":
                self.mod.frame_baseband(frame)                                       # must encode
                self._peer_hears_receipt(frame)
            await asyncio.sleep(min(frame.airtime_s, 30.0) / self.cfg.simulation.time_scale)
        finally:
            self.set_state(prev if prev != "tx" else "connected")
        t1 = time.time()
        self.tx_log.append({"at": t1, "kind": frame.kind, "dst": frame.dst, "ref": frame.ref, "airtime_s": frame.airtime_s,
                            "text": frame.text})
        return TxResult(True, t0, t1, frame.airtime_s, "air path (real modulator + real SDR decode)", simulated=True,
                        evidence="simulated")

    # ---- the peer model ---------------------------------------------------------------------------------------
    def _peer_hears(self, h: RxFrame):
        p = self.peers.get(h.dst)
        if p is None:
            return
        p.copies += 1
        key = (h.src, h.vd_id, text_crc(h.text or ""))
        if h.vd_id is None:                                       # a plain SMS: shown, never acknowledged
            p.shown.append(h.text)
            return
        dup = key in p.seen
        if not dup:
            p.seen.add(key)
            p.shown.append(h.text)
        if not (h.ackreq and p.acks):
            return
        if p.drop > 0:
            p.drop -= 1
            return
        self._tasks.append(asyncio.get_running_loop().create_task(self._peer_receipt(p, h, 1 if dup else 0)))

    async def _peer_receipt(self, p, h, result, extra_copies=0):
        await asyncio.sleep(p.delay)
        for _ in range(1 + extra_copies):
            self.send_receipt(p.call, h.vd_id, result)

    def send_receipt(self, from_call, acked_id, result, dst=GW):
        """The peer's receipt: encoded as the contract's VD type 6, decoded back with vdata, handed over as R-SDR-1 does."""
        from m17link.bearer import encode_callsign
        raw = vdata.Message.ack(acked_id, result, id=(acked_id ^ 0x8000) or 1, dst=encode_callsign(dst)).encode()
        m = vdata.decode(raw)
        assert m.type == vdata.ACK and m.body[:2] == acked_id.to_bytes(2, "big")
        self._ack_in._ack(_Ack(from_call, dst, int.from_bytes(m.body[:2], "big"), m.body[2]))

    def _peer_hears_receipt(self, frame):
        raw = vd_raw(frame)
        m = vdata.decode(raw)
        p = self.peers.get(frame.dst)
        if p is not None and m.type == vdata.ACK:
            p.receipts_from_gw.append((int.from_bytes(m.body[:2], "big"), m.body[2]))

    # ---- inbound texts from a peer (through the real SDR decoder) ------------------------------------------------
    async def peer_sends(self, src, text, vd_id, *, ackreq=True, dst=GW):
        from m17link.bearer import encode_callsign
        raw = vdata.Message.text(text, id=vd_id, dst=encode_callsign(dst), ack=ackreq).encode()
        z = self.mod.iq(self.mod.vd_baseband(src, dst, raw))
        for h in await asyncio.to_thread(self.decode_with_real_sdr, z):
            await self.deliver(h)


def cfg_for(make_cfg, sub="air", *, reliable=None, **extra):
    return make_cfg(sub, messaging={"reliable": {"enabled": True} | (reliable or {}), "retry_backoff_s": 1.0},
                    voice={"engine": "dv"} if "voice" not in extra else extra.pop("voice"),
                    simulation={"time_scale": 100.0, "message_interval_s": 1e6, "position_interval_s": 1e6,
                                "stations": [{"callsign": PEER}, {"callsign": OLD, "acks": False}]},
                    radio={"min_tx_gap_s": 0.1, "channel_clear_timeout_s": 0.3}, **extra)


@pytest.fixture
async def air(make_cfg):
    cfg = cfg_for(make_cfg)
    be = AirBackend(cfg)
    be.auto_traffic = False
    gw = Gateway(cfg, backend=be)
    gw.reliable.window_s = lambda tx: 0.4 * max(1, tx)                       # short windows for the test (config floor is 2 s)
    await gw.start()
    gw.reliable.caps.set(PEER, "yes", "operator")
    try:
        yield gw, be
    finally:
        await gw.stop()
        for t in be._tasks:
            t.cancel()


def msg(gw, mid):
    return gw.messages.get(mid)


def post(gw, text="Meet at 6", to=PEER):
    return gw.messages.create(to, text, origin="web")["id"]


def texts(be, to=PEER):
    return [f for f in be.air if f.kind == "text" and f.dst == to]


async def until(gw, mid, state, timeout=15):
    await wait_for(lambda: msg(gw, mid)["state"] == state, timeout=timeout, what=f"{state} (is {msg(gw, mid)['state']})")


# ---- the interface against the real SDR ---------------------------------------------------------------------------
async def test_the_gateways_vd_text_is_decoded_by_the_real_sdr_with_id_and_ackreq(air):
    gw, be = air
    mid = post(gw)
    await until(gw, mid, "ACKNOWLEDGED")
    f = texts(be)[0]
    heard = be.decode_with_real_sdr(be.mod.iq(be.mod.frame_baseband(f)))                 # again, to inspect it
    assert [(h.src, h.dst, h.text, h.vd_id, h.ackreq) for h in heard] == [(GW, PEER, "Meet at 6", f.vd_id, True)]


def test_the_real_sdr_decoder_does_not_hand_over_receipts_yet():
    """R-SDR-1 is open: the SDR's ModemReceiver rejects VD type 6 and has no ``on_ack``. When that changes this test fails on
    purpose: replace the mocked hand-over in ``AirBackend.send_receipt`` by the real one and delete this test."""
    import inspect

    from m17link_sdr.modem_rx import ModemReceiver
    supported = "on_ack" in inspect.signature(ModemReceiver).parameters
    if supported:
        pytest.fail("m17link_sdr now has ModemReceiver(on_ack=...): wire the real hand-over (R-SDR-1 is answered)")
    be_frame = type("F", (), dict(kind="ack", vd_id=77, dst=PEER, src=GW, payload=bytes([0]), text=None, ackreq=False))()
    mod = M17Modulator(RATE, OFF)
    rx_got = AirBackend.decode_with_real_sdr(mod.iq(mod.frame_baseband(be_frame)))
    assert rx_got == []                                                                 # nothing is handed over today


# ---- ACK timing and loss ----------------------------------------------------------------------------------------------
async def test_ack_before_the_timeout_one_transmission(air):
    gw, be = air
    mid = post(gw)
    await until(gw, mid, "ACKNOWLEDGED")
    assert len(texts(be)) == 1 and msg(gw, mid)["evidence"]["ack_after_transmissions"] == 1
    assert be.peers[PEER].shown == ["Meet at 6"]


async def test_ack_after_the_timeout_one_repeat_then_the_late_ack_wins(air):
    gw, be = air
    be.peers[PEER].delay = 1.6                                      # slower than the 0.4 s window (the pump ticks every 1 s)
    mid = post(gw)
    await until(gw, mid, "ACKNOWLEDGED", timeout=20)
    assert len(texts(be)) in (2, 3) and len({f.vd_id for f in texts(be)}) == 1
    assert be.peers[PEER].shown == ["Meet at 6"]                    # the repeats were suppressed on the peer
    n = len(texts(be))
    await asyncio.sleep(2.0)
    assert len(texts(be)) == n                                       # nothing more after the receipt


async def test_lost_ack_is_repeated_and_acknowledged_as_duplicate(air):
    gw, be = air
    be.peers[PEER].drop = 1
    mid = post(gw)
    await until(gw, mid, "ACKNOWLEDGED", timeout=20)
    ev = msg(gw, mid)["evidence"]
    assert len(texts(be)) == 2 and ev["ack_result"] == 1 and be.peers[PEER].shown == ["Meet at 6"]


async def test_duplicate_ack_is_ignored(air):
    gw, be = air
    mid = post(gw)
    await until(gw, mid, "ACKNOWLEDGED")
    wid = msg(gw, mid)["evidence"]["reliable"]["wire_id"]
    before = gw.reliable.counters["ack_ignored"]
    be.send_receipt(PEER, wid, 0)
    be.send_receipt(PEER, wid, 1)
    await wait_for(lambda: gw.reliable.counters["ack_ignored"] == before + 2, what="duplicates ignored")
    assert msg(gw, mid)["state"] == "ACKNOWLEDGED" and gw.reliable.counters["receipts"] == 1


async def test_an_ack_from_the_wrong_station_or_for_the_wrong_id_never_delivers(air):
    gw, be = air
    be.peers[PEER].acks = False
    mid = post(gw)
    await wait_for(lambda: len(texts(be)) == 1, what="first transmission")
    wid = msg(gw, mid)["evidence"]["reliable"]["wire_id"]
    be.send_receipt(OLD, wid, 0)
    be.send_receipt(PEER, (wid % 65535) + 1, 0)
    be.send_receipt(PEER, wid, 0, dst="OTHER-1")
    await asyncio.sleep(0.5)
    assert msg(gw, mid)["state"] != "ACKNOWLEDGED"
    await wait_for(lambda: msg(gw, mid)["evidence"].get("delivery") == "receipt_missing", timeout=20, what="receipt_missing")
    assert msg(gw, mid)["state"] == "TRANSMITTED"                    # never "delivered" without the real matching receipt


# ---- duplicate message to the gateway ----------------------------------------------------------------------------------
async def test_duplicate_message_is_shown_once_and_acknowledged_twice_through_the_tx_gate(air):
    gw, be = air
    shown = []
    gw.messages.inbound_hooks.append(lambda m: shown.append(m["text"]) if m["text"] == "hi gateway" else None)
    await be.peer_sends(PEER, "hi gateway", 4242)
    await wait_for(lambda: len(be.peers[PEER].receipts_from_gw) == 1, what="first receipt")
    await be.peer_sends(PEER, "hi gateway", 4242)
    await wait_for(lambda: len(be.peers[PEER].receipts_from_gw) == 2, what="second receipt")
    assert be.peers[PEER].receipts_from_gw == [(4242, 0), (4242, 1)] and shown == ["hi gateway"]


# ---- busy / unknown channel -------------------------------------------------------------------------------------------
@pytest.mark.parametrize("fault", ["unknown", "busy"])
async def test_busy_or_unknown_channel_holds_the_first_transmission_and_the_receipt(air, fault):
    gw, be = air
    be.channel_fault = fault
    mid = post(gw)
    await be.peer_sends(PEER, "while busy", 11)
    await asyncio.sleep(1.5)
    assert texts(be) == [] and [f for f in be.air if f.kind == "ack"] == []              # G1: nothing keys
    assert msg(gw, mid)["state"] in ("QUEUED", "TRANSMITTING")
    be.channel_fault = ""
    await until(gw, mid, "ACKNOWLEDGED", timeout=20)
    await wait_for(lambda: len(be.peers[PEER].receipts_from_gw) == 1, timeout=15, what="the receipt after the channel cleared")


async def test_a_repeat_waits_for_an_unknown_channel_and_a_receipt_withdraws_it(air):
    gw, be = air
    be.peers[PEER].drop = 99
    mid = post(gw)
    await wait_for(lambda: (msg(gw, mid)["evidence"].get("reliable") or {}).get("tx") == 1, what="first tx")
    be.channel_fault = "unknown"
    await wait_for(lambda: msg(gw, mid)["state"] == "QUEUED", timeout=10, what="repeat queued")
    await asyncio.sleep(1.0)
    assert len(texts(be)) == 1
    be.send_receipt(PEER, msg(gw, mid)["evidence"]["reliable"]["wire_id"], 0)
    await until(gw, mid, "ACKNOWLEDGED")
    be.channel_fault = ""
    await asyncio.sleep(1.0)
    assert len(texts(be)) == 1


# ---- restart ---------------------------------------------------------------------------------------------------------------
async def test_restart_with_a_pending_delivery_never_repeats(air):
    gw, be = air
    be.peers[PEER].drop = 99
    mid = post(gw)
    await wait_for(lambda: (msg(gw, mid)["evidence"].get("reliable") or {}).get("awaiting"), what="awaiting")
    gw.messages.recover()
    assert msg(gw, mid)["evidence"]["delivery"] == "receipt_unknown"
    await asyncio.sleep(1.5)
    assert len(texts(be)) == 1 and msg(gw, mid)["state"] == "TRANSMITTED"
    # a late receipt after the restart still counts, it is real evidence
    be.send_receipt(PEER, msg(gw, mid)["evidence"]["reliable"]["wire_id"], 0)
    await until(gw, mid, "ACKNOWLEDGED")


# ---- voice while an ACK is pending, GPS ------------------------------------------------------------------------------------------
@pytest.mark.skipif(not Codec().available, reason="Codec 2 library not available")
async def test_voice_while_a_receipt_is_pending_is_serialised_and_does_not_break_the_exchange(air):
    gw, be = air
    be.peers[PEER].delay = 0.8
    mid = post(gw)
    await wait_for(lambda: len(texts(be)) >= 1, what="first tx")
    v = gw.voice.create(PEER, wav_bytes(speech_like_pcm(2.0, seed=2)), origin="telegram")
    await until(gw, mid, "ACKNOWLEDGED", timeout=25)
    await wait_for(lambda: (gw.voice.get(v["id"]) or {}).get("state") == "TRANSMITTED", timeout=20, what="voice transmitted")
    kinds = [f.kind for f in be.air]
    assert kinds.count("voice") == 1 and be.air[kinds.index("voice")].voice_frames
    # one transmission at a time: the air log is a sequence, and the repeats (if any) carry the same id
    assert len({f.vd_id for f in texts(be)}) == 1


async def test_incoming_gps_reports_while_messages_are_pending_do_not_touch_delivery(air):
    gw, be = air
    be.peers[PEER].delay = 0.7
    mid = post(gw)
    await wait_for(lambda: len(texts(be)) >= 1, what="first tx")
    for i in range(5):                                  # the gateway itself sends no position over RF; positions only arrive
        await be.deliver(RxFrame("location", PEER, location={"lat": 31.9 + i * 1e-4, "lon": 35.0, "protocol": "m17-vd-location-v1",
                                                             "kind": "vd_packet"}, simulated=True, raw_id=f"loc{i}"))
    await until(gw, mid, "ACKNOWLEDGED", timeout=20)
    assert [f.kind for f in be.air].count("location") == 0 and gw.location.all_current()


# ---- legacy and unsupported -----------------------------------------------------------------------------------------------------------
async def test_legacy_radio_probe_is_one_transmission_and_the_text_is_still_shown(air):
    gw, be = air
    mid = post(gw, "to the old radio", to=OLD)
    await wait_for(lambda: msg(gw, mid)["evidence"].get("delivery") == "receipt_missing", timeout=15, what="receipt_missing")
    assert len(texts(be, OLD)) == 1 and be.peers[OLD].shown == ["to the old radio"] and msg(gw, mid)["state"] == "TRANSMITTED"


async def test_a_physical_backend_without_the_interfaces_falls_back_to_plain_sms(make_cfg, monkeypatch):
    """Pluto (fake IIO device, SIMULATION) with reliable messaging on: not allowed / no receiver hand-over -> plain SMS, labelled
    "unsupported", never reported as delivered. Also: allowed but the real SDR cannot hand over receipts -> still plain."""
    import sys

    from vgw_fakes import fake_adi_module

    from m17link_vgw.radio.pluto import PlutoBackend
    monkeypatch.setitem(sys.modules, "adi", fake_adi_module())
    for allow, why in ((False, "allow_physical"), (True, "R-SDR-1")):
        cfg = make_cfg(f"phys{allow}", radio={"backend": "pluto", "tx_enabled": True,
                                              "pluto": {"sample_rate": 1_000_000, "lo_offset_hz": 100_000, "tx_attenuation_db": -30.0}},
                       messaging={"reliable": {"enabled": True, "allow_physical": allow}})
        be = PlutoBackend(cfg)
        await be.start()
        try:
            await wait_for(lambda: be.state == "connected", what="Pluto connected")
            cap = be.capabilities()
            assert cap.reliable_owner == "none" and why in cap.reliable_reason
            gw = Gateway(cfg, backend=be)
            p = gw.reliable.plan(PEER, "hi")
            assert p.mode == "plain_sms"
            gw.db.close()
        finally:
            await be.stop()
