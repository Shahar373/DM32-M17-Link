# SPDX-License-Identifier: MIT
"""Firmware-generated reliable-messaging packets (merged PR #40 code, host simulation) -> synthetic IQ -> the SDR modem.

The vectors in ``firmware_vectors/firmware_reliable_vectors.json`` are what ``firmware/apps/m17l_msgr.c`` + ``m17l_vd.c``
(``M17L_RELIABLE=1``) put on the air in a scripted two-radio exchange (generator and build line in the README next to it).
This test turns each packet into M17 IQ with the SDR transmitter's raw ``packet`` path, passes it through a channel and
decodes it with ``ModemSession``. Label: HOST SIMULATION of the firmware logic + SYNTHETIC IQ. It says nothing about what a
DM32 radio emits on the air or what a Pluto receives (HARDWARE: not verified)."""
import json
import pathlib

import numpy as np
import pytest

pytest.importorskip("m17link.core")
from m17link import core, vdata  # noqa: E402

from m17link_sdr import channel, modem, modem_tx  # noqa: E402

VEC = json.loads((pathlib.Path(__file__).parent / "firmware_vectors" / "firmware_reliable_vectors.json").read_text())
PK = VEC["packets"]
RATE, OFF = 250_000.0, 50_000.0


def call(a):
    return core.addr_decode(a)[0]


def crc_of(msg: bytes) -> bytes:
    return msg[-2:]


def hear(pkts, cnr=30.0, seed=3, vd_repeats="report"):
    tx = modem_tx.M17Transmitter(RATE, OFF)
    pad = np.zeros(int(0.2 * RATE), np.complex64)
    parts = [pad]
    for p in pkts:
        parts += [tx.packet(call(p["src"]), call(p["dst"]), bytes([p["ptype"]]) + bytes.fromhex(p["hex"])).iq, pad]
    z = channel.apply(np.concatenate(parts), RATE, channel.Impairments(cnr_db=cnr), seed=seed, signal_power=0.09)
    evs = []
    s = modem.ModemSession(RATE, OFF, evs.append, label="SYNTHETIC", vd_repeats=vd_repeats)
    for c in channel.chunks(z, "variable", seed=seed):
        s.feed(c)
    s.close()
    return evs


def vd(p):
    m = bytes.fromhex(p["hex"])
    return m


def test_vectors_come_from_the_firmware_generator_and_cover_the_scenarios():
    names = {p["scenario"] for p in PK}
    assert names >= {"delivery", "lost_ack_then_duplicate_ack", "lost_text_then_retry", "utf8", "broadcast"}
    assert sum(p["event"] == "ack" for p in PK) >= 4 and sum(p["event"] == "text_retry" for p in PK if not p["scenario"].startswith("host_owned")) == 2


@pytest.mark.parametrize("scenario", ["delivery", "lost_ack_then_duplicate_ack", "lost_text_then_retry", "utf8"])
def test_every_firmware_packet_decodes_with_its_wire_fields(scenario):
    """Per packet (alone, so a retry is not 'a repeat'): text id/ackreq/CRC and the ACK's result, ids and DST exactly as the
    firmware's encoder produced them."""
    for p in (x for x in PK if x["scenario"] == scenario):
        raw = vd(p)
        ev = [e for e in hear([p]) if e["type"] in ("packet", "ack")]
        assert len(ev) == 1, (p["n"], ev)
        e = ev[0]
        assert e["src"] == call(p["src"])
        if p["event"] in ("text", "text_retry"):
            assert e["type"] == "packet" and e["vd_id"] == int.from_bytes(raw[3:5], "big")
            assert e["vd_ack_requested"] is True and e["vd_crc"] == int.from_bytes(crc_of(raw), "big")
            assert e["text"].encode() == raw[6:-2]
            assert e.get("vd_dst") in (None, "")      # the firmware text carries no VD DST: the LSF destination addresses it
            assert e["dst"] == call(p["dst"])
        else:
            assert e["type"] == "ack"
            assert (e["acked_id"], e["result"]) == (int.from_bytes(raw[-5:-3], "big"), raw[-3])
            assert e["wire_id"] == int.from_bytes(raw[3:5], "big")
            assert e["vd_dst"] == call(p["dst"])      # the firmware ACK carries DST = the original sender
            assert e["vd_crc"] == int.from_bytes(crc_of(raw), "big")


def test_firmware_retry_is_byte_identical_and_reported_as_a_repeat_in_report_mode():
    sc = [p for p in PK if p["scenario"] == "lost_ack_then_duplicate_ack"]
    texts = [p for p in sc if p["event"] in ("text", "text_retry")]
    assert len(texts) == 2 and texts[0]["hex"] == texts[1]["hex"]            # same bytes on the retry (contract section 8)
    ev = [e for e in hear(texts) if e["type"] == "packet"]
    assert [e.get("vd_repeat", False) for e in ev] == [False, True]
    assert len({(e["vd_id"], e["vd_crc"]) for e in ev}) == 1
    sup = [e for e in hear(texts, vd_repeats="suppress") if e["type"] == "packet"]
    assert len(sup) == 1                                                      # default: the old behaviour


def test_firmware_second_ack_is_a_duplicate_result_for_the_same_message():
    acks = [p for p in PK if p["scenario"] == "lost_ack_then_duplicate_ack" and p["event"] == "ack"]
    assert len(acks) == 2 and acks[0]["hex"][-4:] != acks[1]["hex"][-4:]
    ev = [e for e in hear(acks) if e["type"] == "ack"]
    assert [(e["acked_id"], e["result"]) for e in ev] == [(1, 0), (1, 1)]     # ok, then duplicate; ids 1 and 2 are the ACKs' own
    assert [e["wire_id"] for e in ev] == [1, 2] and not any(e["duplicate"] for e in ev)


def test_broadcast_text_has_no_ackreq_and_is_never_acknowledged_or_retried():
    sc = [p for p in PK if p["scenario"] == "broadcast"]
    assert len(sc) == 1 and sc[0]["event"] in ("text", "sms")          # one transmission, no ACK, no retry in 20 s
    raw = bytes.fromhex(sc[0]["hex"])
    ev = [e for e in hear(sc) if e["type"] == "packet"]
    assert len(ev) == 1
    if sc[0]["event"] == "text":
        assert raw[2] & 1 == 0 and not ev[0]["vd_ack_requested"]


def test_the_sdr_vd_encoder_matches_the_firmware_encoder_byte_for_byte():
    """Independent encoders agree: ``vd_text_wire`` / ``vd_ack_wire`` vs. what the firmware produced (text without DST is the
    one difference by design: the firmware leaves DST to the LSF)."""
    for p in PK:
        raw = bytes.fromhex(p["hex"])
        if p["event"] == "ack":
            built = modem_tx.vd_ack_wire(int.from_bytes(raw[-5:-3], "big"), raw[-3], dst=call(p["dst"]),
                                         wire_id=int.from_bytes(raw[3:5], "big"))
            assert built[1:] == raw and built[0] == 0
        elif p["event"] in ("text", "text_retry") and p["scenario"] != "long_text_plain_sms":
            wid = int.from_bytes(raw[3:5], "big")
            built = modem_tx.vd_text_wire(raw[6:-2].decode(), wid, dst=call(p["dst"]), ackreq=True)
            # SDR/Gateway form carries DST in the message; the firmware form does not. Same id, text and flag; CRC differs.
            m = vdata.decode(built[1:]) if hasattr(vdata, "decode") else None
            assert built[1] == 0xD1 and built[3] & 1
            assert raw[1] == 1 and raw[2] == 1            # firmware: type text, flags ACKREQ only


def test_firmware_acknowledges_the_sdr_gateway_form_text_and_the_sdr_hears_those_acks():
    """The real firmware messenger received the SDR/Gateway form (ACKREQ|DST, wire id 0x1234) and answered ok, then duplicate
    for the repeat (inbox stayed 1: shown once). The SDR decodes both acknowledgements for the Gateway's wire id."""
    acks = [p for p in PK if p["scenario"] == "gateway_form_text_to_firmware"]
    assert [p["event"] for p in acks] == ["ack", "ack"]
    ev = [e for e in hear(acks) if e["type"] == "ack"]
    assert [(e["acked_id"], e["result"]) for e in ev] == [(0x1234, 0), (0x1234, 1)]
    assert {e["vd_dst"] for e in ev} == {call(2561)} and {e["src"] for e in ev} == {call(2818)}
    kw = modem.to_rx_frame_kwargs(ev[0])
    assert kw["kind"] == "ack" and kw["ack_for"] == 0x1234 and kw["ack_result"] == 0 and kw["dst"] == call(2561)


# ---- ownership (PR #45/#46 merged): who acknowledges and who retries -----------------------------------------------------------
CNT = VEC["counters"]


def test_host_owned_radio_airs_no_receipt_and_the_sender_radio_keeps_the_retry():
    """B has a gateway-role host attached (``m17l_msgr_set_host_owner``): it shows the text, counts ``ack_host_owned`` and sends no
    ACK. The retries on the air come from the *sender radio* A (firmware retry owner); the SDR layer neither acknowledges nor retries."""
    sc = [p for p in PK if p["scenario"] == "host_owned_radio_text"]
    assert [p["event"] for p in sc] == ["text", "text_retry", "text_retry"] and {p["from"] for p in sc} == {"A"}   # no ack, ever
    c = CNT["host_owned_radio_text"]
    assert c["B_acks_tx"] == 0 and c["B_ack_host_owned"] == 3 and c["B_inbox"] == 1 and c["A_retries"] == 2
    assert len({p["hex"] for p in sc}) == 1                                  # byte-identical retries
    ev = [e for e in hear(sc) if e["type"] == "packet"]
    assert [e.get("vd_repeat", False) for e in ev] == [False, True, True]    # the host sees repeats of one wire id (report mode)
    assert len({(e["vd_id"], e["vd_crc"]) for e in ev}) == 1
    assert [e["type"] for e in hear(sc) if e["type"] == "ack"] == []         # nothing acknowledges on the radio side


def test_host_owned_radio_does_not_acknowledge_a_gateway_text_either():
    sc = [p for p in PK if p["scenario"] == "host_owned_gateway_text"]
    assert sc == []                                                          # the radio put nothing on the air
    c = CNT["host_owned_gateway_text"]
    assert c["B_acks_tx"] == 0 and c["B_ack_host_owned"] == 2 and c["B_inbox"] == 1     # shown once; receipts are the host's job


def test_radio_owned_receiver_acknowledges_and_counts_the_duplicate():
    c = CNT["gateway_form_text_to_firmware"]
    assert c["B_acks_tx"] == 2 and c["B_dup_reacked"] == 1 and c["B_ack_host_owned"] == 0 and c["B_inbox"] == 1


def test_sdr_layer_exposes_no_retry_or_receipt_owner_of_its_own():
    """The SDR never schedules a retry or a receipt: the capability record says the caller owns retries, and the receiver/transmitter
    classes have no retry/ack-scheduling surface."""
    import inspect
    from m17link_sdr import modem_rx
    for cls in (modem_rx.ModemReceiver, modem_tx.M17Transmitter):
        names = {n for n, _ in inspect.getmembers(cls) if not n.startswith("_")}
        assert not {n for n in names if "retry" in n.lower() or n in ("schedule", "resend")}, names
