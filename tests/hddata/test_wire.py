# SPDX-License-Identifier: MIT
"""HOST. The wire codec against the research implementation, its golden vectors, and bad input."""
import json
import random

import numpy as np
import pytest
from conftest import ROOT
from hdlab import hdproto as H
from m17link_hd import wire as W

ME, YOU = 0x00001E8C2D1A, 0x0000012F34AB
VEC = json.loads((ROOT / "research/m17link-hd-voice-data/vectors/hd_v1.json").read_text())


def data(mcs, n=20, block=0, seed=1):
    r = random.Random(seed)
    size = (block * 88 + n) * W.MCS[mcs] - 5
    f = {i: r.randbytes(W.MCS[mcs]) for i in range(n)}
    f[n - 1] = f[n - 1][:-5]
    return W.Data(YOU, ME, 0xBEEF, mcs, block, n, size, 0x12345678, f)


def soft(frames):
    return [(f.kind, W.hard_llr(f.coded)) for f in frames]


MESSAGES = [data(1), data(2), data(3), data(3, 1), data(2, 88), data(1, 7, 3),
            W.Ack(YOU, ME, 1, 2, 5, got=frozenset({0, 1, 7, 8, 40, 87})), W.Ack(YOU, ME, 1, 1, 0), W.Ack(YOU, ME, 2, 3, 0, W.COMPLETE, crc=0xDEADBEEF),
            W.Ack(YOU, ME, 3, 3, 0, W.NOT_SEEN, memory_s=100000), W.Ack(YOU, ME, 3, 3, 0, W.REFUSED, reason=W.R_BUSY),
            *(W.Control(YOU, ME, 9, op, 2, 77) for op in (W.QUERY, W.CANCEL, W.CAPS))]


def test_crc_and_whitening_vectors():
    b = b"123456789"
    assert W.crc16(int.from_bytes(b, "big"), 72) == VEC["crc16_check"]["crc"]
    assert np.packbits(W.WHITE).tobytes().hex() == VEC["whitening"]
    assert {k: f"{v:04X}" for k, v in W.SYNC.items()} == VEC["sync"]


def test_golden_frames_of_the_research():
    """The data header, ack, and data frames of hd_v1.json, coded here from their information bits."""
    n = 0
    for f in VEC["frames"]:
        bits = {"header": 240}.get(f["symbols"][:4] == "57df" and "header" or "", None)
        if bits is None:
            continue
        info = int(f["info"], 16)
        assert W.code(info, 240).hex() == f["symbols"][4:], f["name"]
        assert W.decode(W.hard_llr(bytes.fromhex(f["symbols"][4:])), 240) == [info]
        n += 1
    assert n >= 2


@pytest.mark.parametrize("m", MESSAGES, ids=lambda m: type(m).__name__)
def test_same_symbols_as_the_research(m):
    if isinstance(m, W.Data):
        meta = {"block_frames": m.block_frames, "bytes": m.size}
        want = H.data_burst(m.dst, m.src, m.session, m.mcs, m.block, m.frames, meta, H.F_ACK_REQ, m.crc)
    elif isinstance(m, W.Control):
        want = H.control_burst(m.dst, m.src, m.session, m.op, bytes([m.block]) + bytes(7) + m.crc.to_bytes(4, "big"))
    else:
        v = m.crc if m.flags & W.COMPLETE else m.memory_s if m.flags & W.NOT_SEEN else 0
        got = {7 - b for b in range(8) if m.reason >> b & 1} if m.flags & W.REFUSED else m.got      # the reason byte lies where the bitmap begins
        want = H.ack_burst(m.dst, m.src, m.session, m.mcs, m.block, got, m.flags, v)
    f = W.encode(m)
    got = W.symbols(f)
    assert np.array_equal(got, want)
    assert len(got) / 4800 == pytest.approx(W.air_s(len(f)))


@pytest.mark.parametrize("m", MESSAGES, ids=lambda m: type(m).__name__)
def test_round_trip(m):
    assert W.decode_burst(soft(W.encode(m)), ME) == m
    assert W.decode_burst(soft(W.encode(m)), ME + 1) is None


def test_one_header_is_enough_and_none_is_not():
    f = soft(W.encode(MESSAGES[0]))
    assert W.decode_burst(f[1:], ME) == MESSAGES[0]
    assert W.decode_burst([(W.S_HEADER, np.zeros(368)), *f[1:]], ME) == MESSAGES[0]
    assert W.decode_burst(f[2:], ME) is None and W.decode_burst([], ME) is None


def test_two_bad_headers_add_up():
    """At a noise where most single headers are lost, the two together are mostly read."""
    f, rng = W.hard_llr(W.encode(MESSAGES[0])[0].coded), np.random.default_rng(3)
    one = two = 0
    for _ in range(60):
        a, b = (f + rng.normal(0, .8, 368) for _ in range(2))
        one += W.decode_burst([(1, a)], ME) is not None
        two += W.decode_burst([(1, a), (1, b)], ME) is not None
    assert two > 50 and two > one + 10, (one, two)


def test_a_damaged_frame_is_missing_not_wrong():
    m, rng = data(3, 40), np.random.default_rng(1)
    f = soft(W.encode(m))
    bad = set(range(0, 40, 3))
    for i in bad:
        f[2 + i] = (2, rng.normal(0, 1, 368))
    g = W.decode_burst(f, ME)
    assert set(g.frames) == set(range(40)) - bad and all(g.frames[i] == m.frames[i] for i in g.frames)


def test_frames_of_another_session_or_block_do_not_count():
    a, b = data(3), W.replace(data(3, seed=2), session=5)
    c = data(3, 20, 1)
    f = soft(W.encode(a))
    assert W.decode_burst(f[:2] + soft(W.encode(b))[2:] + soft(W.encode(c))[2:], ME).frames == {}


@pytest.mark.parametrize("change", [{"size": 0}, {"size": 1 << 31}, {"block": 1}, {"block_frames": 88}, {"block_frames": 0}])
def test_headers_that_contradict_themselves(change):
    assert W.decode_burst(soft(W.encode(W.replace(data(3), **change))), ME) is None


def test_random_input_never_decodes():
    rng = np.random.default_rng(7)
    for _ in range(30):
        assert W.decode_burst([(1, rng.normal(0, 1, 368)), (1, rng.normal(0, 1, 368))] + [(2, rng.normal(0, 1, 368))] * 3) is None


def test_bounds():
    for m in (W.replace(MESSAGES[0], dst=0), W.replace(MESSAGES[0], src=1 << 48), W.replace(MESSAGES[0], session=1 << 16),
              W.replace(MESSAGES[0], frames={88: b"x"}), W.replace(MESSAGES[0], frames={0: bytes(35)})):
        with pytest.raises(ValueError):
            W.encode(m)
