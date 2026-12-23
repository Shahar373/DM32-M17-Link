# SPDX-License-Identifier: MIT
"""Coding, golden vectors, budgets and the IQ receiver. No codec library is needed."""
import json
from collections import Counter

import make_vectors as MV
import numpy as np
import pytest
from conftest import HERE
from hdlab import fec, hdproto as H, hdrx
from hdlab.voiceframe import SCHEMES
from hdlab.wave import Wave, add_noise, modulate, occupied

W = Wave("chip", 4800, 4, 2400, "rrc", .2, osr=10)
DST, SRC = 0xAABBCC, 0x112233


def rng(n=1):
    return np.random.default_rng(n)


def iq(sym, cn0=60, cfo=0., seed=1, lead=3000):
    z = np.concatenate([np.zeros(lead), modulate(sym, W), np.zeros(3000)])
    return add_noise(z * np.exp(2j * np.pi * cfo * np.arange(z.size) / 48000), 48000, cn0, rng(seed))


def count(ev):
    return Counter(e["event"] for e in ev)


def test_golden_vectors_are_unchanged():
    assert json.loads((HERE / "vectors/hd_v1.json").read_text()) == json.loads(json.dumps(MV.build()))


def test_golden_vectors_decode():
    v = json.loads((HERE / "vectors/hd_v1.json").read_text())
    assert v["crc16_check"]["crc"] == 0x772B
    llr = lambda s: np.stack([np.sign(s), 2 - np.abs(s)], 1).ravel()  # noqa: E731
    for f in v["frames"]:
        L = llr(MV.unpack(f["symbols"])[8:])
        if "info" in f:
            assert np.packbits(H.decode(L, 240)).tobytes().hex() == f["info"]
        elif "payload" in f:
            assert H.parse_data(L, int(f["name"][-1]), f["session"]) == (5, 17, bytes.fromhex(f["payload"]))
            assert H.parse_data(L, int(f["name"][-1]), f["session"] ^ 1) is None          # another session's frame never passes


@pytest.mark.parametrize("name", list(SCHEMES))
def test_voice_frames_round_trip_and_every_bit_is_counted(name):
    s, r = SCHEMES[name], rng()
    v, g = r.integers(0, 2, (20, s.voice)).astype(np.uint8), r.integers(0, 2, (20, s.sig)).astype(np.uint8)
    x = s.encode(v, g)
    assert x.shape == (20, 368)
    v2, g2, e = s.decode(1 - 2.0 * x)
    assert (v2 == v).all() and (g2 == g).all() and not e.any()
    b = s.budget
    assert b["total"] == 384 == 16 + 368
    if "coded_after_puncture" in b and "lich" not in b:
        assert b["coded_after_puncture"] + b["voice_uncoded"] == 368


def test_sync_words_keep_their_distance():
    w = {k: H.sync_symbols(k) for k in H.SYNC}
    for a in w.values():
        for m in H.M17_SYNC.values():
            s = np.array([{1: 3, 3: -3}[m >> (14 - 2 * i) & 3] for i in range(8)])
            assert (a != s).sum() >= 3
        assert (a != np.tile([3, -3], 4)).sum() >= 3 and (a != np.tile([-3, 3], 4)).sum() >= 3
    k = list(w)
    assert all((w[a] != w[b]).sum() >= 3 for i, a in enumerate(k) for b in k[i + 1:])


def test_bursts_fill_whole_transmitter_slots():
    for n in (1, 2, 7):
        assert H.voice_burst(DST, SRC, 1, np.zeros((n, 176), np.uint8)).size % H.SLOT == 0
    assert H.ack_burst(DST, SRC, 1, 1, 0, set()).size / 4800 == pytest.approx(.15)


@pytest.mark.parametrize("rx,cfo", [("sdr", 0), ("sdr", 700), ("dm32", 0), ("dm32", -700)])
def test_call_is_received_complete(rx, cfo):
    v = rng().integers(0, 2, (30, 176)).astype(np.uint8)
    ev = hdrx.Receiver(rx=rx).decode(iq(H.voice_burst(DST, SRC, 1, v, 7), cfo=cfo))
    assert count(ev) == {"header": 1, "voice": 30, "last": 1}
    assert ev[0]["header"].src == SRC and ev[-1]["count"] == 30
    assert (np.array([e["bits"] for e in ev if e["event"] == "voice"]) == v).all()


def test_late_entry_is_silent_until_the_identity_is_known():
    v = rng().integers(0, 2, (40, 176)).astype(np.uint8)
    s = H.voice_burst(DST, SRC, 1, v)[192 * 8 + 50:]                    # the listener arrives in the sixth frame
    ev = hdrx.Receiver().decode(iq(s, lead=0))
    i = [e["event"] for e in ev].index("late_entry")
    assert ev[i]["id"] == {"dst": DST, "src": SRC, "codec": 1} and ev[i]["frames"] == H.RECORD_FRAMES
    assert all(e["event"] == "muted" for e in ev[:i])


def test_truncated_call_and_fade_do_not_hang_or_invent():
    v = rng().integers(0, 2, (40, 176)).astype(np.uint8)
    s = H.voice_burst(DST, SRC, 1, v)
    ev = hdrx.Receiver().decode(iq(s[:192 * 20]))
    assert ev[-1]["event"] in ("lost", "truncated") and count(ev)["last"] == 0
    z = iq(s)
    a = 3000 + 160 + 1920 * 15
    z[a:a + 1920 * 3] = add_noise(np.zeros(1920 * 3), 48000, 60, rng(3))    # three frames gone: held, then in step again
    ev = hdrx.Receiver().decode(z)
    good = [e for e in ev if e["event"] == "voice" and e["good"]]
    assert count(ev)["last"] == 1 and 35 <= len(good) <= 38


def test_noise_and_foreign_4fsk_give_nothing():
    r = rng(5)
    assert hdrx.Receiver().decode(add_noise(np.zeros(48000 * 10), 48000, 50, r)) == []
    assert hdrx.Receiver().decode(iq(r.choice([1., 3, -1, -3], 4800 * 10))) == []


def test_unknown_version_and_codec_are_reported_not_played():
    for h, e in ((H.Header(DST, SRC, H.KIND_VOICE, 1, 1, version=2), "unsupported_version"), (H.Header(DST, SRC, H.KIND_VOICE, 9, 1), "unsupported_codec")):
        s = H.burst([H.header_symbols(h)] + [H.voice_symbols(1, np.zeros(176, np.uint8), np.zeros(16, np.uint8)) for _ in range(5)])
        c = count(hdrx.Receiver().decode(iq(s)))
        assert c[e] == 1 and c["voice"] == 0


def test_corrupted_header_fails_its_crc():
    b = H.Header(DST, SRC, H.KIND_VOICE, 1, 1).info()
    for i in range(0, 240, 7):
        c = b.copy()
        c[i] ^= 1
        assert H.Header.parse(c) is None


def test_data_and_ack_bursts_over_iq():
    r = rng(2)
    pay = {i: r.bytes(26) for i in range(20)}
    ev = hdrx.Receiver(rx="dm32").decode(iq(H.data_burst(DST, SRC, 77, 2, 3, pay, {"block_frames": 20, "bytes": 520}, 2, 0x12345678), cn0=56))
    assert {e["index"]: e["payload"] for e in ev if e["event"] == "data"} == pay and all(e["block"] == 3 for e in ev if e["event"] == "data")
    got = {0, 5, 87}
    ev = hdrx.Receiver().decode(iq(H.ack_burst(SRC, DST, 77, 2, 3, got)))
    assert H.ack_set(ev[0]["header"]) == (3, got)


def test_fec_and_waveform_references():
    m17 = Wave("M17", 4800, 4, 2400)
    assert 8300 < occupied(m17, 8000)[0] < 9300                        # the M17 specification says 9 kHz
    r = rng()
    u = np.concatenate([r.integers(0, 2, (50, 178)), np.zeros((50, 6), int)], 1).astype(np.uint8)
    L = 1 - 2.0 * fec.conv(u, fec.K7) + r.normal(0, .7, (50, 368))
    assert (fec.viterbi(L, fec.K7) == u).all()
