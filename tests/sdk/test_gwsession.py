# SPDX-License-Identifier: MIT
"""Gateway session v1 (docs/protocol/GATEWAY_SESSION_V1.md): the read-only GET_DEVICE record, its SDK parser and the
host-side simulation of the safe-handling rules. HOST / SIMULATION only: nothing here touches a radio.
  python -m pytest -q tests/sdk/test_gwsession.py
"""
import pathlib
import re
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "host/sdk/python"))
from m17link import gwsession as G  # noqa: E402
from m17link import kiss as K  # noqa: E402
from m17link.tnc_sim import SimConfig, SimulatedTNC  # noqa: E402

# The same vector tests/unit/test_m17link_role.c checks byte for byte against the firmware encoder
GOLD = ('0101ff01020d0100001b7f0000a1b2c3d4000009c40000000100000002000000030000000400000005000000060000000700'
        '000008000000090000000a0000000b000300020102030005070800011234011234aabbccddeeff00000320')


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def make(**kw):
    ck = Clock()
    tnc = SimulatedTNC(SimConfig(device_status=True, session_timeout_s=30.0, **kw), clock=ck)
    return tnc, ck


def send(tnc, opcode, seq=1):
    """One control request through the radio's KISS decoder; returns the control answers."""
    tnc.write(K.Control(opcode, seq).frame())
    dec = K.Decoder()
    out = []
    for f in dec.feed(tnc.read()):
        c = K.Control.parse(f.payload)
        if c is not None:
            out.append(c)
    return out


def device(tnc):
    for c in send(tnc, K.OP_GET_DEVICE):
        if c.opcode == (K.OP_GET_DEVICE | 0x80):
            return G.parse_record(c.args)
    return None


def arm(tnc):
    send(tnc, K.OP_TX_ARM_REQUEST, 2)
    assert tnc.operator_confirm() and tnc.armed


def test_cap_bit_and_opcode_match_the_header():
    hdr = (ROOT / "host/kiss/include/m17link/kiss.h").read_text()
    m = re.search(r"#define\s+M17L_CAP_DEVICE_STATUS\s+\(1u\s*<<\s*(\d+)\)", hdr)
    assert m and int(m.group(1)) == 13 and K.CAP_DEVICE_STATUS == 1 << 13
    m = re.search(r"M17L_OP_GET_DEVICE\s*=\s*0x([0-9A-Fa-f]+)", hdr)
    assert m and int(m.group(1), 16) == 0x0A == K.OP_GET_DEVICE
    taken = [K.CAP_GATEWAY_META, K.CAP_SESSION_HOLD, K.CAP_RELIABLE]
    assert all(K.CAP_DEVICE_STATUS & c == 0 for c in taken)


def test_golden_record_parses_and_repacks():
    s = G.parse_record(bytes.fromhex(GOLD))
    assert s.role == G.ROLE_GATEWAY and s.role_name == "GATEWAY" and s.tx_authorized
    assert s.session and not s.held and s.channel == "receiving" and s.caps == 0x1B7F
    assert s.last_heard == (0xA1B2C3D4, 2500) and s.declared_host_role == 1
    assert s.counters["tx_streams"] == 5 and s.counters["err_protocol"] == 11
    assert (s.role_switches, s.rights_dropped) == (3, 2)
    assert s.receipt_owner == "host" and s.link_name == "degraded" and s.link_why == 3 and s.host_role_lost == 5
    assert s.last_host_packet == {"packet_id": 7, "result": 8, "refusal": 0, "vd_type": 1, "vd_id": 0x1234}
    assert s.last_receipt == {"acked_id": 0x1234, "result": 1, "src": 0xAABBCCDDEEFF, "age_ms": 800}
    again = G.pack_record(s.valid, s.role, s.auth, G.F_SESSION | G.F_BUSY | G.F_RX, s.host_role, s.caps,
                          s.last_rx_src, s.last_rx_age_ms, s.counters, s.role_switches, s.rights_dropped,
                          s.ack_owner, s.link, s.link_why, s.host_role_lost,
                          (s.host_pkt_id, s.host_pkt_result, s.host_pkt_refusal, s.host_pkt_vd_type, s.host_pkt_vd_id),
                          (s.rxack_result, s.rxack_id, s.rxack_src, s.rxack_age_ms))
    assert again.hex() == GOLD


def test_unknown_stays_unknown():
    s = G.parse_record(bytes.fromhex(GOLD))
    s.valid = 0
    assert s.channel is None and s.last_heard is None and s.declared_host_role is None


def test_other_versions_and_short_records_are_refused():
    b = bytearray.fromhex(GOLD)
    assert G.parse_record(bytes(b[:G.REC_CORE - 1])) is None
    b[0] = 2
    assert G.parse_record(bytes(b)) is None
    assert G.parse_record(bytes.fromhex(GOLD) + b"\x00\x00") is not None      # additive growth within v1


def test_only_armed_is_authorization():
    for auth in (G.AUTH_NONE, G.AUTH_ASKED, G.AUTH_INHIBITED, G.AUTH_NO_SESSION):
        r = G.pack_record(0, 0, auth, 0, 0, 0, 0, G.AGE_UNKNOWN, {}, 0, 0)
        assert not G.parse_record(r).tx_authorized


def test_sim_reports_handheld_and_arms_nothing():
    tnc, _ = make()
    assert not tnc.session_open()                                   # before the host's first frame
    s = device(tnc)                                                 # the question itself is the first frame
    assert s.role == G.ROLE_HANDHELD and s.session and s.auth != G.AUTH_ARMED
    assert not tnc.armed and not tnc.arm_pending                    # reading changes nothing


def test_role_switch_drops_rights_and_does_not_rearm():
    tnc, ck = make()
    arm(tnc)
    assert device(tnc).auth == G.AUTH_ARMED
    assert tnc.set_role(G.ROLE_GATEWAY)
    s = device(tnc)
    assert s.role == G.ROLE_GATEWAY and s.auth != G.AUTH_ARMED and s.rights_dropped == 1 and not tnc.armed
    assert not tnc.set_role(7)                                       # an invalid role changes nothing
    assert device(tnc).role == G.ROLE_GATEWAY


def test_silent_host_loses_the_session_and_reconnecting_does_not_restore_rights():
    tnc, ck = make()
    arm(tnc)
    ck.t += 31.0                                                     # Pi reboot, cable removed, host crash: it is silent
    tnc.poll()
    assert not tnc.armed
    s = device(tnc)                                                  # the host is back and asks
    assert s.session and s.auth != G.AUTH_ARMED and not tnc.armed    # back, and still not authorized


def test_last_heard_age_and_channel():
    tnc, ck = make()
    tnc.hear(0x1234)
    ck.t += 2.5
    tnc.channel_busy = True
    s = device(tnc)
    assert s.last_heard[0] == 0x1234 and 2400 <= s.last_heard[1] <= 2600 and s.channel == "busy"


def test_a_radio_without_the_opcode_answers_unknown_opcode():
    tnc = SimulatedTNC(SimConfig(device_status=False))
    cs = send(tnc, K.OP_GET_DEVICE)
    assert cs and cs[0].opcode == 0xFF


def test_an_older_radio_sends_the_first_record_and_the_new_fields_are_unknown():
    old = bytes.fromhex(GOLD)[:G.REC_CORE]                      # firmware from before the ownership block
    s = G.parse_record(old)
    assert s is not None and s.role == G.ROLE_GATEWAY and s.tx_authorized
    assert not s.known(G.V_OWNER) and s.receipt_owner is None and s.link_name is None   # UNKNOWN, not "radio"


def test_receipt_owner_follows_the_hosts_declaration_and_returns_to_the_radio():
    tnc, ck = make()
    send(tnc, K.OP_GET_INFO, 1)                                  # no declaration: the host is a plain host
    assert device(tnc).receipt_owner == "radio"
    tnc.write(K.Control(K.OP_GET_INFO, 2, bytes([1])).frame()); tnc.read()   # declares the gateway role
    s = device(tnc)
    assert s.receipt_owner == "host" and s.host_role == 1 and s.link_name == "degraded" and s.link_why & G.LINKWHY_MISMATCH
    tnc.set_role(G.ROLE_GATEWAY)
    s = device(tnc)
    assert s.link_name == "connected" and s.receipt_owner == "host" and s.auth != G.AUTH_ARMED
    ck.t += 31.0                                                 # Pi reboot, crash, cable out
    tnc.poll()
    s = device(tnc)                                              # the host is back, without declaring
    assert s.receipt_owner == "radio" and s.host_role_lost == 1 and s.auth != G.AUTH_ARMED and not tnc.armed


def test_the_documented_vectors_are_the_tested_vectors():
    doc = (ROOT / "docs/protocol/GATEWAY_SESSION_V1.md").read_text()
    assert GOLD in doc and GOLD[:G.REC_CORE * 2] in doc
    assert len(GOLD) // 2 == G.REC_LEN
    assert GOLD[:G.REC_OWNER * 2] in doc          # the 74-byte form an older radio sends


def test_a_74_byte_record_leaves_the_identity_unknown():
    s = G.parse_record(bytes.fromhex(GOLD)[:G.REC_OWNER])
    assert s.receipt_owner == "host" and s.last_host_packet is None and s.last_receipt is None


def test_the_host_message_id_is_preserved_and_a_refusal_is_reported():
    tnc, ck = make()
    vd = bytes([0xD1, 1, 1, 0x12, 0x34, 2]) + b"hi"
    assert device(tnc).last_host_packet is None                 # nothing sent yet
    tnc._tx_packet(tnc._lsf("@ALL", False, 1), b"\x00" + vd)    # not armed: refused, and the id is still reported
    p = device(tnc).last_host_packet
    assert p["vd_type"] == 1 and p["vd_id"] == 0x1234 and p["result"] == 6 and p["refusal"] == 1
    arm(tnc)
    tnc._tx_packet(tnc._lsf("@ALL", False, 1), b"\x00" + vd)
    p2 = device(tnc).last_host_packet
    assert p2["result"] == 8 and p2["vd_id"] == 0x1234 and p2["packet_id"] == p["packet_id"] + 1   # queued, not "aired"
    tnc._tx_packet(tnc._lsf("@ALL", False, 1), b"\x00hello")                                   # not a VD message
    assert device(tnc).last_host_packet["vd_type"] == 0
    tnc.hear_ack(0xAB, 0x1234, 0)
    ck.t += 2.0
    r = device(tnc).last_receipt
    assert r["acked_id"] == 0x1234 and r["result"] == 0 and r["src"] == 0xAB and 1900 <= r["age_ms"] <= 2100
