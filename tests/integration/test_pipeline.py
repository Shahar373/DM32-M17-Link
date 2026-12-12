# SPDX-License-Identifier: MIT
"""End-to-end host tests: generator -> (symbols | baseband | IQ) -> decoder.

All signals are synthetic. Passing here is SIMULATION_VERIFIED, never
HARDWARE_VERIFIED.
"""
import ctypes as C
import json
import math
import os
import pathlib
import struct
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
CLI = ROOT / "build" / "tools" / "cli" / ("m17link.exe" if os.name == "nt" else "m17link")
C2 = ROOT / "build" / "codec2" / "install" / "lib" / "libcodec2.so"

pytestmark = pytest.mark.skipif(not CLI.exists(), reason="build the CLI first (cmake --build build)")


def run(*args, check=True):
    p = subprocess.run([str(CLI), *map(str, args)], capture_output=True, text=True)
    if check and p.returncode:
        raise AssertionError(p.stderr)
    return p


def decode(path, *extra):
    p = run("decode", "--in", path, "--json", "-", *extra)
    return [json.loads(line) for line in p.stdout.splitlines() if line.strip()], p.stderr


def of(events, name):
    return [e for e in events if e["event"] == name]


@pytest.mark.parametrize("fmt", ["sym", "f32", "cf32"])
def test_stream_data_roundtrip(tmp_path, fmt):
    out = tmp_path / ("s." + fmt)
    extra = ["--rate", "96000"] if fmt == "cf32" else []
    run("gen", "--mode", "stream", "--frames", "30", "--src", "4X1TST", "--dst", "ECHO", "--can", "5",
        "--format", fmt, "--out", out, *extra)
    ev, _ = decode(out, *extra)
    lsf = of(ev, "lsf")[0]
    assert lsf["crc_ok"] and lsf["src"] == "4X1TST" and lsf["dst"] == "ECHO" and lsf["can"] == 5
    st = of(ev, "stream")
    assert [s["fn"] for s in st] == list(range(30))
    assert all(s["trusted"] for s in st)
    assert st[-1]["eos"]
    for f, s in enumerate(st):
        assert s["payload"] == bytes(range(16 * f, 16 * f + 16)).hex() if f < 16 else True
    assert of(ev, "eot")


def test_packet_sms_utf8(tmp_path):
    out = tmp_path / "p.f32"
    msg = "שלום M17 ✓ test"
    run("gen", "--mode", "packet", "--text", msg, "--out", out)
    ev, _ = decode(out)
    pk = of(ev, "packet")[0]
    assert pk["crc_ok"] and pk["sms"] == msg


def test_bert_zero_errors(tmp_path):
    out = tmp_path / "b.f32"
    run("gen", "--mode", "bert", "--frames", "40", "--out", out)
    ev, _ = decode(out)
    b = of(ev, "bert")
    assert len(b) == 40 and b[-1]["synced"] and b[-1]["errors"] == 0 and b[-1]["bits"] > 7000


@pytest.mark.parametrize("offset,ppm", [(-1000, 0), (1000, 0), (0, 300), (0, -300), (800, -150)])
def test_iq_offset_and_clock(tmp_path, offset, ppm):
    out = tmp_path / "x.cf32"
    run("gen", "--mode", "packet", "--text", "offset test", "--format", "cf32", "--rate", "96000",
        "--offset", offset, "--clock-ppm", ppm, "--cnr", "25", "--out", out)
    ev, _ = decode(out, "--rate", "96000")
    pk = of(ev, "packet")
    assert pk and pk[0]["crc_ok"] and pk[0]["sms"] == "offset test"
    lsf = of(ev, "lsf")[0]
    assert abs(lsf["offset"] - offset) < 120  # fitted DC of the discriminator, Hz


def test_iq_tuned_off_centre(tmp_path):
    out = tmp_path / "t.cf32"
    run("gen", "--mode", "packet", "--text", "tuned", "--format", "cf32", "--rate", "240000",
        "--offset", "25000", "--cnr", "30", "--out", out)
    ev, _ = decode(out, "--rate", "240000", "--tune", "25000")
    assert of(ev, "packet")[0]["sms"] == "tuned"


@pytest.mark.parametrize("rate,tune", [(2016000, 0), (2400000, 150000), (6000000, -400000)])
def test_sdr_rates_reject_strong_adjacent_channel(tmp_path, rate, tune):
    """RSP1B/PLUTO-style rates with a signal 25 kHz away, 40 dB stronger. The two-stage decimator must keep it out
    (the earlier single stage, capped at 511 taps, lost the packet at 6 MS/s with the neighbour only 20 dB up)."""
    np = pytest.importorskip("numpy")
    want, other = tmp_path / "w.cf32", tmp_path / "o.cf32"
    run("gen", "--mode", "packet", "--text", "wanted", "--format", "cf32", "--rate", rate, "--offset", tune,
        "--cnr", "30", "--seed", "1", "--out", want)
    run("gen", "--mode", "packet", "--text", "NEIGHBOUR", "--format", "cf32", "--rate", rate,
        "--offset", tune + 25000, "--cnr", "300", "--seed", "2", "--out", other)
    a, b = np.fromfile(want, np.complex64), np.fromfile(other, np.complex64)
    n = min(len(a), len(b))
    mix = tmp_path / "m.cf32"
    (a[:n] + 100.0 * b[:n]).astype(np.complex64).tofile(mix)
    ev, _ = decode(mix, "--rate", rate, "--tune", tune)
    assert [e["sms"] for e in of(ev, "packet")] == ["wanted"]
    ev, _ = decode(want, "--rate", rate, "--tune", tune)
    assert [e["sms"] for e in of(ev, "packet")] == ["wanted"]


def test_deviation_scale_and_clipping(tmp_path):
    # 20 % over-deviation then hard clipping of the baseband at +-2600 Hz
    out = tmp_path / "c.f32"
    run("gen", "--mode", "stream", "--frames", "12", "--dev-scale", "1.2", "--out", out)
    raw = out.read_bytes()
    x = struct.unpack("<%df" % (len(raw) // 4), raw)
    clipped = tmp_path / "c2.f32"
    clipped.write_bytes(struct.pack("<%df" % len(x), *[max(-2600.0, min(2600.0, v)) for v in x]))
    ev, _ = decode(clipped)
    assert len([s for s in of(ev, "stream") if s["trusted"]]) == 12


def test_truncated_transmission(tmp_path):
    out = tmp_path / "s.sym"
    run("gen", "--mode", "stream", "--frames", "20", "--format", "sym", "--out", out)
    data = out.read_bytes()
    cut = tmp_path / "cut.sym"
    cut.write_bytes(data[: 192 * 2 + 192 * 9 + 100])  # preamble, LSF, 9 frames, partial 10th
    ev, _ = decode(cut)
    st = of(ev, "stream")
    assert [s["fn"] for s in st[:9]] == list(range(9))
    assert of(ev, "lost") and not of(ev, "eot")


def test_data_stream_trust_survives_resyncs(tmp_path):
    """At 6 dB CNR a data stream (type 1) resyncs many times. The receiver must remember the call's type across
    resyncs so the stricter data limit (9 corrected bits) still applies; before that fix this case gave dozens of
    trusted-but-wrong frames (docs/development/VOICE_QUALITY.md, "Trusted stream frames at low CNR")."""
    wrong = trusted = 0
    for seed in (1, 2, 3, 4):
        out = tmp_path / f"d{seed}.cf32"
        run("gen", "--mode", "stream", "--frames", "250", "--format", "cf32", "--rate", "48000", "--cnr", "6",
            "--seed", seed, "--out", out)
        ev, _ = decode(out, "--rate", "48000")
        for s in of(ev, "stream"):
            if s["trusted"]:
                trusted += 1
                f = s["fn"]
                wrong += s["payload"] != bytes((16 * f + b) & 0xFF for b in range(16)).hex()
    assert trusted > 50, trusted
    assert wrong <= 2, (wrong, trusted)


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_awgn_cnr10_no_wrong_trusted_payload(tmp_path, seed):
    """Stream mode has no CRC; the integrity gate is a heuristic. On an AWGN
    FM channel at 10 dB CNR no wrong payload may be marked trusted (measured
    rates near threshold are in docs/TEST_REPORT.md)."""
    out = tmp_path / "n.cf32"
    run("gen", "--mode", "stream", "--frames", "60", "--format", "cf32", "--rate", "48000", "--cnr", "10",
        "--seed", seed, "--out", out)
    ev, _ = decode(out, "--rate", "48000")
    st = of(ev, "stream")
    assert len(st) >= 58
    for s in st:
        if s["trusted"]:
            f = s["fn"]
            assert s["payload"] == bytes((16 * f + b) & 0xFF for b in range(16)).hex()


def test_noise_only_produces_no_trusted_output(tmp_path):
    import random
    rnd = random.Random(3)
    noise = tmp_path / "n.f32"
    noise.write_bytes(struct.pack("<%df" % 480000, *[rnd.gauss(0, 1500) for _ in range(480000)]))
    ev, _ = decode(noise)
    assert not [e for e in of(ev, "stream") if e["trusted"]]
    assert not [e for e in of(ev, "packet") if e["crc_ok"]]
    assert not [e for e in of(ev, "lsf") if e["crc_ok"]]


def test_sync_loss_and_reacquire(tmp_path):
    a, b = tmp_path / "a.sym", tmp_path / "b.sym"
    run("gen", "--mode", "packet", "--text", "first", "--format", "sym", "--out", a)
    run("gen", "--mode", "packet", "--text", "second", "--format", "sym", "--out", b)
    junk = bytes([3, 0xFD, 1, 0xFF] * 300)
    both = tmp_path / "ab.sym"
    both.write_bytes(a.read_bytes()[:-192] + junk + b.read_bytes())  # first has no EoT
    ev, _ = decode(both)
    assert [p["sms"] for p in of(ev, "packet") if p["crc_ok"]] == ["first", "second"]


# ---- voice ----------------------------------------------------------------
def _speechlike(n, rate=8000):
    """Deterministic voiced-speech-like test signal (glottal pulse train
    through two formant resonators, pitch glide), not real speech."""
    out, y1, y2, z1, z2, ph = [], 0.0, 0.0, 0.0, 0.0, 0.0
    r1, f1, r2, f2 = 0.97, 700.0, 0.95, 1200.0
    a1, b1 = 2 * r1 * math.cos(2 * math.pi * f1 / rate), -r1 * r1
    a2, b2 = 2 * r2 * math.cos(2 * math.pi * f2 / rate), -r2 * r2
    for i in range(n):
        f0 = 110 + 40 * math.sin(2 * math.pi * i / rate * 0.7)
        ph += f0 / rate
        e = 1.0 if ph >= 1.0 else 0.0
        ph -= int(ph)
        y = e + a1 * y1 + b1 * y2
        y2, y1 = y1, y
        z = y + a2 * z1 + b2 * z2
        z2, z1 = z1, z
        env = 0.5 + 0.5 * math.sin(2 * math.pi * i / rate * 1.5)
        out.append(max(-32767, min(32767, int(z * 300 * env))))
    return out


def _wav(path, pcm, rate=8000):
    data = struct.pack("<%dh" % len(pcm), *pcm)
    path.write_bytes(b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVEfmt " +
                     struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16) + b"data" +
                     struct.pack("<I", len(data)) + data)


def _read_wav(path):
    b = path.read_bytes()
    i = b.index(b"data")
    n = struct.unpack("<I", b[i + 4:i + 8])[0]
    return list(struct.unpack("<%dh" % (n // 2), b[i + 8:i + 8 + n]))


def _codec2_reference(pcm, mode):
    """Reference Codec 2 bits for the same PCM, from a fresh encoder."""
    lib = C.CDLL(str(C2))
    lib.codec2_create.restype = C.c_void_p
    lib.codec2_create.argtypes = [C.c_int]
    lib.codec2_encode.argtypes = [C.c_void_p, C.c_char_p, C.POINTER(C.c_short)]
    lib.codec2_destroy.argtypes = [C.c_void_p]
    enc = lib.codec2_create(mode)
    spf = 160 if mode == 0 else 320
    n = (len(pcm) + 319) // 320 * 320
    pcm = pcm + [0] * (n - len(pcm))
    out = b""
    for i in range(0, n, spf):
        bits = C.create_string_buffer(8)
        lib.codec2_encode(enc, bits, (C.c_short * spf)(*pcm[i:i + spf]))
        out += bits.raw
    lib.codec2_destroy(enc)
    return out


@pytest.mark.skipif(not C2.exists(), reason="run tools/scripts/build_codec2.sh")
@pytest.mark.parametrize("mode,codec,c2mode", [("voice", "3200", 0), ("voice-data", "1600", 2)])
def test_voice_bits_exact_over_iq(tmp_path, mode, codec, c2mode):
    """Codec 2 frames survive modulation, noise, offset and demodulation bit
    for bit; 1600 voice+data also carries its 64-bit data channel. (The PCM
    itself is not compared: Codec 2's 1600 synthesis is not deterministic
    across decoder instances, observed with codec2 c7d739e.)"""
    pcm = _speechlike(8000 * 2)
    src = tmp_path / "in.wav"
    _wav(src, pcm)
    iq = tmp_path / "v.cf32"
    env = dict(os.environ, M17LINK_CODEC2=str(C2))
    subprocess.run([str(CLI), "gen", "--mode", mode, "--codec", codec, "--voice-wav", str(src), "--format", "cf32",
                    "--rate", "96000", "--offset", "300", "--cnr", "22", "--out", str(iq)], check=True, env=env,
                   capture_output=True)
    outw = tmp_path / "out.wav"
    p = subprocess.run([str(CLI), "decode", "--in", str(iq), "--rate", "96000", "--wav", str(outw),
                        "--payload-out", str(tmp_path / "data.bin"), "--codec-out", str(tmp_path / "c2.bin"),
                        "--json", "none"], check=True, env=env, capture_output=True, text=True)
    ref = _codec2_reference(pcm, c2mode)
    assert (tmp_path / "c2.bin").read_bytes() == ref, p.stderr
    frames = len(ref) // (16 if c2mode == 0 else 8)
    assert len(_read_wav(outw)) == frames * 320
    if mode == "voice-data":
        data = (tmp_path / "data.bin").read_bytes()
        assert data == bytes((8 * f + b) & 0xFF for f in range(frames) for b in range(8))


@pytest.mark.skipif(not C2.exists(), reason="run tools/scripts/build_codec2.sh")
def test_voice_continuity_on_a_weak_signal(tmp_path):
    """At 6 dB CNR the receiver loses and regains sync many times inside one call. The decoder must keep the call
    across those resyncs and keep the audio's timing (lost and untrusted frames concealed in place). Before this
    was fixed, a 10 s call at 6 dB gave 27 voice frames of 250; see docs/development/VOICE_QUALITY.md."""
    pcm = _speechlike(8000 * 10)
    src = tmp_path / "in.wav"
    _wav(src, pcm)
    env = dict(os.environ, M17LINK_CODEC2=str(C2))
    out = {}
    for cnr in (6, 30):
        iq = tmp_path / f"v{cnr}.cf32"
        subprocess.run([str(CLI), "gen", "--mode", "voice", "--codec", "3200", "--voice-wav", str(src), "--format",
                        "cf32", "--rate", "48000", "--cnr", str(cnr), "--seed", "3", "--out", str(iq)],
                       check=True, env=env, capture_output=True)
        w = tmp_path / f"o{cnr}.wav"
        p = subprocess.run([str(CLI), "decode", "--in", str(iq), "--rate", "48000", "--wav", str(w), "--json",
                            str(tmp_path / f"e{cnr}.json")], check=True, env=env, capture_output=True, text=True)
        out[cnr] = (len(_read_wav(w)), tmp_path / f"e{cnr}.json")
    clean = out[30][0]
    assert clean == 250 * 320
    weak = out[6][0]
    syncs = sum(1 for line in open(out[6][1]) if '"event":"sync"' in line)
    assert syncs > 5, "the test needs a signal that loses sync inside the call"
    # at least 80 % of the call is played, in its own time (no more than the call itself)
    assert 0.8 * clean <= weak <= clean, (weak, clean, syncs)
