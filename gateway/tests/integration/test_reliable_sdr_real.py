# SPDX-License-Identifier: MIT
"""Reliable messaging against the REAL SDR reliable interface (m17link_sdr contract v1.4, PR #48): the peer's receipt is built by the
SDR's own ``M17Transmitter.vd_ack``, decoded by its real receiver (``on_ack``, ``vd_repeats="report"``) and handed over by the Gateway's
adapter; the Gateway's own frames are checked byte for byte against the SDR's reference encoder. SYNTHETIC channel, SIMULATION: no
radio, no RF, no Telegram. Skipped when this ``m17link_sdr`` has no ``on_ack`` (before PR #48): then ``test_reliable_air.py`` covers
the same cases with a mocked hand-over."""
from __future__ import annotations

import asyncio
import inspect

import numpy as np
import pytest

pytest.importorskip("m17link_sdr.modem_rx")
from m17link_sdr.decoder import Decoder  # noqa: E402

pytestmark = pytest.mark.skipif("on_ack" not in inspect.signature(Decoder).parameters,
                                reason="this m17link_sdr has no reliable interface (contract v1.4, PR #48)")

from test_reliable_air import (GW, OFF, OLD, PEER, RATE, AirBackend, cfg_for, msg, post, texts,  # noqa: E402
                               until)
from vgw_fakes import wait_for  # noqa: E402

from m17link_vgw.core.gateway import Gateway  # noqa: E402
from m17link_vgw.radio.base import TxFrame  # noqa: E402
from m17link_vgw.radio.modem import M17Demodulator, vd_raw  # noqa: E402


def real_decode(z, *, repeats="report", on_frame=None):
    from m17link_sdr import channel
    got = []
    dem = M17Demodulator(RATE, OFF, got.append, receiver="modem", simulated=True, vd_repeats=repeats)
    pad = np.zeros(int(0.2 * RATE), np.complex64)
    zz = channel.apply(np.concatenate([pad, z, pad]), RATE, channel.Impairments(cnr_db=25.0), seed=5, signal_power=0.09)
    for c in channel.chunks(zz, "variable", seed=5):
        dem.feed(c)
    dem.flush()
    return got, dem


class RealAck(AirBackend):
    """The peer's receipts are the SDR's own transmitter output, decoded by the SDR's own receiver."""

    def __init__(self, cfg):
        super().__init__(cfg)
        from m17link_sdr.modem_tx import M17Transmitter
        self.tx = M17Transmitter(RATE, OFF)
        self.heard_acks = []

    def send_receipt(self, from_call, acked_id, result, dst=GW):
        frames, _ = real_decode(self.tx.vd_ack(from_call, dst, acked_id, result).iq)
        assert [f.kind for f in frames] == ["ack"], frames
        self.heard_acks.append(frames[0])
        self._to_gateway(frames[0])


@pytest.fixture
async def real(make_cfg):
    cfg = cfg_for(make_cfg, "real")
    be = RealAck(cfg)
    be.auto_traffic = False
    gw = Gateway(cfg, backend=be)
    gw.reliable.window_s = lambda tx: 0.4 * max(1, tx)
    await gw.start()
    gw.reliable.caps.set(PEER, "yes", "operator")
    try:
        yield gw, be
    finally:
        await gw.stop()
        for t in be._tasks:
            t.cancel()


def test_the_gateways_wire_bytes_equal_the_sdr_reference_encoder():
    from m17link_sdr.modem_tx import vd_ack_wire, vd_text_wire
    t = vd_raw(TxFrame("text", GW, PEER, text="Meet at 6", vd_id=4242, ackreq=True, airtime_s=0.3))
    assert (b"\x00" + t) == vd_text_wire("Meet at 6", 4242, dst=PEER, ackreq=True) or t == vd_text_wire("Meet at 6", 4242, dst=PEER, ackreq=True)
    a = vd_raw(TxFrame("ack", GW, PEER, vd_id=4242, payload=bytes([1]), airtime_s=0.2))
    from m17link import vdata
    ref = vdata.decode((vd_ack_wire(4242, 1, dst=PEER))[1:])
    mine = vdata.decode(a)
    assert (mine.type, mine.body, bool(mine.flags & vdata.F_DST)) == (ref.type, ref.body, bool(ref.flags & vdata.F_DST))   # the ACK's own id differs by design


def test_the_receiver_reports_the_wire_metadata_and_the_ack_event():
    from m17link_sdr.modem_tx import M17Transmitter
    tx = M17Transmitter(RATE, OFF)
    frames, dem = real_decode(tx.vd_text(PEER, GW, "Hello", 777, ackreq=True).iq)
    f = frames[0]
    assert dem.ack_rx_supported and dem.vd_repeats_active == "report"
    assert (f.kind, f.src, f.dst, f.text, f.vd_id, f.ackreq) == ("text", PEER, GW, "Hello", 777, True)
    assert f.text_crc is not None and f.signal.level_dbfs is not None               # CRC passed on; SignalReport wrapped
    frames, dem = real_decode(tx.vd_ack(PEER, GW, 777, 1).iq)
    a = frames[0]
    assert (a.kind, a.src, a.dst, a.ack_for, a.ack_result) == ("ack", PEER, GW, 777, 1)
    assert a.signal is not None and a.vd_id is not None and a.text_crc is not None


def test_without_report_a_repeat_is_dropped_with_report_it_is_delivered_flagged():
    from m17link_sdr.modem_tx import M17Transmitter
    tx = M17Transmitter(RATE, OFF)
    z = np.concatenate([tx.vd_text(PEER, GW, "Again", 99, ackreq=True).iq] * 2)
    assert len(real_decode(z, repeats="suppress")[0]) == 1
    two, _ = real_decode(z, repeats="report")
    assert [f.vd_repeat for f in two] == [False, True] and two[0].text_crc == two[1].text_crc


async def test_real_receipt_acknowledges_with_the_matching_id(real):
    gw, be = real
    mid = post(gw)
    await until(gw, mid, "ACKNOWLEDGED")
    m = msg(gw, mid)
    assert m["evidence"]["delivery"] == "receipt_received" and len(texts(be)) == 1
    assert be.heard_acks[0].ack_for == m["evidence"]["reliable"]["wire_id"]


async def test_lost_receipt_repeat_is_acknowledged_as_duplicate_by_the_real_receiver(real):
    gw, be = real
    be.peers[PEER].drop = 1
    mid = post(gw)
    await until(gw, mid, "ACKNOWLEDGED", 20)
    assert len(texts(be)) == 2 and be.heard_acks[-1].ack_result == 1 and be.peers[PEER].shown == ["Meet at 6"]


async def test_duplicate_and_late_receipts_and_a_wrong_station_never_double_deliver(real):
    gw, be = real
    mid = post(gw)
    await until(gw, mid, "ACKNOWLEDGED")
    wid = msg(gw, mid)["evidence"]["reliable"]["wire_id"]
    be.send_receipt(PEER, wid, 0)                          # duplicate (late, after delivery)
    be.send_receipt(OLD, wid, 0)                           # the wrong station
    be.send_receipt(PEER, (wid % 65000) + 1, 0)            # an id nobody sent
    await asyncio.sleep(1.0)
    assert msg(gw, mid)["state"] == "ACKNOWLEDGED"
    assert len(texts(be)) == 1 and msg(gw, mid)["evidence"]["delivery"] == "receipt_received"   # nothing repeated, nothing re-delivered
