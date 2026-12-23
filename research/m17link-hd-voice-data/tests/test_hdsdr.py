# SPDX-License-Identifier: MIT
"""The independent receiver for a computer with IQ samples (hdsdr/): against the prototype's transmitter, the C port and the radio's chain. SIMULATION."""
import json
import subprocess
import sys

import numpy as np
import pytest
from air import HD, M17, air
from conftest import HERE
from hdlab import hdproto as H
from hdsdr import HdReceiver
from hdsdr import receiver as R
from scipy import signal

DST, SRC = 0xAABBCC, 0x112233
VEC = json.loads((HERE / "vectors/hd_v1.json").read_text())


def pairs(n, seed=3):
    return [b for b in np.random.default_rng(seed).integers(0, 2, (n, 176)).astype(np.uint8)]


def call(n, seed=3, dst=DST, src=SRC, codec=1):
    return H.voice_burst(dst, src, codec, pairs(n, seed), 7), HD


def feed(rx, z, chunk=5000):
    ev = []
    for i in range(0, z.size, chunk):
        ev += rx.feed(z[i:i + chunk])
    return ev + rx.close()


def voices(ev):
    return [e["frames"] for e in ev if e["event"] == "voice"]


def rest(ev):
    return [e.get("why", e["event"]) for e in ev if e["event"] != "voice"]


def sent(n, seed=3):
    return [[np.packbits(b[:88]).tobytes(), np.packbits(b[88:]).tobytes()] for b in pairs(n, seed)]


def test_it_shares_no_code_with_the_prototype():
    for f in (HERE / "hdsdr/receiver.py", HERE.parents[1] / "sdr/m17link_sdr/hd_rx.py"):
        t = f.read_text(encoding="utf-8")
        assert not any(x in t for x in ("import hdlab", "from hdlab", "import m17link_hd", "from m17link_hd", "ctypes"))


def test_constants_against_the_golden_vectors():
    assert np.packbits(R._whitening()).tobytes().hex() == VEC["whitening"] and R.crc16(np.unpackbits(np.frombuffer(b"123456789", np.uint8))) == 0x772B
    assert {k: f"{v:04X}" for k, v in R.WORDS.items()} == {"header": VEC["sync"]["header"], "voice": VEC["sync"]["voice"], "end": VEC["sync"]["eot"]}


def test_a_call():
    ev = feed(HdReceiver(48000), air([call(40)]))
    assert ev[0] == {"event": "start", "dst": DST, "src": SRC, "late": False} and voices(ev) == sent(40)
    assert ev[-1] == {"event": "end", "why": "last frame", "sent": 40}


@pytest.mark.parametrize("chunk", [1, 97, 480, 4096, 10 ** 6])
def test_the_chunk_size_changes_nothing(chunk):
    z = air([call(6)], cn0=52, gap=2400)
    assert feed(HdReceiver(48000), z, chunk) == feed(HdReceiver(48000), z, 1000)


@pytest.mark.parametrize("rate,offset", [(96000, 0), (250000, 50000), (250000, -37500), (2000000, 312500)])
def test_other_rates_and_a_channel_off_centre(rate, offset):
    g = np.gcd(rate, 48000)
    z = signal.resample_poly(air([call(12)], cn0=58, gap=2400), rate // g, 48000 // g)
    z = z * np.exp(2j * np.pi * offset * np.arange(z.size) / rate)
    ev = feed(HdReceiver(rate, offset), z.astype(np.complex64), 50000)
    assert voices(ev) == sent(12) and rest(ev) == ["start", "last frame"]


@pytest.mark.parametrize("cn0,least", [(50, .97), (47, .85), (46, .7)])
def test_noise(cn0, least):
    good = []
    for s in range(5):
        ev = feed(HdReceiver(48000), air([call(60)], cn0=cn0, seed=s))
        good.append(sum(v is not None for v in voices(ev)))
    assert np.mean(good) >= least * 60


@pytest.mark.parametrize("cfo", [-700, 700])
def test_carrier_offset(cfo):
    assert voices(feed(HdReceiver(48000), air([call(20)], cn0=56, cfo=cfo))) == sent(20)


@pytest.mark.parametrize("cut", [5, 300, 1201])
def test_late_entry(cut):
    s, w = call(40)
    ev = feed(HdReceiver(48000), air([(s[192 * 3 + cut:], w)]))
    assert ev[0]["event"] == "start" and ev[0]["late"] and ev[0]["src"] == SRC
    assert voices(ev) == sent(40)[-len(voices(ev)):] and len(voices(ev)) >= 40 - cut // 192 - 11


def test_fade_and_recovery():
    s, w = call(80)
    z = air([(s, w)])
    g = np.random.default_rng(1)
    at = 9600 + 1920 * 23
    z[at:at + 1920 * 3] = g.normal(0, 1, 5760) + 1j * g.normal(0, 1, 5760)
    ev = feed(HdReceiver(48000), z)
    v = voices(ev)
    assert rest(ev) == ["start", "last frame"] and len(v) == 80 and 3 <= sum(x is None for x in v) <= 5
    # the frame the noise begins in can be repaired wrongly within the 40 bits allowed: the one beside the gap at each end
    assert sum(a != b for a, b in zip(v, sent(80)) if a is not None) <= 2 and v[:18] == sent(80)[:18] and v[28:] == sent(80)[28:]
    k = 192 * 30
    ev = feed(HdReceiver(48000), air([(s[:k], w), 48000, (s[k:], w)]))
    assert rest(ev) == ["start", "lost", "start", "last frame"]


def test_a_gap_in_the_samples_joins_nothing():
    rx, z = HdReceiver(48000), air([call(40)])
    ev = rx.feed(z[:40000])
    ev += rx.reset() + feed(rx, z[43000:])
    assert rest(ev) == ["start", "reset", "start", "last frame"]


def test_other_codecs_are_refused_not_decoded():
    s = H.voice_burst(DST, SRC, 3, [np.zeros(96, np.uint8)] * 20, 7)
    ev = feed(HdReceiver(48000), air([(s, HD)]))
    assert not voices(ev) and all(e["event"] == "refused" for e in ev) and ev


def test_noise_and_standard_m17_are_no_hd_call():
    g = np.random.default_rng(2)
    ev = feed(HdReceiver(48000), (g.normal(0, 1, 48000 * 20) + 1j * g.normal(0, 1, 48000 * 20)).astype(np.complex64), 48000)
    from hdlab import pipe as P
    if P.available():
        for s in range(4):
            m = P.m17(7, 9, g.integers(0, 256, 16 * 60, dtype=np.uint8).tobytes())
            ev += feed(HdReceiver(48000), air([(m, M17)], cn0=52, seed=s))
    assert ev == []


def test_the_radios_chain_and_this_one_agree():
    from hdlab import native as N, pipe as P
    if not P.available():
        pytest.skip("run native/build.sh with a prepared RadioFoundry tree")
    z = air([(N.burst(DST, SRC, np.stack(pairs(60))), HD)], cn0=54)
    r = P.Radio()
    r.run(P.tap(z))
    r.close()
    ev = feed(HdReceiver(48000), z)
    assert voices(ev) == sent(60) and r.rx()["frames"] == 60 and r.rx()["bad"] == 0
    assert int.from_bytes(r.events()[0][2][6:12], "big") == ev[0]["src"]


def test_command_line_on_a_recording(tmp_path):
    f = tmp_path / "call.sigmf-data"
    air([call(15)]).astype(np.complex64).tofile(f)
    f.with_suffix(".sigmf-meta").write_text(json.dumps({"global": {"core:datatype": "cf32_le", "core:sample_rate": 48000, "m17link:synthetic": True},
                                                        "captures": [{"core:sample_start": 0, "core:frequency": 433e6}]}))
    r = subprocess.run([sys.executable, "-m", "hdsdr", str(f)], cwd=HERE, capture_output=True, text=True, check=True)
    ev = [json.loads(x) for x in r.stdout.splitlines()]
    assert {e["source"] for e in ev} == {"SYNTHETIC"} and sum(e["event"] == "voice" for e in ev) == 15


def test_command_line_writes_the_voice(tmp_path):
    """The same speech as the codec alone gives, through IMBE, the air frames and this receiver."""
    import wave

    from air import speech
    from hdlab import native as N, pipe as P
    if not P.available() or not (HERE.parents[1] / "tools/audio-lab/build/fp21/libfp21mbe.so").exists():
        pytest.skip("needs native/build.sh and tools/audio-lab/fp21/build.sh")
    bits, pcm = P.imbe(speech())
    f = tmp_path / "v.cf32"
    air([(N.burst(DST, SRC, bits), HD)]).astype(np.complex64).tofile(f)
    subprocess.run([sys.executable, "-m", "hdsdr", str(f), "--rate", "48000", "--wav", str(tmp_path / "v.wav")], cwd=HERE, check=True, capture_output=True)
    with wave.open(str(tmp_path / "v.wav")) as w:
        out = np.frombuffer(w.readframes(10 ** 7), np.int16)
    assert out.size == pcm.size and np.corrcoef(out, pcm)[0, 1] > .99
