# SPDX-License-Identifier: MIT
"""[REAL Gateway code, PR #23 ``m17link_vgw``, read only] SDR air path <-> the Gateway's real reliable-messaging roles.

The Gateway checkout is NOT part of this tree (PR #23 is not on develop). Point ``M17LINK_VGW_DIR`` at the ``gateway/`` folder
of a checkout of ``feature/gateway`` (an isolated, read-only worktree); without it every test here is SKIPPED, loudly, and
nothing is substituted. What runs for real: ``m17link_vgw.core.gateway.Gateway`` on its simulator backend (message store,
duplicate key, capability negotiation, ``AckResponder``, ``acknowledged_wire``, the TX scheduler and its gate), the real
``RxFrame``/``TxFrame``. What is the SDR side: IQ synthesis, the channel, ``ModemSession`` events, ``to_rx_frame_kwargs``
(the mapping under test) and ``modem_tx.vd_text_wire``/``vd_ack_wire`` (the transmit interface under test).
SYNTHETIC IQ; no hardware, no RF, no Telegram."""
import asyncio
import os
import sys
import time

import numpy as np
import pytest

VGW = os.environ.get("M17LINK_VGW_DIR", "")
if not VGW or not os.path.isdir(os.path.join(VGW, "vgw", "m17link_vgw")):
    pytest.skip("M17LINK_VGW_DIR (a gateway/ folder of feature/gateway) is not set: real-Gateway tests skipped",
                allow_module_level=True)
sys.path.append(os.path.join(VGW, "vgw"))
sys.path.append(os.path.join(VGW, "tests", "fixtures"))
pytest.importorskip("m17link.core")

from m17link_vgw.config import load  # noqa: E402
from m17link_vgw.core.gateway import Gateway  # noqa: E402
from m17link_vgw.radio.base import RxFrame, SignalReport  # noqa: E402

from m17link_sdr import channel, modem, modem_tx  # noqa: E402

RATE, OFF = 250_000.0, 50_000.0
GW, ST = "GW1TST", "4X1ABC"


def cfg(tmp, **extra):
    base = {"gateway": {"data_dir": str(tmp), "callsign": GW, "latitude": 31.9, "longitude": 35.0},
            "radio": {"min_tx_gap_s": 0.1}, "simulation": {"time_scale": 100.0, "message_interval_s": 1e6,
                                                           "position_interval_s": 1e6,
                                                           "stations": [{"callsign": ST, "acks": False}]},
            "messaging": {"reliable": {"enabled": True}, "retry_backoff_s": 1.0}, "telegram": {"enabled": False}}
    return load(None, base | extra)


def hear(parts, cnr=30.0, seed=1):
    """IQ bursts -> ModemSession events -> RxFrame (real dataclass) list."""
    pad = np.zeros(int(0.2 * RATE), np.complex64)
    z = channel.apply(np.concatenate([pad] + [x for p in parts for x in (p, pad)]), RATE,
                      channel.Impairments(cnr_db=cnr), seed=seed, signal_power=0.09)
    evs = []
    s = modem.ModemSession(RATE, OFF, evs.append, label="SYNTHETIC", vd_repeats="report")
    for c in channel.chunks(z, "variable", seed=seed):
        s.feed(c)
    s.close()
    out = []
    for e in evs:
        kw = modem.to_rx_frame_kwargs(e)
        if kw:
            kw["signal"] = SignalReport(**{k: v for k, v in kw["signal"].items() if k in SignalReport.__dataclass_fields__})
            out.append((e, RxFrame(**kw)))
    return out


def burst(src, dst, kind, **kw):
    tx = modem_tx.M17Transmitter(RATE, OFF)
    return (tx.vd_text(src, dst, kw["text"], kw["wire_id"], ackreq=kw.get("ackreq", True)) if kind == "text"
            else tx.vd_ack(src, dst, kw["acked"], kw.get("result", 0), wire_id=kw.get("wire_id"))).iq


async def until(cond, timeout=10.0):
    end = time.monotonic() + timeout
    while not cond():
        if time.monotonic() > end:
            raise AssertionError("timed out")
        await asyncio.sleep(0.02)


def spy(gw):
    frames = []
    orig = gw.backend.transmit

    async def tx(frame):
        frames.append(frame)
        return await orig(frame)
    gw.backend.transmit = tx
    return frames


def test_rxframe_accepts_every_field_the_sdr_mapping_produces():
    evs = hear([burst(ST, GW, "text", text="hi", wire_id=0x1111), burst(ST, GW, "ack", acked=0x2222, result=1)])
    kinds = [f.kind for _, f in evs]
    assert kinds == ["text", "ack"]
    t, a = evs[0][1], evs[1][1]
    assert (t.vd_id, t.ackreq, t.dst) == (0x1111, True, GW) and t.text_crc == evs[0][0]["vd_crc"]
    assert (a.ack_for, a.ack_result, a.src, a.dst) == (0x2222, 1, ST, GW)


def test_receiver_role_acknowledges_an_sdr_decoded_text_and_the_ack_decodes_back(tmp_path):
    async def go():
        gw = Gateway(cfg(tmp_path))
        await gw.start()
        try:
            frames = spy(gw)
            heard = hear([burst(ST, GW, "text", text="שלום שער", wire_id=0x4242)])
            (ev, f), = heard
            assert ev["type"] == "packet" and f.ackreq
            await gw._dispatch(f)
            m = [x for x in gw.messages.list() if x["direction"] == "in"] if hasattr(gw.messages, "list") else None
            await until(lambda: any(x.kind == "ack" for x in frames))
            ack = next(x for x in frames if x.kind == "ack")
            assert ack.dst == ST and ack.vd_id == 0x4242 and ack.payload == bytes([0])
            # the Gateway's TxFrame goes through the SDR transmit interface and back through the receiver
            back = hear([modem_tx.M17Transmitter(RATE, OFF).vd_ack(ack.src, ack.dst, ack.vd_id, ack.payload[0]).iq])
            (e2, f2), = back
            assert e2["type"] == "ack" and (e2["acked_id"], e2["result"], e2["src"]) == (0x4242, 0, GW)
            return m
        finally:
            await gw.stop()
    asyncio.run(go())


def test_a_repeated_text_is_shown_once_and_acknowledged_again(tmp_path):
    async def go():
        gw = Gateway(cfg(tmp_path))
        await gw.start()
        try:
            frames = spy(gw)
            t = burst(ST, GW, "text", text="again", wire_id=0x4343)
            heard = hear([t, t])                                      # report mode: the copy reaches the Gateway
            assert [f.kind for _, f in heard] == ["text", "text"] and heard[1][0]["vd_repeat"] is True
            await gw._dispatch(heard[0][1])
            await until(lambda: sum(x.kind == "ack" for x in frames) == 1)
            await gw._dispatch(heard[1][1])
            await until(lambda: sum(x.kind == "ack" for x in frames) == 2)
            results = [x.payload[0] for x in frames if x.kind == "ack"]
            assert results == [0, 1]                                  # ok, then duplicate
            shown = gw.messages.db.all("SELECT id FROM messages WHERE direction='in' AND text='again'")
            assert len(shown) == 1 and gw.messages.counters["duplicates"] == 1      # (the simulator's own station also chats)
        finally:
            await gw.stop()
    asyncio.run(go())


def test_sender_role_text_bytes_survive_the_sdr_and_a_late_and_duplicate_ack_are_handled_at_the_interface(tmp_path):
    async def go():
        gw = Gateway(cfg(tmp_path, simulation={"time_scale": 100.0, "message_interval_s": 1e6, "position_interval_s": 1e6,
                                               "ack_probability": 0.0, "stations": [{"callsign": ST, "acks": False}]}))
        await gw.start()
        try:
            frames = spy(gw)
            gw.reliable.caps.set(ST, "yes", "operator")
            gw.reliable.window_s = lambda tx: 0.3 * max(1, tx)
            mid = gw.messages.create(ST, "Meet at 6", origin="web")["id"]
            await until(lambda: any(x.kind == "text" and x.ackreq for x in frames))
            tx0 = next(x for x in frames if x.kind == "text" and x.ackreq)
            # the Gateway's frame -> SDR transmit interface -> air -> SDR receiver: same id, ACKREQ, DST, text, CRC
            wire = modem_tx.vd_text_wire(tx0.text, tx0.vd_id, dst=tx0.dst, ackreq=True)
            heard = hear([modem_tx.M17Transmitter(RATE, OFF).vd_text(tx0.src, tx0.dst, tx0.text, tx0.vd_id).iq])
            (ev, f), = heard
            assert ev["payload_hex"] == wire.hex() and (f.vd_id, f.text, f.ackreq) == (tx0.vd_id, "Meet at 6", True)
            # no ACK yet: the Gateway (sole retry owner) repeats the SAME bytes; the SDR layer sent nothing by itself
            await until(lambda: sum(1 for x in frames if x.kind == "text") >= 2)
            reps = [x for x in frames if x.kind == "text"]
            assert reps[1].vd_id == reps[0].vd_id and reps[1].text == reps[0].text and reps[1].attempt == 2
            # a (late) ACK decoded by the SDR layer reaches acknowledged_wire through _dispatch
            ack_iq = modem_tx.M17Transmitter(RATE, OFF).vd_ack(ST, GW, tx0.vd_id, 0).iq
            (e1, a1), (e2, a2) = hear([ack_iq, ack_iq])
            assert e2["duplicate"] is True
            await gw._dispatch(a1)
            await until(lambda: gw.messages.get(mid)["state"] == "ACKNOWLEDGED")
            n_tx = sum(1 for x in frames if x.kind == "text")
            await gw._dispatch(a2)                                     # the duplicate ACK: harmless, ignored, no new TX
            await asyncio.sleep(0.5)
            assert gw.messages.get(mid)["state"] == "ACKNOWLEDGED" and sum(1 for x in frames if x.kind == "text") == n_tx
        finally:
            await gw.stop()
    asyncio.run(go())


def test_ack_from_the_wrong_station_or_for_an_unknown_id_is_ignored_by_the_gateway(tmp_path):
    async def go():
        gw = Gateway(cfg(tmp_path))
        await gw.start()
        try:
            frames = spy(gw)
            gw.reliable.caps.set(ST, "yes", "operator")
            mid = gw.messages.create(ST, "x", origin="web")["id"]
            await until(lambda: any(x.kind == "text" and x.ackreq for x in frames))
            wid = next(x for x in frames if x.kind == "text").vd_id
            for src, acked in (("4X9ZZZ", wid), (ST, (wid % 65535) + 1)):
                (e, f), = hear([burst(src, GW, "ack", acked=acked)])
                await gw._dispatch(f)
            assert gw.messages.get(mid)["state"] != "ACKNOWLEDGED"
        finally:
            await gw.stop()
    asyncio.run(go())
