# SPDX-License-Identifier: MIT
"""Inbound position metadata for a Gateway host (m17link.position_rx): HOST + SIMULATION. Read only."""
import os
import sys
import time

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "host", "sdk", "python"))
from m17link import kiss as K  # noqa: E402
from m17link import location as L  # noqa: E402
from m17link import vdata as V  # noqa: E402
from m17link.bearer import encode_callsign, make_lsf  # noqa: E402
from m17link.client import KissClient, RxLsf, RxPacket  # noqa: E402
from m17link.messenger import SimRadio  # noqa: E402
from m17link.position_rx import PositionReceiver  # noqa: E402
from m17link.transport import SimTransport  # noqa: E402

T0 = 1_700_000_000.0


def receiver(**kw):
    return PositionReceiver(clock=lambda: T0, **kw)


def packet(vd_msg: V.Message, src="N0PEER", dst="@ALL", can=0, crc_ok=True):
    lsf = make_lsf(dst, src, stream=False, data_type=1, can=can)
    return RxPacket(port=1, data=b"\x00" + vd_msg.encode(loc_v2=len(vd_msg.body) == 16), lsf=lsf, crc_ok=crc_ok)


def test_vd_v1_keeps_what_was_sent_and_invents_nothing():
    r = receiver()
    out = r.feed(packet(V.Message.location(32.0853, 34.7818, 25, id=7)))
    out += r.flush()
    assert len(out) == 1
    p = out[0]
    assert p.source == "N0PEER" and p.destination == "@ALL" and p.via == "packet" and p.vd_id == 7
    assert (p.latitude, p.longitude, p.altitude_m) == (pytest.approx(32.0853), pytest.approx(34.7818), 25.0)
    assert p.fix_valid is None and p.fix_basis == "not_carried"           # VD v1 carries no fix flag
    assert p.accuracy_m is None and p.fix_time_utc is None and p.time_basis == "not_carried"
    assert p.received_basis == "host_clock" and p.received_time_utc.startswith("2023-11-14T22:13:20")
    assert p.rssi_dbm is None and not p.radio_meta and p.position_source is None
    ev = p.to_event()
    assert ev["schema_version"] == "m17link.location.v1" and ev["fix_time_utc"] is None and ev["callsign"] == "N0PEER"


def test_no_altitude_flag_means_no_altitude():
    r = receiver()
    out = r.feed(packet(V.Message.location(1.5, 2.5, None, id=1))) + r.flush()
    assert out[0].altitude_m is None


def test_addressed_destination_and_can_are_kept():
    r = receiver()
    out = r.feed(packet(V.Message.location(10.0, 20.0, id=2), dst="N0GATE", can=5)) + r.flush()
    assert out[0].destination == "N0GATE" and out[0].can == 5


def test_lsf_missing_gives_unknown_destination_not_a_guess():
    r = receiver()
    ev = RxPacket(port=1, data=b"\x00" + V.Message.location(1.0, 2.0, id=3).encode(), lsf=None, crc_ok=True)
    assert r.feed(ev) == [] and r.stats.other_packets == 1                # without the LSF there is no sender: not reported


def test_bad_crc_packets_and_other_packets_are_not_positions():
    r = receiver()
    assert r.feed(packet(V.Message.location(1.0, 2.0, id=4), crc_ok=False)) == []
    txt = RxPacket(port=1, data=b"\x05hello\x00", lsf=make_lsf("@ALL", "N0PEER", False), crc_ok=True)
    assert r.feed(txt) == [] and r.stats.other_packets == 1


def test_out_of_range_and_garbage_are_rejected_and_counted():
    r = receiver()
    body = bytearray(L.encode_vd_location_v2(32.0, 34.0, fix_time=T0, source="gps"))
    body[15] = 0xE1                                                         # reserved bits set in the source/quality byte
    assert r.feed(packet(V.Message(V.LOCATION, bytes(body), 5))) == [] and r.flush() == [] and r.stats.rejected == 1


def test_a_repeat_of_the_same_message_is_reported_once():
    r = receiver()
    m = V.Message.location(32.0, 34.0, id=9)
    out = r.feed(packet(m)) + r.feed(packet(m)) + r.flush()
    assert len(out) == 1 and r.stats.duplicates == 1


def test_rx_meta_adds_the_radios_measurements_when_it_arrives():
    r = receiver()
    out = r.feed(packet(V.Message.location(32.0, 34.0, id=10)))
    assert out == []                                                       # waits briefly for the radio's measurement
    out = r.feed(K.RxMeta(seq=1, kind=K.META_PACKET, ref=42, rssi_dbm=-97, quality=None, can=0, crc_ok=True, location_vd=True))
    assert len(out) == 1 and out[0].rssi_dbm == -97 and out[0].quality is None and out[0].radio_ref == 42 and out[0].radio_meta
    assert r.stats.meta_matched == 1


def test_without_rx_meta_the_position_is_released_with_unknown_signal():
    t = [T0]
    r = PositionReceiver(clock=lambda: t[0])
    assert r.feed(packet(V.Message.location(32.0, 34.0, id=11))) == []
    t[0] += 1.0
    out = r.feed(RxLsf(make_lsf("@ALL", "N0PEER", True, 3)))              # any later event releases it
    assert len(out) == 1 and out[0].rssi_dbm is None and not out[0].radio_meta and r.stats.meta_missing == 1


def test_vd_v2_fix_time_is_the_senders_claim_and_a_typed_in_position_is_not_a_fix():
    r = receiver()
    gps = V.Message(V.LOCATION, L.encode_vd_location_v2(32.0, 34.0, fix_time=T0 - 5, source="gps", fix_dimension=3), 12)
    typed = V.Message(V.LOCATION, L.encode_vd_location_v2(31.0, 35.0, fix_time=None, source="fixed"), 13)
    out = r.feed(packet(gps)) + r.feed(packet(typed)) + r.flush()
    a, b = out
    assert a.fix_valid is True and a.fix_basis == "vd_v2_source" and a.fix_dimension == 3
    assert a.time_basis == "sender_claimed_utc" and a.fix_time_utc.startswith("2023-11-14T22:13:15")
    assert b.fix_valid is False and b.fix_time_utc is None and b.position_source == "fixed"
    assert b.to_event()["fix_valid"] is False                             # the map drops it


def test_v2_is_refused_when_not_accepted():
    r = receiver(accept_v2=False)
    v2 = V.Message(V.LOCATION, L.encode_vd_location_v2(32.0, 34.0, fix_time=T0, source="gps"), 14)
    assert r.feed(packet(v2)) == [] and r.flush() == []


def _lsf_with_meta(meta: bytes, stream=True, enc=0, sub=1, src="N0PEER"):
    t = (1 if stream else 0) | (3 << 1 if stream else 1 << 1) | (enc << 3) | (sub << 5)
    body = encode_callsign("@ALL").to_bytes(6, "big") + encode_callsign(src).to_bytes(6, "big") + t.to_bytes(2, "big")
    return K.lsf_finalize(body + meta)


def test_meta_gnss_in_a_stream_header_carries_validity_and_accuracy():
    meta = L.encode_meta_gnss(32.0853, 34.7818, validity=8 | 4 | 1, alt_m=30.0, radius_log2=4)
    r = receiver()
    out = r.feed(RxLsf(_lsf_with_meta(meta))) + r.flush()
    assert len(out) == 1
    p = out[0]
    assert p.protocol == "m17-meta-gnss" and p.fix_valid is True and p.fix_basis == "meta_gnss_validity"
    assert p.accuracy_m == 16.0 and p.altitude_m == pytest.approx(30.0, abs=1.0) and p.speed_kmh is None
    assert p.fix_time_utc is None and p.time_basis == "not_carried"
    assert p.latitude == pytest.approx(32.0853, abs=1e-4)
    assert r.feed(RxLsf(_lsf_with_meta(meta))) + r.flush() == [] and r.stats.duplicates == 1      # the same header again


def test_meta_gnss_without_a_valid_position_is_counted_never_shown():
    meta = L.encode_meta_gnss(32.0, 34.0, validity=0)
    r = receiver()
    assert r.feed(RxLsf(_lsf_with_meta(meta))) == [] and r.stats.meta_without_position == 1
    assert r.feed(RxLsf(_lsf_with_meta(bytes(14)))) == []                  # an empty META field is nothing
    enc = L.encode_meta_gnss(32.0, 34.0, validity=8)
    assert r.feed(RxLsf(_lsf_with_meta(enc, enc=2, sub=1))) == []          # encrypted: not ours to read


def test_end_to_end_over_the_simulated_kiss_link_packet_and_voice():
    sim = SimRadio("N0CALL", "N0PEER")
    c = KissClient(SimTransport(sim))
    c.start()
    r = PositionReceiver()
    try:
        sim.hear_location(32.0853, 34.7818, 25)
        sim.hear_location(31.7683, 35.2137, None, voice=True)
        sim.hear_location(30.0, 34.0, 10, v2=dict(fix_time=int(time.time()) - 3, source="gps", fix_dimension=2), dst="N0GATE")
        got = []
        end = time.monotonic() + 15
        while time.monotonic() < end and len(got) < 3:
            ev = c.get_event(timeout=0.05)
            if ev is not None:
                got.extend(r.feed(ev))
            got.extend(r.flush()) if ev is None else None
    finally:
        c.close()
    assert len(got) == 3
    by_via = {(p.via, round(p.latitude, 3)) for p in got}
    assert ("packet", 32.085) in by_via and ("voice", 31.768) in by_via and ("packet", 30.0) in by_via
    v2 = next(p for p in got if p.protocol.endswith("v2"))
    assert v2.destination == "N0GATE" and v2.fix_valid is True and v2.fix_time_utc is not None
    assert all(p.source == "N0PEER" for p in got)


def test_nothing_is_transmitted_and_nothing_enabled():
    sim = SimRadio("N0CALL", "N0PEER")
    c = KissClient(SimTransport(sim))
    c.start()
    try:
        r = PositionReceiver()
        sim.hear_location(1.0, 2.0)
        end = time.monotonic() + 3
        while time.monotonic() < end:
            ev = c.get_event(timeout=0.05)
            if ev is not None:
                r.feed(ev)
        assert sim.heard == [] and sim.counters.tx_bursts == 0 and not sim.armed
    finally:
        c.close()
