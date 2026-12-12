#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""M17 voice quality harness: where does robotic audio come from?

Part 1, the codec. The DM32 firmware runs c2fx (a fixed-point Codec 2 3200 written from the published description);
everything else in M17 runs the reference libcodec2. Four chains over the same input:
    A  ref enc -> ref dec      what Codec 2 3200 itself sounds like (the floor)
    B  ref enc -> c2fx dec     the DM32 receiving another radio or a PC
    C  c2fx enc -> ref dec     other radios receiving the DM32
    D  c2fx enc -> c2fx dec    DM32 to DM32
Measures: log-spectral distance to the input (LSD, dB, 300-3400 Hz, active frames), pitch fidelity of the output
(gross and octave errors of an autocorrelation F0 track against the input's), and the encoders' own parameters frame
by frame (voicing, pitch index, energy index).

Part 2, the air path. Speech -> M17 voice stream -> FM baseband IQ with AWGN at a given CNR (`m17link gen`) ->
this project's IQ receiver. Three policies for stream frames the receiver does not trust:
    silence   play silence (what `m17link decode --wav` did before this investigation)
    decode    decode the bits anyway
    conceal   hand the frame to c2fx as lost: it repeats the last frame 3.125 dB quieter up to four times, then fades
              to silence (c2fx's rule, which the firmware uses for underruns)
Measures each against the clean decode: LSD, and the share of 20 ms blocks that went silent.

Everything is synthetic or taken from the pinned trees (codec2's raw/ speech, c2fx's tests/data/voice): no capture.
    python3 tools/voice_quality/voice_quality.py [--quick] [--out tables.md]
Needs build/codec2/install/lib/libcodec2.so (tools/scripts/build_codec2.sh), build/voice_quality/c2fx_tool
(make -C tools/voice_quality) and the CLI (build/tools/cli/m17link)."""
import argparse
import ctypes as C
import os
import pathlib
import subprocess
import sys
import tempfile

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "host" / "sdk" / "python"))

LIBC2 = ROOT / "build" / "codec2" / "install" / "lib" / "libcodec2.so"
C2FX = ROOT / "build" / "voice_quality" / "c2fx_tool"
CLI = ROOT / "build" / "tools" / "cli" / "m17link"
FS = 8000
N = 160          # samples per codec frame
MODE_3200 = 0    # libcodec2 CODEC2_MODE_3200


# ---- codecs -----------------------------------------------------------------------------------------------------
class RefCodec2:
    def __init__(self):
        self.lib = C.CDLL(str(LIBC2))
        L = self.lib
        L.codec2_create.restype = C.c_void_p
        L.codec2_create.argtypes = [C.c_int]
        L.codec2_destroy.argtypes = [C.c_void_p]
        L.codec2_encode.argtypes = [C.c_void_p, C.c_char_p, C.POINTER(C.c_short)]
        L.codec2_decode.argtypes = [C.c_void_p, C.POINTER(C.c_short), C.c_char_p]

    def encode(self, pcm: np.ndarray) -> bytes:
        h = self.lib.codec2_create(MODE_3200)
        out = bytearray()
        bits = C.create_string_buffer(8)
        pcm = np.concatenate([pcm, np.zeros((-len(pcm)) % N, np.int16)]).astype(np.int16)
        for i in range(0, len(pcm), N):
            self.lib.codec2_encode(h, bits, pcm[i:i + N].ctypes.data_as(C.POINTER(C.c_short)))
            out += bits.raw
        self.lib.codec2_destroy(h)
        return bytes(out)

    def decode(self, frames: bytes) -> np.ndarray:
        h = self.lib.codec2_create(MODE_3200)
        out = np.zeros(len(frames) // 8 * N, np.int16)
        for k in range(len(frames) // 8):
            self.lib.codec2_decode(h, out[k * N:].ctypes.data_as(C.POINTER(C.c_short)), frames[8 * k:8 * k + 8])
        self.lib.codec2_destroy(h)
        return out


def c2fx(mode: str, data: bytes, tmp: pathlib.Path) -> bytes:
    i, o = tmp / f"c2fx_in.{mode}", tmp / f"c2fx_out.{mode}"
    i.write_bytes(data)
    subprocess.run([str(C2FX), mode, str(i), str(o)], check=True, capture_output=True)
    return o.read_bytes()


def c2fx_encode(pcm, tmp):
    return c2fx("enc", pcm.astype("<i2").tobytes(), tmp)[8:]      # the first frame is the fixed start-up frame


def c2fx_decode(frames, tmp):
    return np.frombuffer(c2fx("dec", frames, tmp), "<i2").astype(np.int16)


# ---- the 3200 frame's first 14 bits: voicing x2, pitch (7, Gray), energy (5, Gray) --------------------------------
def gray_to_bin(g):
    b = 0
    while g:
        b ^= g
        g >>= 1
    return b


def unpack3200(frames: bytes):
    out = []
    for k in range(len(frames) // 8):
        v = int.from_bytes(frames[8 * k:8 * k + 2], "big")
        out.append(((v >> 15) & 1, (v >> 14) & 1, gray_to_bin((v >> 7) & 0x7F), gray_to_bin((v >> 2) & 0x1F)))
    return np.array(out)


def wo_hz(idx):
    return 50.0 + idx * (400.0 - 50.0) / 127.0       # Codec 2: Wo quantized linearly from 50 to 400 Hz in 128 steps


# ---- signal measures ----------------------------------------------------------------------------------------------
def frames_spec(x, nfft=512):
    n = len(x) // N
    w = np.hanning(N)
    X = np.stack([x[k * N:(k + 1) * N] * w for k in range(n)]) if n else np.zeros((0, N))
    P = np.abs(np.fft.rfft(X, nfft, axis=1)) ** 2
    f = np.fft.rfftfreq(nfft, 1 / FS)
    band = (f >= 300) & (f <= 3400)
    return 10 * np.log10(P[:, band] + 1e-3), 10 * np.log10(np.sum(X.astype(float) ** 2, axis=1) + 1e-3)


def align(ref, out, max_lag=1200):
    """Lag (samples) of out behind ref, from the frame energy envelopes at 1-sample resolution near the peak."""
    a = ref.astype(float)
    b = out.astype(float)
    ea = np.convolve(a * a, np.ones(80), "same")
    eb = np.convolve(b * b, np.ones(80), "same")
    n = min(len(ea), len(eb)) - max_lag
    best, lag = -1.0, 0
    for L in range(0, max_lag, 4):
        c = np.dot(ea[:n], eb[L:L + n]) / (np.linalg.norm(ea[:n]) * np.linalg.norm(eb[L:L + n]) + 1e-9)
        if c > best:
            best, lag = c, L
    for L in range(max(0, lag - 4), lag + 5):
        c = np.dot(ea[:n], eb[L:L + n]) / (np.linalg.norm(ea[:n]) * np.linalg.norm(eb[L:L + n]) + 1e-9)
        if c > best:
            best, lag = c, L
    return lag


def lsd(ref, out, lag=None):
    if lag is None:
        lag = align(ref, out)
    o = out[lag:]
    m = min(len(ref), len(o))
    Sr, Er = frames_spec(ref[:m].astype(float))
    So, _ = frames_spec(o[:m].astype(float))
    act = Er > Er.max() - 30
    if not act.any():
        return float("nan"), lag
    # Gain-normalized: a level difference is not distortion
    d = (Sr[act] - Sr[act].mean(1, keepdims=True)) - (So[act] - So[act].mean(1, keepdims=True))
    return float(np.mean(np.sqrt(np.mean(d ** 2, axis=1)))), lag


def f0_track(x):
    """Autocorrelation F0 per 20 ms (40 ms window), 60-400 Hz; 0 where unvoiced."""
    x = x.astype(float)
    out = []
    lo, hi = FS // 400, FS // 60
    for k in range(len(x) // N - 1):
        s = x[k * N:k * N + 2 * N]
        s = s - s.mean()
        e = np.dot(s, s)
        if e < 1e4 * len(s):
            out.append(0.0)
            continue
        r = np.correlate(s, s, "full")[len(s) - 1:]
        lag = lo + int(np.argmax(r[lo:hi]))
        out.append(FS / lag if r[lag] / r[0] > 0.55 else 0.0)
    return np.array(out)


def pitch_errors(ref, out, lag):
    fr, fo = f0_track(ref), f0_track(out[lag:])
    m = min(len(fr), len(fo))
    fr, fo = fr[:m], fo[:m]
    both = (fr > 0) & (fo > 0)
    if both.sum() == 0:
        return float("nan"), float("nan"), 0
    ratio = fo[both] / fr[both]
    gross = np.mean(np.abs(ratio - 1) > 0.2)
    octave = np.mean((np.abs(ratio - 2) < 0.2) | (np.abs(ratio - 0.5) < 0.05))
    return float(gross), float(octave), int(both.sum())


# ---- inputs -----------------------------------------------------------------------------------------------------
def synthetic():
    rng = np.random.default_rng(17)
    sig = {}
    t = np.arange(int(3.0 * FS)) / FS

    def vowel(f0_of_t, formants=((700, 130), (1200, 70), (2600, 160))):
        ph = 2 * np.pi * np.cumsum(f0_of_t) / FS
        x = np.zeros_like(t)
        f0max = np.max(f0_of_t)
        for h in range(1, int(3800 / f0max)):
            fh = h * f0_of_t
            a = sum(1 / (1 + ((fh - F) / B) ** 2) for F, B in formants) / h ** 0.5
            x += a * np.sin(h * ph)
        env = np.clip(np.minimum(t / 0.05, (t[-1] - t) / 0.05), 0, 1)
        return x * env

    for f0 in (95, 140, 220):
        x = vowel(np.full_like(t, f0, dtype=float))
        sig[f"vowel_{f0}hz"] = x
    sig["vowel_glide_90_250hz"] = vowel(90 + 160 * t / t[-1])
    x = vowel(110 + 15 * np.sin(2 * np.pi * 4 * t))
    sig["vowel_vibrato_110hz"] = x
    out = {}
    for k, x in sig.items():
        x = x / np.max(np.abs(x)) * 12000 + rng.normal(0, 30, len(x))
        out[k] = np.round(x).astype(np.int16)
    return out


def speech_inputs():
    files = {}
    raw = ROOT / "build" / "codec2" / "src" / "raw"
    for n in ("hts1a", "hts2a", "kristoff", "ve9qrp_10s"):
        p = raw / f"{n}.raw"
        if p.exists():
            files[f"codec2/{n}"] = np.fromfile(p, "<i2")
    tp = os.environ.get("RFOUNDRY_THIRD_PARTY")
    if tp:
        v = pathlib.Path(tp) / "c2fx" / "tests" / "data" / "voice"
        for p in sorted(v.glob("*.pcm")):
            files[f"c2fx/{p.stem}"] = np.fromfile(p, "<i2")
    return files


# ---- part 1 -------------------------------------------------------------------------------------------------------
def codec_chains(name, x, ref, tmp):
    rb = ref.encode(x)
    fb = c2fx_encode(x, tmp)
    outs = {"A ref>ref": ref.decode(rb), "B ref>c2fx": c2fx_decode(rb, tmp),
            "C c2fx>ref": ref.decode(fb), "D c2fx>c2fx": c2fx_decode(fb, tmp)}
    row = {"name": name, "seconds": len(x) / FS}
    for k, y in outs.items():
        d, lag = lsd(x, y)
        g, o, nv = pitch_errors(x, y, lag)
        row[k] = (d, g, o, nv, lag)
    # encoder parameters, c2fx against the reference, best frame offset
    pr, pf = unpack3200(rb), unpack3200(fb)
    best = None
    for off in (-2, -1, 0, 1, 2):
        a = pr[max(0, off):]
        b = pf[max(0, -off):]
        m = min(len(a), len(b))
        agree = np.mean(a[:m, 2] == b[:m, 2])
        if best is None or agree > best[0]:
            best = (agree, off, a[:m], b[:m])
    _, off, a, b = best
    voiced = (((a[:, 0] | a[:, 1]) & (b[:, 0] | b[:, 1])) > 0) & (a[:, 3] > 4)
    va = np.mean((a[:, 0] == b[:, 0]) & (a[:, 1] == b[:, 1]))
    if voiced.any():
        fa, fbz = wo_hz(a[voiced, 2]), wo_hz(b[voiced, 2])
        within2 = np.mean(np.abs(a[voiced, 2] - b[voiced, 2]) <= 2)
        r = fbz / fa
        octv = np.mean((np.abs(r - 2) < 0.25) | (np.abs(r - 0.5) < 0.07))
    else:
        within2 = octv = float("nan")
    de = np.mean(np.abs(a[:, 3] - b[:, 3]))
    row["enc"] = (va, within2, octv, de, int(voiced.sum()), off)
    return row


# ---- part 2 -------------------------------------------------------------------------------------------------------
def write_wav(path, x):
    import wave
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(FS)
        w.writeframes(x.astype("<i2").tobytes())


def air_frames(wav, cnr, tmp, seed):
    from m17link.core import IqReceiver
    iq = tmp / f"air_{cnr}.cf32"
    subprocess.run([str(CLI), "gen", "--mode", "voice", "--voice-wav", str(wav), "--codec", "3200", "--format", "cf32",
                    "--rate", "48000", "--cnr", str(cnr), "--seed", str(seed), "--out", str(iq)],
                   check=True, capture_output=True)
    a = np.fromfile(iq, "<f4")
    rx = IqReceiver(48000.0)
    import array
    for i in range(0, len(a), 96000):
        rx.feed(array.array("f", a[i:i + 96000].tobytes()))
    rx.flush()
    st = {}
    for e in rx.events:
        if e["event"] == "stream":
            st[e["fn"]] = (bytes.fromhex(e["payload"]), e["trusted"])
    rx.close()
    return st


def policy_audio(st, nfr, tmp, policy):
    """Decode with c2fx, as the radio does. Lost codec frames go to c2fx as NULL (its own concealment)."""
    frames, lost, gain = bytearray(), bytearray(), []
    for fn in range(nfr):
        p, ok = st.get(fn, (None, False))
        use = p is not None and (ok or policy == "decode")
        frames += p if use else bytes(16)
        lost += bytes([0 if use else 1]) * 2
        gain += [1.0 if use or policy != "silence" else 0.0] * 2
    (tmp / "lost.u8").write_bytes(bytes(lost))
    i, o = tmp / "pol.c2", tmp / "pol.s16"
    i.write_bytes(bytes(frames))
    subprocess.run([str(C2FX), "dec", str(i), str(o), str(tmp / "lost.u8")], check=True, capture_output=True)
    y = np.frombuffer(o.read_bytes(), "<i2")[:nfr * 2 * N].astype(float)
    y *= np.repeat(np.array(gain), N)[:len(y)]
    silent = np.mean([np.max(np.abs(y[k * N:(k + 1) * N])) < 1 for k in range(len(y) // N)])
    return np.round(y).astype(np.int16), float(silent)


def air_test(x, tmp, cnrs, seed=3):
    wav = tmp / "air.wav"
    write_wav(wav, x)
    clean = air_frames(wav, 200, tmp, seed)
    nfr = max(clean) + 1
    y0, sil0 = policy_audio(clean, nfr, tmp, "decode")
    rows = []
    for cnr in cnrs:
        st = air_frames(wav, cnr, tmp, seed)
        got = len(st)
        trusted = sum(1 for v in st.values() if v[1])
        bit_err = 0
        for fn, (p, _) in st.items():
            if fn in clean:
                bit_err += sum(bin(a ^ b).count("1") for a, b in zip(p, clean[fn][0]))
        bad_trusted = sum(1 for fn, (p, ok) in st.items() if ok and fn in clean and p != clean[fn][0])
        r = {"cnr": cnr, "frames": nfr, "received": got, "trusted": trusted, "bit_errors": bit_err,
             "trusted_wrong": bad_trusted}
        for pol in ("silence", "decode", "conceal"):
            y, sil = policy_audio(st, nfr, tmp, pol)
            d, _ = lsd(y0, y, 0)
            r[pol] = (d, max(0.0, sil - sil0))
        rows.append(r)
    return rows


# ---- part 3: what the radio's audio path can do to the codec --------------------------------------------------------
def level_and_timing(x, tmp):
    """c2fx enc -> c2fx dec (DM32 to DM32) with the input at other levels, clipped, and with audio underruns."""
    base = c2fx_decode(c2fx_encode(x, tmp), tmp)
    rows = []
    peak = np.max(np.abs(x.astype(float)))
    for db in (0, -6, -12, -20, -30, -40):
        g = 10 ** (db / 20) * 32000 / peak
        y = np.round(x.astype(float) * g).astype(np.int16)
        d, lag = lsd(y, c2fx_decode(c2fx_encode(y, tmp), tmp))
        rows.append((f"peak {db} dBFS", d))
    for over in (6, 12):
        y = np.clip(x.astype(float) * 10 ** (over / 20) * 32000 / peak, -32767, 32767).astype(np.int16)
        d, _ = lsd(y, c2fx_decode(c2fx_encode(y, tmp), tmp))
        rows.append((f"clipped {over} dB over full scale", d))
    frames = c2fx_encode(x, tmp)
    nf = len(frames) // 8
    for every in (50, 10, 5):
        lost = bytes(1 if (k % every) == every - 1 else 0 for k in range(nf))
        (tmp / "u.u8").write_bytes(lost)
        (tmp / "u.c2").write_bytes(frames)
        subprocess.run([str(C2FX), "dec", str(tmp / "u.c2"), str(tmp / "u.s16"), str(tmp / "u.u8")], check=True,
                       capture_output=True)
        y = np.frombuffer((tmp / "u.s16").read_bytes(), "<i2")
        d, _ = lsd(base, y, 0)
        rows.append((f"one underrun every {every * 20} ms (against no underrun)", d))
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=str(ROOT / "docs" / "development" / "VOICE_QUALITY_TABLES.md"))
    ap.add_argument("--quick", action="store_true", help="fewer inputs and CNR points (CI)")
    args = ap.parse_args()
    for p in (LIBC2, C2FX, CLI):
        if not p.exists():
            sys.exit(f"missing {p}: see the module docstring")
    ref = RefCodec2()
    inputs = {**speech_inputs(), **synthetic()}
    if args.quick:
        inputs = dict(list(inputs.items())[:2] + list(synthetic().items())[:2])
    L = ["## Part 1: the codec, c2fx (DM32 firmware) against the reference libcodec2", "",
         "LSD: log-spectral distance to the input, dB, 300-3400 Hz, gain-normalized, frames within 30 dB of the "
         "loudest (lower is better). Pitch: share of frames voiced in both where the output's F0 is off by more "
         "than 20 % (gross) / by an octave.", "",
         "| input | s | A ref>ref LSD | B ref>c2fx LSD | C c2fx>ref LSD | D c2fx>c2fx LSD | A gross/oct | C gross/oct "
         "| D gross/oct |", "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    enc = ["", "### The encoders' parameters, c2fx against the reference on the same input", "",
           "| input | voicing agrees | pitch index within 2 (voiced) | octave jumps (voiced) | energy index mean diff "
           "| voiced frames |", "|---|---:|---:|---:|---:|---:|"]
    agg = {k: [] for k in ("A ref>ref", "B ref>c2fx", "C c2fx>ref", "D c2fx>c2fx")}
    with tempfile.TemporaryDirectory() as td:
        tmp = pathlib.Path(td)
        for name, x in inputs.items():
            r = codec_chains(name, x, ref, tmp)
            for k in agg:
                agg[k].append(r[k])
            f = lambda k: f"{r[k][0]:.2f}"
            g = lambda k: f"{100 * r[k][1]:.1f} / {100 * r[k][2]:.1f} %"
            L.append(f"| {name} | {r['seconds']:.1f} | {f('A ref>ref')} | {f('B ref>c2fx')} | {f('C c2fx>ref')} | "
                     f"{f('D c2fx>c2fx')} | {g('A ref>ref')} | {g('C c2fx>ref')} | {g('D c2fx>c2fx')} |")
            va, w2, octv, de, nv, off = r["enc"]
            enc.append(f"| {name} | {100 * va:.1f} % | {100 * w2:.1f} % | {100 * octv:.1f} % | {de:.2f} | {nv} |")
            print(L[-1], flush=True)
        mean = lambda k, i: np.nanmean([v[i] for v in agg[k]])
        L.append(f"| **mean** | | **{mean('A ref>ref', 0):.2f}** | **{mean('B ref>c2fx', 0):.2f}** | "
                 f"**{mean('C c2fx>ref', 0):.2f}** | **{mean('D c2fx>c2fx', 0):.2f}** | "
                 f"{100 * mean('A ref>ref', 1):.1f} / {100 * mean('A ref>ref', 2):.1f} % | "
                 f"{100 * mean('C c2fx>ref', 1):.1f} / {100 * mean('C c2fx>ref', 2):.1f} % | "
                 f"{100 * mean('D c2fx>c2fx', 1):.1f} / {100 * mean('D c2fx>c2fx', 2):.1f} % |")
        L += enc
        sp = speech_inputs()
        xname = "codec2/ve9qrp_10s" if "codec2/ve9qrp_10s" in sp else (next(iter(sp)) if sp else "")
        x = sp[xname] if xname else next(iter(synthetic().values()))
        cnrs = (8, 12) if args.quick else (6, 8, 10, 12, 15, 20)
        x = x[:FS * 10]
        rows = air_test(x, tmp, cnrs)
        L += ["", f"## Part 2: the air path ({xname}, {len(x) / FS:.1f} s, encoded by the CLI with the reference "
              "codec, FM IQ at 48 kS/s, AWGN in 9 kHz, received by this project's IQ receiver, decoded by c2fx as on "
              "the radio)", "",
              "Against the clean decode of the same transmission (0.00 means identical audio). Silent: share of 20 ms "
              "blocks that went silent beyond the clean decode's own pauses. "
              "Trusted wrong: frames the receiver marked trusted whose bits differ from the clean transmission.", "",
              "| CNR dB | frames | received | trusted | trusted wrong | payload bit errors | silence: LSD / silent | "
              "decode anyway: LSD / silent | conceal: LSD / silent |", "|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
        for r in rows:
            c = lambda p: f"{r[p][0]:.2f} / {100 * r[p][1]:.1f} %"
            L.append(f"| {r['cnr']} | {r['frames']} | {r['received']} | {r['trusted']} | {r['trusted_wrong']} | "
                     f"{r['bit_errors']} | {c('silence')} | {c('decode')} | {c('conceal')} |")
            print(L[-1], flush=True)
        x3 = sp.get("codec2/hts1a", x)
        L += ["", "## Part 3: level, clipping and underruns (c2fx to c2fx, codec2/hts1a)", "",
              "LSD to the (scaled or clipped) input, except the underrun rows: against the same decode without "
              "underruns.", "", "| condition | LSD dB |", "|---|---:|"]
        for name, d in level_and_timing(x3, tmp):
            L.append(f"| {name} | {d:.2f} |")
            print(L[-1], flush=True)
    head = ["# Voice quality tables", "", "Generated by `tools/voice_quality/voice_quality.py`"
            + (" --quick" if args.quick else "") + "; the findings are in VOICE_QUALITY.md.", ""]
    pathlib.Path(args.out).write_text("\n".join(head + L) + "\n")
    print(f"tables written to {args.out}")
    # Regression gate (CI): c2fx must stay within 0.5 dB of the reference codec, and a clean enough
    # signal (CNR >= 10 dB) must reach the speaker bit-exact with no wrong frame marked trusted.
    bad = []
    if mean("D c2fx>c2fx", 0) - mean("A ref>ref", 0) > 0.5:
        bad.append("c2fx more than 0.5 dB LSD worse than the reference codec")
    for r in rows:
        if r["cnr"] >= 10 and (r["silence"][0] > 0.01 or r["trusted_wrong"] or r["received"] != r["frames"]):
            bad.append(f"air path not clean at CNR {r['cnr']} dB")
    if bad:
        sys.exit("FAIL: " + "; ".join(bad))
    print("voice regression gate: pass")


if __name__ == "__main__":
    main()
