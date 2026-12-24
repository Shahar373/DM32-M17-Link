# SPDX-License-Identifier: MIT
import json
import subprocess
import sys

import numpy as np
import pytest

import alink
from alink import native
from alink.frames import FRAMES, DataFrame, Robust, bits_to_levels, crc6

V = json.loads((alink.HERE / "vectors" / "alink.json").read_text())


@pytest.fixture(scope="module")
def c():
    try:
        return native.lib()
    except FileNotFoundError as e:
        pytest.skip(str(e))


def bits(h):
    return np.unpackbits(np.frombuffer(bytes.fromhex(h), np.uint8))


@pytest.mark.parametrize("key", [k for k, f in FRAMES.items() if isinstance(f, Robust)])
def test_frames_fill_184_symbols_and_survive_noise(key):
    f, r = FRAMES[key], np.random.default_rng(1)
    v, s = r.integers(0, 2, (20, f.voice)).astype(np.uint8), r.integers(0, 2, (20, 16)).astype(np.uint8)
    x = f.encode(v, s)
    assert x.shape == (20, 184) and set(np.unique(x)) <= ({-3., 3.} if f.two else {-3., -1., 1., 3.})
    v2, s2, _, ok = f.decode(x + r.normal(0, .5, x.shape))
    assert ok.all() and (v2 == v).all() and (s2 == s).all()


def test_crc6_finds_every_single_and_double_error():
    b = np.random.default_rng(2).integers(0, 2, 40).astype(np.uint8)
    w = np.concatenate([b, crc6(b)[0]])
    e = [x for i in range(46) for x in (w ^ (np.arange(46) == i), *(w ^ (np.arange(46) == i) ^ (np.arange(46) == j) for j in range(i)))]
    e = np.array(e, np.uint8)
    assert (crc6(e[:, :40]) != e[:, 40:]).any(1).all()


def test_vectors_are_current():
    assert subprocess.run([sys.executable, str(alink.HERE / "vectors" / "make.py"), "--check"]).returncode == 0


def test_c_frame_matches_vectors(c):
    for x in V["lr_mbe2400"]:
        d = native.encode(int(x["sig"], 16), bytes.fromhex(x["voice"]))
        assert "".join(map(str, d)) == x["dibits"]
        assert native.decode(np.array([1., 3., -1., -3.])[d]) == (True, int(x["sig"], 16), bytes.fromhex(x["voice"]), 0)


def test_c_decoder_is_as_good_as_the_reference(c):
    """Integer soft values may cost a little, not a lot: at a noise where a third of the frames fail."""
    f, r = FRAMES["mbe24r3"], np.random.default_rng(3)
    v, s = r.integers(0, 2, (400, 96)).astype(np.uint8), r.integers(0, 2, (400, 16)).astype(np.uint8)
    y = f.encode(v, s) + r.normal(0, 1.5, (400, 184))
    v2, _, _, ok = f.decode(y)
    ref = (ok & (v2 == v).all(1)).mean()
    got = [native.decode(q) for q in y]
    mine = np.mean([g[0] and g[2] == np.packbits(a).tobytes() for g, a in zip(got, v)])
    assert .2 < ref < .95 and mine > ref - .05


def test_robust_data_frame():
    D, r = DataFrame(), np.random.default_rng(4)
    for x in V["robust_data"]:
        assert "".join(map(str, D.bits(x["index"], bytes.fromhex(x["payload"]), 0x5A3C).astype(int))) == x["bits"]
    lv = bits_to_levels(D.bits(9, b"position", 0x5A3C) if D.payload == 8 else D.bits(9, b"positio", 0x5A3C), True)
    assert D.decode_llr(lv, 0x5A3C) == (9, b"positio") and D.decode_llr(lv, 0x5A3D) is None
    assert D.decode_llr(-lv, 0x5A3C) is None
    noisy = [lv + r.normal(0, 5.5, 184) for _ in range(8)]             # hopeless alone, clear together
    assert sum(D.decode_llr(x, 0x5A3C) is not None for x in noisy) == 0 and D.decode_llr(sum(noisy), 0x5A3C) == (9, b"positio")


def test_c_controller_matches_vectors(c):
    a, b = native.Lk(), native.Lk()
    c.lk_init(a), c.lk_init(b)
    for x in V["controller_b"]:
        t = x["t_s"] * 1000
        c.lk_heard(a, x["frames"], x["hd_lost_256"], x["holes"], t)
        w = c.lk_say(a, t + 15000)
        assert ("LR", "HD")[w >> 10] == x["want"] and w >> 5 & 3 == x["seq"] and w >> 3 & 3 == 1
        if x["peer_asks"]:                  # the peer says it at once
            v = ("LR", "HD").index(x["peer_asks"]) << 7 | 1 << 4
            assert sum(bool(c.lk_take(b, v << 3 | k, t)) for k in range(8)) == 1     # one of eight check values is right
        assert ("LR", "HD")[c.lk_choose(b, t + 20000)] == x["send_20s_later"]


def test_c_controller_falls_back(c):
    k = native.Lk()
    c.lk_init(k)
    assert c.lk_choose(k, 0) == 0 and c.lk_say(k, 0) == 0 and not c.lk_take(k, 0, 0)       # after a reboot, and an empty word
    c.lk_heard(k, 100, 0, False, 1000), c.lk_heard(k, 100, 0, False, 20000)
    w = c.lk_say(k, 20000)
    p = native.Lk()
    c.lk_init(p)
    assert c.lk_take(p, w, 21000) and c.lk_choose(p, 60000) == 1 and c.lk_choose(p, 67000) == 0
    assert all(not c.lk_take(p, w ^ 1 << i, 21000) for i in range(12))                     # any single wrong bit
