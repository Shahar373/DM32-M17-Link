# SPDX-License-Identifier: MIT
"""VD protocol: the Python mirror against the vectors that the C implementation writes. SIMULATION only."""
import json
import pathlib
import random
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "host/sdk/python"))

import pytest  # noqa: E402

from m17link import vdata as V  # noqa: E402

VEC = json.loads((ROOT / "tests/vectors/m17l_vd_vectors.json").read_text())


def test_crc():
    assert V.crc16(b"123456789") == VEC["crc_123456789"]


@pytest.mark.parametrize("v", VEC["vectors"], ids=lambda v: v["name"])
def test_vectors(v):
    m = V.Message(v["type"], bytes.fromhex(v["body"]), v["id"], v["flags"], v["dst"])
    raw = m.encode()
    assert raw.hex() == v["encoded"]
    d = V.decode(raw)
    assert (d.type, d.body, d.id, d.flags, d.dst) == (m.type, m.body, m.id, m.flags & ~(V.F_ACKREQ if m.type == V.ACK else 0), m.dst)
    assert [s.hex() for s in V.slots_for(raw)] == v["slots"]
    rx = V.SlotReceiver()
    got = [rx.push(0x123, bytes.fromhex(s), 0) for s in v["slots"]]
    assert got[-1][0] is not None and got[-1][0].encode() == raw
    if v["name"] == "linktest":
        assert V.linktest(5, 123456, 16).encode() == raw
        assert V.linktest_errors(d) == (0, 128)


def test_builders():
    m = V.decode(V.Message.text("שלום 73", id=0xABCD, dst=0x654321, ack=True).encode())
    assert m.to_dict() == {"type": "text", "id": 0xABCD, "ackreq": True, "dst": 0x654321, "text": "שלום 73"}
    lat, lon, alt = V.decode(V.Message.location(32.1234567, 34.8765432, -12, id=7).encode()).as_location()
    assert (round(lat, 7), round(lon, 7), alt) == (32.1234567, 34.8765432, -12)
    assert V.decode(V.Message.battery(7412, 63, True).encode()).as_battery() == (7412, 63, True)
    assert V.decode(V.Message.telemetry([(1, -42), (200, 123456789)]).encode()).as_telemetry() == [(1, -42), (200, 123456789)]
    assert V.decode(V.Message.ack(5, V.ACK_DUP, dst=0x123).encode()).as_ack() == (5, V.ACK_DUP)
    with pytest.raises(V.VDError):
        V.Message.text("x" * 81).encode()
    with pytest.raises(V.VDError):
        V.Message(V.TEXT, b"bad\xc3").encode()
    with pytest.raises(V.VDError):
        V.Message.location(91.0, 0.0).encode()


def test_stream_and_dedup():
    raws = [V.Message.text("first message spanning slots", id=1).encode(), V.Message.text("two", id=2).encode()]
    rx = V.SlotReceiver()
    new = dups = 0
    slots = list(V.slot_stream(raws, repeats=2)) + [V.IDLE_SLOT] * 3
    for i, s in enumerate(slots):
        m, dup = rx.push(0x42, s, i * 40, lost=(i == 1))
        if m is not None:
            dups += dup
            new += not dup
    assert new == 2 and dups == 1 and rx.counts["lost_breaks"] == 1
    # anonymous source never filtered; another source is not a duplicate
    raw = raws[1]
    assert rx.message(0, raw, 0) == rx.message(0, raw, 0)
    assert rx.message(0x99, raw, 0)[1] is False


def test_fuzz():
    rnd = random.Random(7)
    rx = V.SlotReceiver()
    for _ in range(20000):
        b = bytes(rnd.getrandbits(8) for _ in range(rnd.randrange(0, 120)))
        if b and rnd.random() < 0.5:
            b = bytes([V.MAGIC]) + b[1:]
        try:
            m = V.decode(b)
            assert len(m.body) <= V.BODY_MAX
        except V.VDError:
            pass
        s = bytes([rnd.getrandbits(8) | (0x80 if rnd.random() < 0.5 else 0)]) + bytes(rnd.getrandbits(8) for _ in range(7))
        rx.push(rnd.randrange(3), s, 0, lost=rnd.random() < 0.05)
        assert len(rx.buf) <= V.MSG_MAX
