# SPDX-License-Identifier: MIT
"""GET_DEVICE record parser: the contract's golden vectors (docs/protocol/GATEWAY_SESSION_V1.md section 3). HOST."""
from __future__ import annotations

import pytest

from m17link_vgw.radio.dm32 import devstatus as D

FULL = bytes.fromhex("01007f01020d0100001b7f0000a1b2c3d4000009c40000000100000002000000030000000400000005000000060000000700000008000000090000000a0000000b000300020102030005")


def test_the_full_golden_record():
    d, why = D.parse(FULL)
    v = d.to_view()
    assert why == "" and len(FULL) == D.REC_OWNER
    assert v["role"] == "GATEWAY" and v["authorization"] == "armed" and v["session"] is True and v["held"] is False
    assert v["channel"] == "receiving" and v["tx_inhibit"] is False and v["host_role_declared"] == 1
    assert v["last_rx"] == {"src": 0xA1B2C3D4, "age_ms": 2500} and v["counters"]["rx_lsf"] == 1 and v["counters"]["err_protocol"] == 11
    assert v["role_switches"] == 3 and v["rights_dropped"] == 2
    assert v["ack_owner"] == "host" and v["link"] == "degraded" and v["link_why"] == ["role and host declaration disagree", "TX inhibit"]
    assert v["host_role_lost"] == 5


def test_pack_reproduces_the_golden_record_byte_for_byte():
    assert D.pack(valid=0x7F, role=1, auth=2, flags=0x0D, host_role=1, caps=0x1B7F, last_rx_src=0xA1B2C3D4, last_rx_age_ms=2500,
                  counters=dict(zip(D._COUNTERS + D._ERRORS, range(1, 12))), role_switches=3, rights_dropped=2, ack_owner=1,
                  link=2, link_why=3, host_role_lost=5) == FULL


def test_the_first_record_only_leaves_the_ownership_block_unknown():
    d, _ = D.parse(FULL[:69])
    v = d.to_view()
    assert v["role"] == "GATEWAY" and v["ack_owner"] is None and v["link"] is None and v["link_why"] is None and v["host_role_lost"] is None
    assert d.notes


@pytest.mark.parametrize("raw,why", [(FULL[:30], "incomplete"), (b"", "incomplete"), (b"\x02" + FULL[1:], "unknown record version"),
                                     (FULL[:68], "incomplete")])
def test_incomplete_and_foreign_records_are_refused(raw, why):
    d, w = D.parse(raw)
    assert d is None and why in w


def test_a_clear_valid_bit_is_unknown_never_the_zero_in_the_bytes():
    raw = bytearray(FULL)
    raw[1:3] = (D.V_SESSION | D.V_HOSTROLE).to_bytes(2, "big")                   # everything else invalid
    v = D.parse(bytes(raw))[0].to_view()
    assert v["channel"] is None and v["tx_inhibit"] is None and v["last_rx"] is None and v["counters"] is None
    assert v["session"] is True and v["host_role_declared"] == 1 and v["ack_owner"] is None


def test_unknown_enum_values_are_not_mapped_to_the_nearest_known_one():
    raw = bytearray(FULL)
    raw[3] = 9                                                                    # role 9
    raw[4] = 9                                                                    # auth 9
    v = D.parse(bytes(raw))[0].to_view()
    assert v["role"] is None and v["authorization"] is None


def test_the_sdk_parser_of_pr_51_agrees_when_it_is_present():
    gws = pytest.importorskip("m17link.gwsession")
    a, b = gws.parse_record(FULL), D.parse(FULL)[0]
    assert (a.role, a.auth, a.ack_owner, a.link, a.host_role_lost) == (b.role, b.auth, b.ack_owner, b.link, b.host_role_lost)


# ---- PR #53: the 93-byte record with the message identity block ---------------------------------------------------------------
G93 = bytes.fromhex("0101ff01020d0100001b7f0000a1b2c3d4000009c40000000100000002000000030000000400000005000000060000000700000008000000090000000a0000000b000300020102030005070800011234011234aabbccddeeff00000320")
COUNTERS = dict(zip(D._COUNTERS + D._ERRORS, range(1, 12)))


def kw(**o):
    return dict(valid=0x1FF, role=1, auth=2, flags=0x0D, host_role=1, caps=0x1B7F, last_rx_src=0xA1B2C3D4, last_rx_age_ms=2500,
                counters=COUNTERS, role_switches=3, rights_dropped=2, ack_owner=1, link=2, link_why=3, host_role_lost=5,
                host_pkt=(7, 8, 0, 1, 0x1234), rxack=(1, 0x1234, 0xAABBCCDDEEFF, 800)) | o


def test_the_93_byte_golden_record_and_its_identity_block():
    d, why = D.parse(G93)
    v = d.to_view()
    assert why == "" and len(G93) == D.REC_LEN == 93 and v["record_bytes"] == 93
    assert v["role"] == "GATEWAY" and v["host_role_lost"] == 5 and v["unknown_valid_bits"] == 0
    hp = v["last_host_packet"]
    assert hp["packet_id"] == 7 and hp["vd_id"] == 0x1234 and hp["vd_type"] == 1 and hp["result_code"] == 8 and hp["queued"] is True
    assert hp["aired"] is None and hp["delivered"] is None                       # a queued packet is never "transmitted" or "delivered"
    assert v["last_receipt"]["heard"] is True and v["last_receipt"]["acked_id"] == 0x1234
    assert v["last_receipt"]["result_code"] == 1 and v["last_receipt"]["result"] == "duplicate" and v["last_receipt"]["age_ms"] == 800


def test_pack_reproduces_the_93_byte_golden_record():
    assert D.pack(**kw()) == G93


def test_the_74_byte_record_leaves_the_identity_block_unknown_even_if_the_valid_bits_are_set():
    d, _ = D.parse(G93[:74])
    v = d.to_view()
    assert v["ack_owner"] == "host" and v["last_host_packet"] is None and v["last_receipt"] is None
    assert any("identity" in n for n in v["notes"])


def test_the_contracts_74_byte_vector_is_still_read():
    raw = bytes.fromhex("01007f01020d0100001b7f0000a1b2c3d4000009c40000000100000002000000030000000400000005000000060000000700000008000000090000000a0000000b000300020102030005")
    v = D.parse(raw)[0].to_view()
    assert v["ack_owner"] == "host" and v["last_host_packet"] is None


@pytest.mark.parametrize("n", [70, 72, 73])
def test_a_truncated_ownership_block_is_unknown_not_half_read(n):
    v = D.parse(G93[:n])[0].to_view()
    assert v["ack_owner"] is None and v["link"] is None and v["host_role_lost"] is None and v["last_host_packet"] is None
    assert any("truncated ownership" in x for x in v["notes"])


@pytest.mark.parametrize("n", [75, 79, 80, 88, 92])
def test_a_truncated_identity_block_is_unknown_not_half_read(n):
    v = D.parse(G93[:n])[0].to_view()
    assert v["ack_owner"] == "host" and v["last_host_packet"] is None and v["last_receipt"] is None
    assert any("truncated identity" in x for x in v["notes"])


def test_a_future_extension_is_ignored_and_noted():
    v = D.parse(G93 + b"\xAA" * 11)[0].to_view()
    assert v["record_bytes"] == 104 and v["extra_bytes_ignored"] == 11 and v["last_host_packet"]["vd_id"] == 0x1234
    assert any("newer extension" in n for n in v["notes"])


def test_unknown_valid_bits_are_ignored_but_reported():
    raw = bytearray(G93)
    raw[1:3] = (0x1FF | 0x8000).to_bytes(2, "big")
    v = D.parse(bytes(raw))[0].to_view()
    assert v["unknown_valid_bits"] == 0x8000 and v["role"] == "GATEWAY"


def test_clear_identity_valid_bits_hide_the_bytes_even_when_they_are_non_zero():
    raw = bytearray(G93)
    raw[1:3] = (0x1FF & ~(D.V_HOSTTX | D.V_RXACK)).to_bytes(2, "big")
    v = D.parse(bytes(raw))[0].to_view()
    assert v["last_host_packet"] is None and v["last_receipt"] is None


def test_no_receipt_heard_and_refused_packets_and_all_ack_results():
    v = D.parse(D.pack(**kw(rxack=(0xFF, 0, 0, 0xFFFFFFFF), host_pkt=(9, 6, 3, 1, 0x55))))[0].to_view()
    assert v["last_receipt"] == {"heard": False}
    hp = v["last_host_packet"]
    assert hp["queued"] is False and hp["result"] == "refused by the radio" and hp["refusal_code"] == 3 and hp["delivered"] is None
    for code, name in ((0, "ok"), (1, "duplicate"), (2, "rejected"), (7, None)):
        r = D.parse(D.pack(**kw(rxack=(code, 1, 0, 0xFFFFFFFF))))[0].to_view()["last_receipt"]
        assert r["result"] == name and r["result_code"] == code and r["age_ms"] is None


def test_a_non_vd_host_packet_has_no_message_id():
    hp = D.parse(D.pack(**kw(host_pkt=(4, 8, 0, 0, 0x9999))))[0].to_view()["last_host_packet"]
    assert hp["vd_type"] is None and hp["vd_id"] is None


def test_garbage_never_raises():
    import random
    rnd = random.Random(5)
    for _ in range(300):
        raw = bytes([1]) + bytes(rnd.randrange(256) for _ in range(rnd.randrange(0, 130)))
        d, why = D.parse(raw)
        assert (d is None) == bool(why)
        if d:
            d.to_view()


def test_the_documented_vectors_match_when_the_contract_is_in_the_tree():
    import pathlib
    for up in pathlib.Path(__file__).resolve().parents:
        f = up / "docs" / "protocol" / "GATEWAY_SESSION_V1.md"
        if f.exists():
            txt = f.read_text()
            if "01ff01020d" in txt:
                assert G93.hex() in txt                                        # the documented 93-byte vector is the one tested here
            return
    pytest.skip("contract document not in this tree")


def test_the_sdk_parser_agrees_on_the_93_byte_record_when_it_has_the_identity_block():
    gws = pytest.importorskip("m17link.gwsession")
    if not hasattr(gws, "REC_OWNER"):
        pytest.skip("this SDK predates PR #53")
    a, b = gws.parse_record(G93), D.parse(G93)[0]
    assert a.last_host_packet["vd_id"] == b.to_view()["last_host_packet"]["vd_id"] == 0x1234
    assert a.last_receipt["result"] == b.to_view()["last_receipt"]["result_code"]
