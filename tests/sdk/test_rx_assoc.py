# SPDX-License-Identifier: MIT
"""RC2.3 C5: receive event ids (docs/protocol/KISS_INTERFACE.md 2.4.1) and the association of a level with its packet.
HOST only. Every level here is SYNTHETIC."""
from __future__ import annotations

import random

import pytest

from m17link import kiss as K
from m17link.bearer import make_lsf
from m17link.client import KissClient, RxPacket
from m17link.rx_assoc import KEEP_S, TABLE_MAX, WAIT_S, RxAssociator

A, B, GW = "4X1XYZ", "4X1ABC", "4Z5GW"


class Rig:
    def __init__(self):
        self.t, self.got = 100.0, {}
        self.a = RxAssociator(self.answer, clock=lambda: self.t, wall=lambda: 1000.0 + self.t)

    def answer(self, token, sig):
        assert token not in self.got, "a packet is answered once"
        self.got[token] = sig

    def why(self, token):
        return self.got[token].reason if token in self.got else None

    def packet(self, token, p):
        self.a.packet(p, token)

    def meta(self, p, rssi=-80, **kw):
        self.a.meta(meta(p, rssi, **kw))


def pkt(eid, data=b"\x80hello", src=A):
    return RxPacket(1, data, make_lsf(GW, src, 0), True, eid)


def meta(p, rssi=-80, basis=K.RSSI_ESTIMATED, age=10, eid=None, kind=K.META_PACKET, ident=True):
    i = K.MetaId(p.event_id if eid is None else eid, K.crc16(p.data), int.from_bytes(p.lsf[28:30], "big"), basis, age)
    return K.RxMeta(0, kind, 0, rssi, None, 0, True, False, i if ident else None)


@pytest.fixture
def r():
    return Rig()


# ---- the wire --------------------------------------------------------------------------------------------------------------
def wire(p, eid):
    crc = K.crc16(p.data)
    return p.lsf + p.data + crc.to_bytes(2, "big") + (b"" if eid is None else K.event_tail(p.lsf, crc, eid))


def test_the_firmwares_own_bytes(r):
    """The example of KISS_INTERFACE.md 2.4.1, written by m17link_port.c in the host harness (tools/rc23/fw_rx.py)."""
    w = bytes.fromhex("0000129f4cdf0000a299b2df00000000000000000000000000000000ffa5"
                      "00d1090000080c12cd63c66903f7b9003fd004b6bf807be100019a0f")
    body, eid = K.split_event(w)
    assert eid == 1 and body == w[:-5] and K.event_tail(w[:30], 0x807B, 1) == w[-5:]
    m = K.parse_rx_meta(K.Control.parse(bytes.fromhex("4d31374c0140000101a9ff0005010001807bffa502000a8183")))
    assert m.ident == K.MetaId(1, 0x807B, 0xFFA5, K.RSSI_ESTIMATED, 10)
    r.packet("p", RxPacket(1, body[30:-2], body[:30], True, eid))
    r.a.meta(m)
    assert r.got["p"].rssi_dbm == -87


def test_the_tail_is_cut_only_when_every_check_agrees():
    p = pkt(0x1234)
    w = wire(p, 0x1234)
    assert K.split_event(w) == (w[:-5], 0x1234)
    assert K.split_event(wire(p, None)) == (wire(p, None), None)
    for i in range(len(w)):                                      # any damaged byte: never an event id
        bad = bytearray(w)
        bad[i] ^= 0x10
        out, eid = K.split_event(bytes(bad))
        assert eid is None or i < K.LSF_LEN - 2, i               # LSF bytes are covered by the LSF's own CRC (client.py)
        assert out == (bytes(bad) if eid is None else bytes(bad[:-5]))


def test_an_ordinary_packet_is_never_cut():
    rng = random.Random(5)
    for _ in range(20000):                                       # packets whose data has the tag where a tail would have it
        d = bytearray(rng.randbytes(rng.randint(8, 40)))
        d[-3] = K.EVENT_TAG
        w = wire(pkt(None, bytes(d)), None)
        assert K.split_event(w) == (w, None)


def test_meta_round_trip_and_what_is_refused():
    m = meta(pkt(0xBEEF), -91, age=None)
    c = K.Control.parse(m.pack())
    assert len(c.args) == 18 and K.parse_rx_meta(c) == m
    old = K.parse_rx_meta(K.Control(K.OP_RX_META, 0, c.args[:5] + b"\x01"))
    assert old.ident is None and not old.ident_bad and old.rssi_dbm == -91
    for bad in (c.args[:-1], c.args[:6], c.args[:6] + b"\x02" + c.args[7:], c.args[:8] + b"\x00" + c.args[9:]):
        x = K.parse_rx_meta(K.Control(K.OP_RX_META, 0, bad))
        assert x.ident is None and x.ident_bad                   # announced, but short, of another version or damaged
    assert K.parse_rx_meta(K.Control(K.OP_RX_META, 0, c.args + b"later")).ident == m.ident


def test_the_client_reads_both_kinds_of_frame():
    c = KissClient.__new__(KissClient)
    got = []
    c._put = got.append
    from m17link.client import ClientStats
    c.stats = ClientStats()
    p = pkt(7)
    for w in (wire(p, 7), wire(p, None)):
        c._dispatch(K.Frame(K.PORT_FULL, K.CMD_DATA, w))
    assert [(x.data, x.lsf, x.crc_ok, x.event_id) for x in got] == [(p.data, p.lsf, True, 7), (p.data, p.lsf, True, None)]


# ---- right association ---------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("meta_first", [False, True])
def test_the_measurement_goes_to_its_packet_in_either_order(r, meta_first):
    p = pkt(1)
    steps = [lambda: r.packet("p", p), lambda: r.meta(p, -73, age=40)]
    for s in reversed(steps) if meta_first else steps:
        s()
    g = r.got["p"]
    assert (g.rssi_dbm, g.basis, g.reason) == (-73, "estimated", "matched") and g.measured_at == pytest.approx(1099.96)


def test_interleaved_senders_and_reordered_metas(r):
    ps = [pkt(i, src=s) for i, s in enumerate((A, B, A, B))]
    for i, p in enumerate(ps):
        r.packet(i, p)
    for i in (3, 0, 2, 1):
        r.meta(ps[i], -60 - i)
    assert [r.got[i].rssi_dbm for i in range(4)] == [-60, -61, -62, -63]


def test_identical_packets_stay_apart(r):
    """The same bytes twice (a repeated VD id is that, too): the same CRCs, only the event id differs."""
    r.packet("first", pkt(10))
    r.packet("second", pkt(11))
    r.meta(pkt(11), -90)
    r.meta(pkt(10), -50)
    assert (r.got["first"].rssi_dbm, r.got["second"].rssi_dbm) == (-50, -90)


def test_basis_is_kept_and_a_raw_reading_is_not_dbm(r):
    for i, basis in enumerate((K.RSSI_RAW, K.RSSI_ESTIMATED, K.RSSI_CALIBRATED)):
        r.packet(i, pkt(i))
        r.meta(pkt(i), -70, basis=basis)
    assert (r.got[0].rssi_dbm, r.got[0].raw, r.why(0)) == (None, -70, "raw_only")
    assert [r.got[i].basis for i in range(3)] == ["raw", "estimated", "calibrated"] and r.got[2].rssi_dbm == -70


# ---- unknown, never a guess -------------------------------------------------------------------------------------------------
def test_a_lost_meta_is_not_replaced_by_the_next_one(r):
    r.packet("a", pkt(1))
    r.packet("b", pkt(2))
    r.meta(pkt(2), -55)
    r.t += WAIT_S
    r.a.expire()
    assert r.why("a") == "no_meta" and r.got["b"].rssi_dbm == -55
    r.meta(pkt(1), -44)                                          # too late: used, and given to nobody
    r.packet("c", pkt(3))
    assert r.why("c") is None and r.got["a"].rssi_dbm is None


def test_a_lost_packet_leaves_its_meta_unused(r):
    r.meta(pkt(1), -44)
    r.packet("b", pkt(2))
    r.t += KEEP_S
    r.a.expire()
    assert r.why("b") == "no_meta" and r.a.counters["meta_without_packet"] == 1 and len(r.a) == 0


def test_duplicates(r):
    p = pkt(1)
    r.packet("a", p)
    r.packet("soon", p)
    r.meta(p, -70)
    r.meta(p, -70)
    r.packet("again", p)
    assert r.got["a"].rssi_dbm == -70 and r.why("soon") == r.why("again") == "duplicate" and r.a.counters["meta_repeated"] == 1


@pytest.mark.parametrize("other", [pkt(1, b"\x80other"), pkt(1, src=B)])
def test_an_id_collision_spoils_the_id(r, other):
    """Same event id, another packet (its data, or only its sender): nobody gets a level, also not later."""
    r.packet("a", pkt(1))
    r.meta(other, -40)
    r.meta(pkt(1), -70)
    r.packet("b", other)
    assert r.why("a") == r.why("b") == "conflict"
    r2 = Rig()
    r2.packet("a", pkt(1))
    r2.packet("b", other)
    r2.meta(pkt(1), -70)
    assert r2.why("a") == r2.why("b") == "conflict"


def test_two_different_levels_for_one_packet(r):
    r.meta(pkt(1), -70)
    r.meta(pkt(1), -71)
    r.packet("a", pkt(1))
    assert r.why("a") == "conflict"


def test_wraparound_meets_an_empty_slot(r):
    r.packet("old", pkt(0xFFFF))
    r.meta(pkt(0xFFFF), -70)
    r.packet("zero", pkt(0))
    r.meta(pkt(0), -71)
    r.meta(pkt(5), -30)                                          # its packet was lost
    r.t += KEEP_S                                                # 65536 packets take hours; ids live two seconds
    r.packet("new", pkt(5))
    r.t += WAIT_S
    r.a.expire()
    assert r.got["zero"].rssi_dbm == -71 and r.why("new") == "no_meta"


def test_stale_unknown_and_unmeasured(r):
    cases = [(dict(age=2001), "stale"), (dict(age=None), "stale"), (dict(rssi=None), "not_measured"),
             (dict(basis=K.RSSI_UNKNOWN), "not_measured"), (dict(basis=9), "not_measured")]
    for i, (kw, why) in enumerate(cases):
        r.packet(i, pkt(i))
        r.meta(pkt(i), **({"rssi": -70} | kw))
        assert r.why(i) == why and r.got[i].rssi_dbm is None


def test_older_firmware_and_stream_metas_never_match(r):
    r.packet("old", pkt(None))
    r.packet("a", pkt(1))
    r.meta(pkt(1), ident=False)
    r.meta(pkt(1), kind=K.META_STREAM_END)
    assert r.why("old") == "unsupported" and r.why("a") is None and r.a.counters["meta_without_id"] == 1


def test_a_reset_separates_before_from_after(r):
    r.packet("before", pkt(1))
    r.meta(pkt(2), -40)
    r.a.reset()
    r.packet("after", pkt(2))                                    # the restarted radio counts from the start again
    r.t += WAIT_S
    r.a.expire()
    assert r.why("before") == "link_reset" and r.why("after") == "no_meta"


def test_bounded_under_sustained_reception(r):
    n = 50_000
    for i in range(n):
        r.packet(i, pkt(i & 0xFFFF))                             # no RX_META ever, faster than anything expires
        assert len(r.a) <= TABLE_MAX
        r.t += 0.001
    r.t += 10
    r.a.expire()
    assert len(r.a) == 0 and len(r.got) == n and {g.rssi_dbm for g in r.got.values()} == {None}


def test_random_faults_never_give_a_wrong_level():
    """Loss, repeats, reordering, identical payloads and restarts at once: a level is this reception's own, or unknown."""
    rng, matched = random.Random(9), 0
    for run in range(200):
        r, q = Rig(), []
        for i in range(60):
            p = pkt(i, bytes([0x80, rng.randrange(3)]), rng.choice((A, B)))
            for what in ("packet", "meta"):
                for _ in range(rng.choice((0, 1, 1, 1, 1, 2))):
                    q.append((i * 0.04 + rng.random() * 0.2, what, i, p))
        n = 0
        for t, what, i, p in sorted(q, key=lambda x: x[0]):
            r.t = 100 + t
            if what == "packet":
                n += 1
                r.packet((i, n), p)
            else:
                r.meta(p, -20 - i)
        r.t += 10
        r.a.expire()
        assert len(r.got) == n
        for (i, _), g in r.got.items():
            assert g.rssi_dbm in (None, -20 - i)
        matched += r.a.counters["matched"]
    assert matched > 5000
