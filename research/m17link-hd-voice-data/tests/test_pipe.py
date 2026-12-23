# SPDX-License-Identifier: MIT
"""The firmware's receive chain on this computer, from discriminator samples to speaker PCM (native/hd_pipe.c): audio loopback, corruption, late entry,
synchronization, recovery, coexistence with standard M17 and the shared codec memory. SIMULATION: no radio, no timing."""
from collections import Counter

import numpy as np
import pytest
from air import HD, M17, air, speech
from hdlab import native as N, pipe as P

if not P.available():
    pytest.skip("run native/build.sh with a prepared RadioFoundry tree", allow_module_level=True)
DST, SRC = 0x00001E8C2D1A, 0x0000012F34AB


@pytest.fixture(scope="module")
def voice():
    bits, pcm = P.imbe(speech())
    return bits, pcm


def frames(bits, n):
    return (bits * (n * 22 // len(bits) + 1))[:22 * n]


def m17_call(n=30, src=9, seed=1):
    return P.m17(7, src, np.random.default_rng(seed).integers(0, 256, 16 * n, dtype=np.uint8).tobytes()), M17


def m17_packet(text=b"coexistence\0"):
    return P.m17(7, 9, text, packet=True), M17


class Heard:
    def __init__(self, z, hd=True, phase=0., steps=None):
        r = P.Radio(hd)
        v0 = r.voice()
        x = P.tap(z, phase=phase)
        self.pcm = r.run(x) if steps is None else np.concatenate([steps(r, i, x[i:i + 1600]) for i in range(0, x.size, 1600)])
        r.close()
        self.ev, self.rx = r.events(), r.rx() if hd else None
        self.voice = {k: v - v0[k] for k, v in r.voice().items()}
        self.kinds = [e[0] for e in self.ev]
        self.n = Counter(self.kinds)
        if hd:
            assert r.info(3) == 1, "written outside the shared workspace"
            assert r.info(0) == r.info(1), "the codec claim was not given back"
            assert r.info(2) == 0, "an M17 and an HD call open at once"


def ids(e):
    return int.from_bytes(e[2][:6], "big"), int.from_bytes(e[2][6:12], "big")


# --- audio loopback -------------------------------------------------------------------------------------------------------------------------------

def test_audio_loopback_is_sample_exact(voice):
    """Speech -> IMBE -> HD frames -> FM -> the radio's chain -> PCM equals the codec alone, sample for sample."""
    bits, pcm = voice
    h = Heard(air([(N.burst(DST, SRC, bits), HD)], cn0=70))
    on = np.flatnonzero(h.pcm)[0] - np.flatnonzero(pcm)[0]
    assert (h.pcm[on:on + pcm.size] == pcm).all() and not h.pcm[on + pcm.size:].any()
    assert h.kinds == ["hd_start", "hd_end"] and ids(h.ev[0]) == (DST, SRC)
    assert h.voice["frames"] == len(bits) // 11 and h.voice["concealed"] == h.voice["underruns"] == h.voice["dropped"] == 0


def test_bench_checksums():
    """What the radio's bench must show (hdb.bits_crc, hdb.pcm_crc, hdb.vit_ok): the codec is integer arithmetic, the same on every processor."""
    assert P.bench() == (0x4C7D356D, 0x7E1E75E5, 1)


# --- corruption -----------------------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("cn0,least", [(52, .99), (48, .95), (47, .88), (46, .75)])
def test_noise(voice, cn0, least):
    got = [Heard(air([(N.burst(DST, SRC, frames(voice[0], 100)), HD)], cn0=cn0, seed=s), phase=s / 6).rx for s in range(6)]
    assert np.mean([r["frames"] - r["bad"] for r in got]) >= least * 100


def spoiled(bits, n, seed=3):
    """A 60 frame call with n frames' time of noise in the middle."""
    z = air([(N.burst(DST, SRC, frames(bits, 60)), HD)], cn0=60, seed=seed)
    i0, g = 9600 + 160 + 1920 * 23, np.random.default_rng(seed)
    k = int(1920 * n)
    z[i0:i0 + k] = g.normal(0, 1, k) + 1j * g.normal(0, 1, k)
    return Heard(z, phase=seed / 6 % 1)


@pytest.mark.parametrize("seed", range(6))
def test_a_short_bad_stretch_is_concealed_and_the_call_goes_on(voice, seed):
    h = spoiled(voice[0], 1.5, seed)
    assert h.kinds == ["hd_start", "hd_end"] and h.rx["end_last"] == 1
    assert 1 <= h.rx["bad"] <= 3 and h.voice["concealed"] == 2 * h.rx["bad"]


@pytest.mark.parametrize("seed", range(6))
def test_a_longer_one_may_end_the_call_but_it_comes_back(voice, seed):
    """From the third missed frame on, sync words elsewhere count again: 160 ms may end the call. The late entry record then names it anew."""
    h = spoiled(voice[0], 4, seed)
    assert h.kinds in (["hd_start", "hd_end"], ["hd_start", "hd_end", "hd_late", "hd_end"]) and h.rx["end_last"] == 1
    assert h.voice["concealed"] >= 2 * h.rx["bad"] - 2 and h.rx["frames"] >= 45


@pytest.mark.parametrize("seed", range(4))
def test_random_symbol_damage(voice, seed):
    """Symbols replaced at random: up to 5 % the call is whole; frames beyond the limit are not played."""
    g = np.random.default_rng(seed)
    for part, whole in ((.05, True), (.35, False)):
        b = N.burst(DST, SRC, frames(voice[0], 40)).copy()
        hit = g.random(b.size) < part
        hit[:192 * 3] = False
        b[hit] = g.choice([1, 3, -1, -3], hit.sum())
        r = Heard(air([(b, HD)], seed=seed)).rx
        assert (r["bad"] <= 2) if whole else (r["frames"] - r["bad"] <= 4)


# --- late entry, synchronization ------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("cut", [7, 211, 500, 1003, 1777])
def test_late_entry(voice, cut):
    b = N.burst(DST, SRC, frames(voice[0], 50))
    h = Heard(air([(b[192 * 4 + cut:], HD)], seed=cut))
    assert h.kinds == ["hd_late", "hd_end"] and ids(h.ev[0]) == (DST, SRC)
    assert 9 <= h.rx["muted"] <= 10                                       # silent for 400 ms, never an unnamed voice


@pytest.mark.parametrize("cfo", [-600, -300, 300, 600])
def test_carrier_offset(voice, cfo):
    r = Heard(air([(N.burst(DST, SRC, frames(voice[0], 40)), HD)], cn0=55, cfo=cfo, seed=abs(cfo))).rx
    assert r["frames"] - r["bad"] >= 39 and r["headers"] >= 1


@pytest.mark.parametrize("ppm", [-20, 20])
def test_clock_offset(voice, ppm):
    z = air([(N.burst(DST, SRC, frames(voice[0], 150)), HD)], cn0=55)
    t = np.arange(int(z.size / (1 + ppm * 1e-6)) - 1) * (1 + ppm * 1e-6)
    z = np.interp(t, np.arange(z.size), z.real) + 1j * np.interp(t, np.arange(z.size), z.imag)
    r = Heard(z).rx
    assert r["frames"] - r["bad"] >= 148 and r["end_last"] == 1


@pytest.mark.parametrize("phase", np.arange(6) / 6)
def test_every_sampling_phase(voice, phase):
    """The channel's noise before a call can hold the framer for a moment, as with M17: one start in some hundred is by late entry."""
    n = [Heard(air([(N.burst(DST, SRC, frames(voice[0], 12)), HD)], cn0=60, seed=s), phase=phase).rx["frames"] for s in range(10)]
    assert sum(x == 12 for x in n) >= 9, n


# --- recovery -----------------------------------------------------------------------------------------------------------------------------------------

def test_a_long_fade_ends_the_call_and_it_is_named_again(voice):
    b = N.burst(DST, SRC, frames(voice[0], 90))
    k = 192 * 30
    h = Heard(air([(b[:k], HD), 48000 // 2, (b[k + 2400:], HD)]))
    assert h.kinds == ["hd_start", "hd_end", "hd_late", "hd_end"] and h.rx["end_lost"] == 1


def test_a_lost_end_does_not_hold_the_channel(voice):
    b = N.burst(DST, SRC, frames(voice[0], 40))
    h = Heard(air([(b[:192 * 25], HD), 48000, m17_call(20)]))
    assert h.kinds[:2] == ["hd_start", "hd_end"] and h.n["m17_voice"] == 21


def test_retune_in_a_call(voice):
    def steps(r, i, x):
        if i == 8000:
            r.retune()
        return r.run(x)
    b = N.burst(DST, SRC, frames(voice[0], 60))
    h = Heard(air([(b, HD)]), steps=steps)
    assert h.rx["end_reset"] == 1 and h.kinds == ["hd_start", "hd_end", "hd_late", "hd_end"]


def test_two_calls_with_a_short_break(voice):
    a, b = N.burst(1, 2, frames(voice[0], 20)), N.burst(3, 4, frames(voice[0], 20))
    h = Heard(air([(a, HD), 480, (b, HD)]))
    assert h.kinds == ["hd_start", "hd_end"] * 2 and [ids(e) for e in h.ev[::2]] == [(1, 2), (3, 4)] and h.voice["calls"] == 2


# --- coexistence ------------------------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("what", ["voice", "packet"])
def test_standard_m17_is_received_as_before(what):
    """The same samples into RadioFoundry's M17 mode and into the combined one: M17's own events are the same, one by one."""
    for s in range(12):
        z = air([m17_call(40, seed=s) if what == "voice" else m17_packet()], cn0=60, seed=s)
        a, b = Heard(z, hd=False, phase=s / 12), Heard(z, phase=s / 12)
        assert a.ev == b.ev and a.n["m17_voice" if what == "voice" else "m17_packet"] and b.rx["frames"] == 0


@pytest.mark.parametrize("cn0", [48, 46])
def test_standard_m17_near_its_threshold(cn0):
    """Three more sync words are three more chance matches: single events may differ, the voice received may not (bench/hd_live_sweep.py: 0.1 to 0.3 %)."""
    a = b = 0
    for s in range(40):
        z = air([m17_call(40, seed=s)], cn0=cn0, seed=s)
        x, y = Heard(z, hd=False, phase=s / 40), Heard(z, phase=s / 40)
        assert y.rx["frames"] == 0 and not y.n["hd_start"]
        a, b = a + x.n["m17_voice"], b + y.n["m17_voice"]
    assert b >= .985 * a, (a, b)


@pytest.mark.parametrize("seed", [13, 598])
def test_a_chance_sync_far_off_the_middle_does_not_deafen_the_modem(seed):
    """Found here: RadioFoundry's soft modem kept such a sync's offset after its lock had run out, and the whole next call was lost."""
    z = air([m17_call(40, seed=seed)], cn0=46, seed=seed)
    assert Heard(z, phase=seed / 40 % 1).n["m17_voice"] >= 25


@pytest.mark.parametrize("cn0", [60, 48, 45])
def test_a_standard_m17_radio_never_plays_an_hd_call(voice, cn0):
    n = Counter()
    for s in range(8):
        n += Heard(air([(N.burst(DST, SRC, frames(voice[0], 100)), HD)], cn0=cn0, seed=s), hd=False, phase=s / 8).n
    assert not n["m17_voice"] and not n["m17_packet"] and not n["m17_lsf"], n


def test_calls_of_both_kinds_one_after_the_other(voice):
    hd = (N.burst(DST, SRC, frames(voice[0], 30)), HD)
    h = Heard(air([m17_call(20), hd, m17_call(20, seed=2), 4800, hd, m17_packet(), hd]))
    assert h.n["m17_voice"] == 42 and h.n["m17_packet"] == 1 and h.n["hd_start"] == h.n["hd_end"] == 3 and h.rx["frames"] == 90
    assert h.voice["frames"] == 180 and h.voice["calls"] == 3


def test_an_m17_call_in_place_of_the_hd_one(voice):
    """The HD call stops without an end and M17 starts at once: M17 is late by at most three frames' worth, and never garbled by HD."""
    b = N.burst(DST, SRC, frames(voice[0], 40))
    h = Heard(air([(b[:192 * 20 + 77], HD), m17_call(40)]))
    assert h.n["hd_end"] == 1 and h.n["m17_voice"] >= 34 and h.kinds.index("hd_end") < h.kinds.index("m17_start")


def test_noise_alone_is_never_a_call():
    g = np.random.default_rng(8)
    r = P.Radio()
    pcm = r.run(np.clip(g.normal(0, 7000, 8000 * 120), -32768, 32767).astype(np.int16))
    r.close()
    assert not [e for e in r.events() if e[0].startswith("hd")] and not pcm.any() and r.rx()["frames"] == 0


# --- the memory shared with Codec 2 ---------------------------------------------------------------------------------------------------------------

def test_hd_waits_for_m17s_last_blocks_and_loses_nothing(voice):
    """M17's voice still playing for 100 ms into the HD call: HD does not touch the workspace, its queue holds the frames."""
    def steps(r, i, x):
        r.m17_playing(i < 3200)
        return r.run(x)
    h = Heard(air([(N.burst(DST, SRC, frames(voice[0], 40)), HD)]), steps=steps)
    assert h.voice["busy"] > 0 and h.voice["dropped"] == 0 and h.voice["frames"] == 80


def test_a_workspace_never_given_up_drops_hd_not_m17(voice):
    def steps(r, i, x):
        r.m17_playing(True)
        return r.run(x)
    h = Heard(air([(N.burst(DST, SRC, frames(voice[0], 40)), HD)]), steps=steps)
    assert not h.pcm.any() and h.voice["frames"] == 0 and h.voice["dropped"] == 64
