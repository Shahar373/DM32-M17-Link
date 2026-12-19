# SPDX-License-Identifier: MIT
"""GET_DEVICE record parser: the contract's golden vectors (docs/protocol/GATEWAY_SESSION_V1.md section 3). HOST."""
from __future__ import annotations

import pytest

from m17link_vgw.radio.dm32 import devstatus as D

FULL = bytes.fromhex("01007f01020d0100001b7f0000a1b2c3d4000009c40000000100000002000000030000000400000005000000060000000700000008000000090000000a0000000b000300020102030005")


def test_the_full_golden_record():
    d, why = D.parse(FULL)
    v = d.to_view()
    assert why == "" and len(FULL) == D.REC_LEN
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
