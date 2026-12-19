# SPDX-License-Identifier: MIT
"""SDR side of reliable addressed messaging (R-SDR-1 receive, R-TX-1 transmit; docs/protocol/RELIABLE_MESSAGING.md §8 of
PR #40, gateway/docs/integration/RELIABLE_GATEWAY_SIDE.md of PR #23). SYNTHETIC IQ, HOST. The SDR layer reports what it
heard and builds what it is asked to build; it never matches, times out or repeats (no retry owner here)."""
import numpy as np
import pytest

from m17link import core, vdata
from m17link_sdr import channel, modem, modem_tx, synth
from m17link_sdr.modem_rx import ModemReceiver

RATE, OFF = 250_000.0, 50_000.0
GW, ST = "4Z5GWY", "4Z5ABC"


def air(parts, cnr=30.0, seed=1, gap=0.15):
    pad = np.zeros(int(gap * RATE), np.complex64)
    z = np.concatenate([pad] + [x for p in parts for x in (p, pad)])
    return channel.apply(z, RATE, channel.Impairments(cnr_db=cnr), seed=seed, signal_power=0.09)


def run(z, **kw):
    evs = []
    s = modem.ModemSession(RATE, OFF, evs.append, label="SYNTHETIC", **kw)
    for c in channel.chunks(z, "variable", seed=1):
        s.feed(c)
    s.close()
    return evs, s


def txb():
    return modem_tx.M17Transmitter(RATE, OFF)


def by(evs, t):
    return [e for e in evs if e["type"] == t]


# ---- receive: wire facts are preserved ---------------------------------------------------------------------------------
def test_text_event_carries_wire_id_ackreq_dst_and_the_vd_crc_unchanged():
    wire = modem_tx.vd_text_wire("שלום עולם", 0xBEEF, dst=GW, ackreq=True)
    raw = wire[1:]
    evs, _ = run(air([txb().vd_text(ST, GW, "שלום עולם", 0xBEEF).iq]))
    (p,) = by(evs, "packet")
    assert p["vd_id"] == 0xBEEF and p["vd_ack_requested"] is True
    assert p["vd_dst"] == GW and p["dst"] == GW and p["src"] == ST
    assert p["vd_crc"] == int.from_bytes(raw[-2:], "big") == vdata.crc16(raw[:-2])
    assert p["payload_hex"] == wire.hex()                              # the bytes as sent
    kw = modem.to_rx_frame_kwargs(p)
    assert kw["vd_id"] == 0xBEEF and kw["ackreq"] is True and kw["text_crc"] == p["vd_crc"] and kw["dst"] == GW


def test_plain_sms_has_no_vd_fields():
    z = air([synth.to_iq(synth.baseband("sms", "plain", ST, GW), RATE, OFF) * np.float32(0.3)])
    evs, _ = run(z)
    (p,) = by(evs, "packet")
    assert p["vd_id"] is None and p["vd_crc"] is None and p["vd_dst"] is None and p["vd_repeat"] is False
    assert "ackreq" not in modem.to_rx_frame_kwargs(p)


# ---- receive: standalone ACK ---------------------------------------------------------------------------------------------
@pytest.mark.parametrize("result", [0, 1, 2])
def test_standalone_ack_is_parsed_with_id_result_and_crc(result):
    evs, s = run(air([txb().vd_ack(ST, GW, 0x1234, result, wire_id=0x0042).iq]))
    (a,) = by(evs, "ack")
    assert (a["acked_id"], a["result"], a["wire_id"]) == (0x1234, result, 0x0042)
    assert a["src"] == ST and a["dst"] == GW and a["vd_dst"] == GW and a["duplicate"] is False
    raw = modem_tx.vd_ack_wire(0x1234, result, dst=GW, wire_id=0x0042)[1:]
    assert a["vd_crc"] == int.from_bytes(raw[-2:], "big")
    assert by(evs, "packet") == []                                      # an ACK is not shown as a text
    kw = modem.to_rx_frame_kwargs(a)
    assert kw["kind"] == "ack" and kw["ack_for"] == 0x1234 and kw["ack_result"] == result and kw["src"] == ST
    assert s.rx.decoder.stages.c["ack_decoded"] == 1


def test_duplicate_ack_is_delivered_both_times_and_flagged_the_second_time():
    a = txb().vd_ack(ST, GW, 0x2222, 0).iq
    evs, _ = run(air([a, a]))
    acks = by(evs, "ack")
    assert [x["duplicate"] for x in acks] == [False, True] and acks[0]["acked_id"] == acks[1]["acked_id"] == 0x2222


def test_late_ack_and_ack_for_an_unknown_id_are_delivered_unfiltered():
    """No time window and no memory of what was sent exist in the SDR layer: a late ACK, or one for an id nobody here
    sent, reaches the Gateway, whose retry owner decides (UNKNOWN -> DELIVERED, or ignore)."""
    fill = [txb().vd_text(ST, GW, f"m{i}", 100 + i).iq for i in range(10)]
    evs, _ = run(air([txb().vd_ack(ST, GW, 0x7777, 1).iq] + fill + [txb().vd_ack(ST, GW, 0x7777, 0).iq]))
    acks = by(evs, "ack")
    assert [(x["acked_id"], x["result"]) for x in acks] == [(0x7777, 1), (0x7777, 0)]   # different result: not a duplicate
    assert acks[1]["duplicate"] is False and len(by(evs, "packet")) == 10


def test_corrupted_ack_is_never_reported():
    for seed in range(8):
        evs, _ = run(air([txb().vd_ack(ST, GW, 0x3333, 0).iq], cnr=-8.0, seed=seed))
        assert by(evs, "ack") == []


def test_no_false_accepted_ack_near_the_decoding_limit():
    """40 noisy transmissions at the edge of decoding: every ACK that IS reported equals the one sent (id, result)."""
    sent = txb().vd_ack(ST, GW, 0x3434, 1).iq
    got = wrong = 0
    for seed in range(40):
        evs, _ = run(air([sent], cnr=5.0, seed=seed))
        for a in by(evs, "ack"):
            got += 1
            wrong += (a["acked_id"], a["result"], a["src"], a["vd_dst"]) != (0x3434, 1, ST, GW)
    assert wrong == 0 and got > 0


def test_ack_on_a_1600_stream_is_parsed_too():
    from m17link import core as c
    m = vdata.Message.ack(0x4444, 2, id=9, dst=synth.addr(GW))
    slots = list(vdata.slot_stream([m.encode()], repeats=2))
    slots = [bytes(8)] * 2 + slots + [bytes(8)] * 2
    pay = b"".join(bytes(8) + x for x in slots)
    bb = np.frombuffer(c.synth_stream_baseband(synth.lsf(ST, GW, 0, stream_type=3), pay, len(slots)), np.float32).copy()
    evs, _ = run(air([synth.to_iq(bb, RATE, OFF) * np.float32(0.3)]))
    acks = by(evs, "ack")
    assert len(acks) == 1 and acks[0]["kind"] == "vd_stream" and (acks[0]["acked_id"], acks[0]["result"]) == (0x4444, 2)


# ---- receive: repeats ------------------------------------------------------------------------------------------------------
def test_default_receiver_still_drops_a_repeated_text():
    t = txb().vd_text(ST, GW, "once", 0x5001).iq
    evs, _ = run(air([t, t]))
    assert len(by(evs, "packet")) == 1                                   # unchanged behaviour (contract v1.1 to v1.3)


def test_report_mode_delivers_each_copy_flagged_so_the_gateway_can_acknowledge_again():
    t = txb().vd_text(ST, GW, "retry me", 0x5002).iq
    evs, s = run(air([t, t, t]), vd_repeats="report")
    ps = by(evs, "packet")
    assert [p["vd_repeat"] for p in ps] == [False, True, True]
    assert {p["vd_id"] for p in ps} == {0x5002} and len({p["vd_crc"] for p in ps}) == 1


def test_restarted_sender_reusing_an_id_for_another_text_is_a_new_message():
    a = txb().vd_text(ST, GW, "first text", 1).iq
    b = txb().vd_text(ST, GW, "other text", 1).iq
    evs, _ = run(air([a, b]), vd_repeats="report")
    ps = by(evs, "packet")
    assert [p["vd_repeat"] for p in ps] == [False, False] and ps[0]["vd_crc"] != ps[1]["vd_crc"]


def test_bad_vd_repeats_value_is_refused():
    with pytest.raises(ValueError):
        ModemReceiver(RATE, OFF, vd_repeats="always")


# ---- receive: half-duplex transition ----------------------------------------------------------------------------------------
def test_ack_after_our_own_transmission_is_not_lost_to_the_receiver_reset():
    """The Gateway transmits, the half-duplex controller reports discontinuity('tx'), the peer's ACK comes ~0.4 s later."""
    evs = []
    s = modem.ModemSession(RATE, OFF, evs.append, label="SYNTHETIC")
    ack = air([txb().vd_ack(ST, GW, 0x6001, 0).iq], gap=0.4)
    s.discontinuity("tx")
    for c in channel.chunks(ack, "variable", seed=2):
        s.feed(c)
    s.close()
    assert [a["acked_id"] for a in by(evs, "ack")] == [0x6001]


# ---- transmit (R-TX-1) ---------------------------------------------------------------------------------------------------------
def test_retry_bytes_and_samples_are_identical_for_the_same_wire_id():
    t = txb()
    a, b = t.vd_text(GW, ST, "again", 0x7001), t.vd_text(GW, ST, "again", 0x7001)
    assert np.array_equal(a.iq, b.iq) and a.meta["retry_owner"] == "caller" and a.kind == "vd_text"
    assert not np.array_equal(a.iq, t.vd_text(GW, ST, "again", 0x7002).iq)
    assert modem_tx.vd_text_wire("again", 0x7001, dst=ST) == modem_tx.vd_text_wire("again", 0x7001, dst=ST)


def test_addressed_text_sets_ackreq_and_dst_and_decodes_with_the_sdk_parser():
    m = vdata.decode(modem_tx.vd_text_wire("hi", 77, dst=ST, ackreq=True)[1:])
    assert m.flags & vdata.F_ACKREQ and m.flags & vdata.F_DST and m.dst == synth.addr(ST) and m.id == 77
    m2 = vdata.decode(modem_tx.vd_text_wire("hi", 77, dst=ST, ackreq=False)[1:])
    assert not m2.flags & vdata.F_ACKREQ and m2.flags & vdata.F_DST


@pytest.mark.parametrize("call", [
    lambda: modem_tx.vd_text_wire("x", 5, dst="@ALL", ackreq=True),       # a broadcast never asks for a receipt
    lambda: modem_tx.vd_text_wire("x", 0, dst=ST),                        # id 0
    lambda: modem_tx.vd_text_wire("x", 65536, dst=ST),
    lambda: modem_tx.vd_text_wire("", 5, dst=ST),
    lambda: modem_tx.vd_text_wire("a" * 81, 5, dst=ST),                   # long text goes as plain SMS
    lambda: modem_tx.vd_text_wire("a\x00b", 5, dst=ST),
    lambda: modem_tx.vd_ack_wire(5, 0, dst="@ALL"),                       # never acknowledge a broadcast
    lambda: modem_tx.vd_ack_wire(5, 3, dst=ST),
    lambda: modem_tx.vd_ack_wire(0, 0, dst=ST),
])
def test_transmit_interface_refuses_what_the_contract_forbids(call):
    with pytest.raises(modem_tx.TxRefused):
        call()


def test_broadcast_text_without_receipt_is_allowed():
    m = vdata.decode(modem_tx.vd_text_wire("hello all", 9, dst="@ALL", ackreq=False)[1:])
    assert not m.flags & (vdata.F_ACKREQ | vdata.F_DST)


def test_the_sdr_layer_has_no_retry_or_scheduling_surface():
    """One retry owner: the Gateway. Nothing in the SDR transmit or receive objects repeats, waits or matches."""
    bad = ("retry", "retries", "resend", "schedule", "backoff_retry", "pending_acks", "match_ack", "max_attempts")
    for obj in (modem_tx.M17Transmitter(RATE, OFF), modem.ModemSession(RATE, OFF, lambda e: None), ModemReceiver(RATE, OFF)):
        assert not [n for n in bad if hasattr(obj, n)], type(obj)
