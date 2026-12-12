# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Phase 5B: encoder pitch tests for Codec 2 1600 (c2x1600 on c2fx, and reference Codec 2 for comparison).

Synthetic voiced speech-like signals with a known fundamental are encoded by both 1600 encoders through the host bench
(c2bench). The w0 fields of the bit-streams (sub-frames 1 and 3 of each 40 ms frame; 50 + 2.734 * index Hz on both
encoders) are compared with the true f0 at those instants. Per signal and encoder:
  gross    share of voiced-coded sub-frames whose pitch is more than 20 % off
  octave   share at about 2x or 0.5x (within 10 %): the error that makes voice sound wrong
  unvoiced share of sub-frames coded unvoiced (all signals are voiced throughout, so this is a voicing miss)
  fine     median |error| in % over the sub-frames that are not gross errors, at the instant each encoder's w0
           describes (its analysis offset, found per encoder on the clean set and reported as lag_samples)
Real speech has no true pitch, so there the two encoders are compared with each other (speech_fx_vs_ref): agreement
within 2 index steps (5.5 Hz) and within 10 %, and the share of octave disagreements, on sub-frames both call voiced.
Signals: Rosenberg glottal pulses at f0 from 60 to 390 Hz (+-3 % vibrato, 1 % jitter) through a three-formant vocal
tract cycling /a/ /i/ /u/ every 0.5 s; a clean case, a noisy case (15 dB SNR) and a telephone-band case (300-3400 Hz:
the fundamental, and for low voices the second harmonic, removed; the classic octave-error trap). The first 0.2 s (tracker start-up) are not scored.

  python3 pitch_test.py --bench _work/host/c2bench --out results/pitch.json [--gate]

--gate exits 1 if c2x1600's octave or gross rate on any set exceeds the limits recorded in GATE below, so a
change that makes pitch worse fails the research tests (the limits are today's values plus a margin, not targets).
Nothing here is a listening test, and the signals are synthetic.
"""
import argparse
import json
import pathlib
import subprocess
import sys
import tempfile

import numpy as np
from scipy import signal

WORK = pathlib.Path(__file__).resolve().parent.parent / "_work"
FS = 8000
F0S = [60, 70, 85, 100, 120, 150, 180, 220, 260, 300, 350, 390]
SECONDS = 3.0
SKIP_S = 0.2
# Upper limits for c2x1600 (octave share, gross share), set from the Phase 5B measurement plus margin.
# Measured 2026-12-12 (octave, gross): clean 0.003 / 0.031, noisy 0.026 / 0.117, phone 0.029 / 0.055.
GATE = {"clean": (0.02, 0.06), "noisy": (0.05, 0.16), "phone": (0.05, 0.09)}


# Vowels as three formants (Hz, bandwidth Hz), cycled every 0.5 s: /a/, /i/, /u/
VOWELS = [((730, 90), (1090, 110), (2440, 170)), ((270, 60), (2290, 100), (3010, 200)),
          ((300, 60), (870, 90), (2240, 150))]


def synth(f0, case, seed):
    """Rosenberg glottal pulses at f0 (with +-3 % vibrato and 1 % jitter) through a three-formant vocal tract."""
    rng = np.random.default_rng(seed)
    n = int(SECONDS * FS)
    t = np.arange(n) / FS
    f = f0 * (1 + 0.03 * np.sin(2 * np.pi * 4.5 * t))
    src = np.zeros(n)
    pos = 0.0
    while pos < n - 1:
        p = FS / f[int(pos)] * (1 + 0.01 * rng.standard_normal())
        tp, tn = 0.4 * p, 0.16 * p  # opening and closing phases of the glottal pulse
        k = np.arange(int(tp + tn) + 1)
        g = np.where(k <= tp, 0.5 * (1 - np.cos(np.pi * k / tp)), np.cos(np.pi * (k - tp) / (2 * tn)))
        g[k > tp + tn] = 0
        a = int(pos)
        m = min(len(g), n - a)
        src[a:a + m] += g[:m]
        pos += p
    src = np.diff(src, prepend=0)  # lip radiation
    x = np.zeros(n)
    seg = int(0.5 * FS)
    for s0 in range(0, n, seg):
        y = src[max(0, s0 - 400):s0 + seg]
        for fc, bw in VOWELS[(s0 // seg) % 3]:
            r = np.exp(-np.pi * bw / FS)
            y = signal.lfilter([1 - r], [1, -2 * r * np.cos(2 * np.pi * fc / FS), r * r], y)
        x[s0:s0 + seg] = y[-min(seg, n - s0):]
    x = x / np.std(x)
    if case == "noisy":
        x = x + rng.normal(0, 10 ** (-15 / 20), n)
    if case == "phone":
        b, a = signal.butter(6, [300, 3400], btype="band", fs=FS)
        x = signal.lfilter(b, a, x)
    x = x / np.max(np.abs(x)) * 12000
    return x.astype(np.int16), f


def fields(frame):
    bits = int.from_bytes(frame, "big")
    pos = 64

    def get(w):
        nonlocal pos
        pos -= w
        v = (bits >> pos) & ((1 << w) - 1)
        g = v
        while g:  # Gray to binary
            g >>= 1
            v ^= g
        return v

    out = []
    for _ in range(2):
        va, vb = get(1), get(1)
        i = get(7)
        get(5)
        out.append((vb, i))  # the w0 field belongs to the second sub-frame of each pair (1 and 3)
    return out


def encode(bench, impl, x, tmp):
    pin, pout = tmp / "in.raw", tmp / "out.bit"
    x.tofile(pin)
    subprocess.run([bench, "enc", impl, "1600", str(pin), str(pout)], check=True, capture_output=True)
    return pout.read_bytes()


def score(data, f, lag):
    est, true = [], []
    unv = 0
    total = 0
    for fr in range(len(data) // 8):
        # Bits of frame fr describe input frame fr - 1 (one frame of encoder delay); the instant the w0 of sub-frame 1
        # or 3 describes is the end of that sub-frame plus the encoder's own analysis offset (lag, found per encoder).
        src = fr - 1
        for h, (voiced, idx) in enumerate(fields(data[8 * fr: 8 * fr + 8])):
            centre = src * 320 + (h + 1) * 160 - 1 + lag
            if centre < SKIP_S * FS or centre >= len(f):
                continue
            total += 1
            if not voiced:
                unv += 1
                continue
            est.append(50 + 350 / 128 * idx)
            true.append(f[centre])
    est, true = np.array(est), np.array(true)
    r = est / true if len(est) else np.array([1.0])
    gross = np.abs(r - 1) > 0.2
    octave = (np.abs(r - 2) < 0.2) | (np.abs(r - 0.5) < 0.05)
    fine = np.median(np.abs(r[~gross] - 1)) * 100 if (~gross).any() else 100.0
    n = max(len(est), 1)
    return {"subframes": total, "unvoiced": round(unv / max(total, 1), 4), "gross": round(float(gross.sum()) / n, 4),
            "octave": round(float(octave.sum()) / n, 4), "fine_pct": round(float(fine), 2)}


SPEECH = ["codec2/raw/hts1a.raw", "codec2/raw/hts2a.raw", "codec2/raw/kristoff.raw", "codec2/raw/ve9qrp_10s.raw",
          "c2fx/tests/data/voice/low_voice.pcm", "c2fx/tests/data/voice/high_voice.pcm"]


def speech_agreement(bench, tmp):
    """Real speech (Codec 2's and c2fx's test files, fetched, not committed): no true pitch, so the two encoders are
    compared with each other, sub-frame by sub-frame, at the relative shift (in sub-frames) that agrees best."""
    out = {}
    for rel in SPEECH:
        path = WORK / rel
        if not path.exists():
            continue
        x = np.fromfile(path, dtype=np.int16)
        seqs = {}
        for impl in ("fx", "ref"):
            d = encode(bench, impl, x, tmp)
            seqs[impl] = [fv for k in range(len(d) // 8) for fv in fields(d[8 * k: 8 * k + 8])]
        best = None
        for sh in range(-4, 5):
            pairs = [(seqs["fx"][i + sh], seqs["ref"][i]) for i in range(4, len(seqs["ref"]) - 4)
                     if 0 <= i + sh < len(seqs["fx"])]
            both = [(a[1], b[1]) for a, b in pairs if a[0] and b[0]]
            if not both:
                continue
            fa = np.array([50 + 350 / 128 * a for a, _ in both])
            fb = np.array([50 + 350 / 128 * b for _, b in both])
            r = fa / fb
            res = {"shift_subframes": sh, "both_voiced": len(both),
                   "exact": round(float(np.mean([a == b for a, b in both])), 4),
                   "within_2": round(float(np.mean([abs(a - b) <= 2 for a, b in both])), 4),
                   "within_10pct": round(float(np.mean(np.abs(r - 1) <= 0.1)), 4),
                   "octave": round(float(np.mean((np.abs(r - 2) < 0.2) | (np.abs(r - 0.5) < 0.05))), 4)}
            if best is None or res["within_2"] > best["within_2"]:
                best = res
        out[rel.split("/")[-1]] = best
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bench", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--gate", action="store_true")
    a = ap.parse_args()
    rows = []
    with tempfile.TemporaryDirectory() as td:
        tmp = pathlib.Path(td)
        sets = {(case, f0): synth(f0, case, 1000 + i) for case in ("clean", "noisy", "phone") for i, f0 in enumerate(F0S)}
        streams = {(k, impl): encode(a.bench, impl, sets[k][0], tmp) for k in sets for impl in ("fx", "ref")}
        speech = speech_agreement(a.bench, tmp)
    # Each encoder's analysis offset: the lag (in 80-sample steps) that minimises the fine error on the clean set
    lags = {}
    for impl in ("fx", "ref"):
        cost = {lag: np.mean([score(streams[(k, impl)], sets[k][1], lag)["fine_pct"] for k in sets if k[0] == "clean"])
                for lag in range(-480, 481, 80)}
        lags[impl] = min(cost, key=cost.get)
    for (case, f0) in sets:
        row = {"case": case, "f0": f0}
        for impl in ("fx", "ref"):
            row[impl] = score(streams[((case, f0), impl)], sets[(case, f0)][1], lags[impl])
        rows.append(row)
        print(f"{case:5s} {f0:3d} Hz  fx {row['fx']}  ref {row['ref']}", file=sys.stderr)
    summary = {}
    for case in ("clean", "noisy", "phone"):
        for impl in ("fx", "ref"):
            sel = [r[impl] for r in rows if r["case"] == case]
            summary.setdefault(case, {})[impl] = {
                k: round(float(np.mean([s[k] for s in sel])), 4) for k in ("unvoiced", "gross", "octave", "fine_pct")}
    out = {"note": "synthetic signals, host bench; not a listening test and not hardware", "lag_samples": lags,
           "summary": summary, "speech_fx_vs_ref": speech, "rows": rows}
    pathlib.Path(a.out).write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps({"lag_samples": lags, "summary": summary, "speech_fx_vs_ref": speech}, indent=1))
    if a.gate:
        bad = [c for c, (oc, gr) in GATE.items()
               if summary[c]["fx"]["octave"] > oc or summary[c]["fx"]["gross"] > gr]
        if bad:
            print(f"pitch gate FAILED on {bad}", file=sys.stderr)
            return 1
        print("pitch gate: PASS", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
