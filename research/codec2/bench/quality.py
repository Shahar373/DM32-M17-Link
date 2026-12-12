# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Phase 5A: objective comparison of c2fx (3200) and the c2x1600 prototype (1600) against reference Codec 2.

For every speech file and mode it runs four chains through the host bench:
  ref->ref  reference encoder, reference decoder (the baseline)
  ref->fx   reference bits, fixed-point decoder          (decoder fidelity)
  fx->ref   fixed-point encoder, reference decoder       (encoder fidelity)
  fx->fx    the all-fixed-point chain a radio would run  (standalone)
and measures
  - STOI (pystoi, 0..1, higher is better) of each output against the input speech,
  - log-mel spectral distance (dB, 32 mel bands, 20 ms frames, active frames only) to the input, and between the
    fixed-point and reference decoders fed the same bits (how far the fixed-point decoder is from the reference),
  - bit-stream agreement of the two encoders, field by field (best frame alignment, 0 or 1 frame).
All signals are 8 kHz s16le. Nothing here is a listening test; see the report for what the numbers do not say.

  python3 quality.py --bench _work/host/c2bench --out results [--quick]
"""
import argparse
import hashlib
import json
import os
import pathlib
import subprocess
import sys
import tempfile

import numpy as np
from pystoi import stoi

HERE = pathlib.Path(__file__).resolve().parent
WORK = HERE.parent / "_work"

# Deterministic speech set: files at pinned commits (fetch.sh). Synthesized speech from c2fx (MIT) and the natural
# recordings shipped with Codec 2 (LGPL-2.1 repository; used here as test input only, never copied into this repo).
SPEECH = [
    ("c2fx/tests/data/voice/test_transmission.pcm", "synth, RadioFoundry phrase"),
    ("c2fx/tests/data/voice/low_voice.pcm", "synth, low pitch"),
    ("c2fx/tests/data/voice/high_voice.pcm", "synth, high pitch"),
    ("c2fx/tests/data/voice/ten_second_countdown.pcm", "synth, countdown"),
    ("codec2/raw/hts1a.raw", "natural, male"),
    ("codec2/raw/hts2a.raw", "natural, male"),
    ("codec2/raw/kristoff.raw", "natural, male"),
    ("codec2/raw/ve9qrp_10s.raw", "natural, off-air HF voice"),
]
FS = 8000


def read(p):
    return np.fromfile(p, dtype="<i2").astype(np.float64)


def mel_fb(n_fft=512, n_mels=32, fmin=60.0, fmax=3900.0):
    def hz2mel(f):
        return 2595 * np.log10(1 + f / 700)

    def mel2hz(m):
        return 700 * (10 ** (m / 2595) - 1)
    pts = mel2hz(np.linspace(hz2mel(fmin), hz2mel(fmax), n_mels + 2))
    bins = np.fft.rfftfreq(n_fft, 1 / FS)
    fb = np.zeros((n_mels, len(bins)))
    for m in range(n_mels):
        lo, c, hi = pts[m], pts[m + 1], pts[m + 2]
        fb[m] = np.clip(np.minimum((bins - lo) / (c - lo), (hi - bins) / (hi - c)), 0, None)
    return fb


FB = mel_fb()


def logmel(x, hop=160, n=512):
    w = np.hanning(n)
    frames = []
    for s in range(0, len(x) - n, hop):
        X = np.abs(np.fft.rfft(x[s:s + n] * w)) ** 2
        frames.append(10 * np.log10(FB @ X + 1e-3))
    return np.array(frames)


def align(ref, y, max_lag=800):
    """lag of y against ref from the envelope cross-correlation (vocoders keep the envelope, not the phase)"""
    def env(v):
        e = np.convolve(np.abs(v), np.ones(80) / 80, mode="same")
        return e - e.mean()
    a, b = env(ref), env(y)
    n = min(len(a), len(b))
    best, lag = -1e30, 0
    for L in range(-max_lag, max_lag + 1, 4):
        if L >= 0:
            c = np.dot(a[:n - L], b[L:n])
        else:
            c = np.dot(a[-L:n], b[:n + L])
        if c > best:
            best, lag = c, L
    for L in range(lag - 4, lag + 5):
        if L >= 0:
            c = np.dot(a[:n - L], b[L:n])
        else:
            c = np.dot(a[-L:n], b[:n + L])
        if c > best:
            best, lag = c, L
    if lag >= 0:
        y2 = y[lag:]
    else:
        y2 = np.concatenate([np.zeros(-lag), y])
    m = min(len(ref), len(y2))
    return ref[:m], y2[:m], lag


def mel_distance(a, b, active_from=None):
    A, B = logmel(a), logmel(b)
    n = min(len(A), len(B))
    A, B = A[:n], B[:n]
    ref = A if active_from is None else logmel(active_from)[:n]
    energy = ref.max(axis=1)
    act = energy > energy.max() - 40  # frames within 40 dB of the loudest: speech, not silence
    d = np.sqrt(np.mean((A[act] - B[act]) ** 2, axis=1))
    return float(np.mean(d))


def fields(bits, mode):
    """per-frame field tuples, decoded the same way for both encoders (Gray)"""
    def gray(v):
        n = v >> 1
        while n:
            v ^= n
            n >>= 1
        return v
    widths = ([1, 1, 7, 5] + [5] * 10) if mode == 3200 else ([1, 1, 7, 5, 1, 1, 7, 5] + [4] * 7 + [3, 3, 2])
    names = (["v0", "v1", "w0", "e"] + [f"lsp{j}" for j in range(10)]) if mode == 3200 else \
        (["v0", "v1", "w0a", "ea", "v2", "v3", "w0b", "eb"] + [f"lsp{j}" for j in range(10)])
    out = []
    for f in range(len(bits) // 8):
        v = int.from_bytes(bits[8 * f:8 * f + 8], "big")
        pos, row = 64, []
        for w in widths:
            pos -= w
            row.append(gray((v >> pos) & ((1 << w) - 1)))
        out.append(row)
    return names, np.array(out)


def bit_agreement(ref_bits, fx_bits, mode):
    names, R = fields(ref_bits, mode)
    _, F = fields(fx_bits, mode)
    best = None
    for off in (0, 1):  # c2fx's encoder emits one frame later
        n = min(len(R), len(F) - off)
        if n < 10:
            continue
        r, f = R[2:n], F[2 + off:n + off]  # skip start-up frames
        exact = float(np.mean(np.all(r == f, axis=1)))
        if best is None or exact > best["frames_identical"]:
            per = {nm: float(np.mean(r[:, i] == f[:, i])) for i, nm in enumerate(names)}
            mad = {nm: float(np.mean(np.abs(r[:, i] - f[:, i]))) for i, nm in enumerate(names)}
            best = {"frame_offset": off, "frames": int(len(r)), "frames_identical": exact,
                    "field_equal": per, "field_mean_abs_index_diff": mad}
    return best


def controls(bench, td):
    """negative controls: the metrics must fall when the bit-stream is damaged (1600, hts1a, fixed seed)"""
    src = WORK / "codec2/raw/hts1a.raw"
    x = read(src)
    run(bench, "enc", "ref", 1600, src, td / "c.bit")
    b = (td / "c.bit").read_bytes()
    rng = np.random.default_rng(1)
    masks = {"intact": 0, "LSP fields randomised": (1 << 36) - 1,
             "w0 fields randomised": (((1 << 7) - 1) << 55) | (((1 << 7) - 1) << 41)}
    res = {}
    for name, mask in masks.items():
        c = bytearray(b)
        for f in range(len(c) // 8):
            v = int.from_bytes(c[8 * f:8 * f + 8], "big")
            r = int(rng.integers(0, 2 ** 63)) * 2 + 1
            c[8 * f:8 * f + 8] = ((v & ~mask) | (r & mask)).to_bytes(8, "big")
        (td / "c2.bit").write_bytes(bytes(c))
        for dec in ("ref", "fx"):
            run(bench, "dec", dec, 1600, td / "c2.bit", td / "o.raw")
            xr, ya, _ = align(x, read(td / "o.raw"))
            res[f"{name}, {dec} decoder"] = {"stoi": round(float(stoi(xr, ya, FS)), 4),
                                            "mel_dist_db_to_input": round(mel_distance(xr, ya), 3)}
    return res


def run(bench, *a):
    p = subprocess.run([bench, *map(str, a), "--json"], capture_output=True, text=True, check=True)
    return json.loads(p.stdout)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bench", default=str(WORK / "host" / "c2bench"))
    ap.add_argument("--out", default=str(HERE.parent / "results"))
    ap.add_argument("--quick", action="store_true", help="first two files only")
    a = ap.parse_args()
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    rows, timing = [], {}
    speech = SPEECH[:2] if a.quick else SPEECH
    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td)
        for rel, desc in speech:
            src = WORK / rel
            x = read(src)
            sha = hashlib.sha256(src.read_bytes()).hexdigest()
            for mode in (3200, 1600):
                bits = {}
                for enc in ("ref", "fx"):
                    bp = td / f"{enc}.bit"
                    t = run(a.bench, "enc", enc, mode, src, bp)
                    timing.setdefault(f"enc {enc} {mode}", []).append(t)
                    bits[enc] = bp.read_bytes()
                outs = {}
                for enc in ("ref", "fx"):
                    (td / "b.bit").write_bytes(bits[enc])
                    for dec in ("ref", "fx"):
                        op = td / f"{enc}_{dec}.raw"
                        t = run(a.bench, "dec", dec, mode, td / "b.bit", op)
                        if enc == "ref":
                            timing.setdefault(f"dec {dec} {mode}", []).append(t)
                        outs[(enc, dec)] = read(op)
                row = {"file": rel, "desc": desc, "sha256": sha, "seconds": round(len(x) / FS, 2), "mode": mode,
                       "chains": {}}
                for (enc, dec), y in outs.items():
                    xr, ya, lag = align(x, y)
                    row["chains"][f"{enc}->{dec}"] = {
                        "delay_samples": lag,
                        "stoi": round(float(stoi(xr, ya, FS, extended=False)), 4),
                        "mel_dist_db_to_input": round(mel_distance(xr, ya), 3)}
                for enc in ("ref", "fx"):
                    r_, f_, _ = align(outs[(enc, "ref")], outs[(enc, "fx")])
                    row[f"decoder_mel_dist_db_fx_vs_ref_on_{enc}_bits"] = round(mel_distance(r_, f_, active_from=r_), 3)
                row["encoder_agreement"] = bit_agreement(bits["ref"], bits["fx"], mode)
                rows.append(row)
                c = row["chains"]
                print(f"{rel:48s} {mode}: STOI ref->ref {c['ref->ref']['stoi']:.3f} ref->fx {c['ref->fx']['stoi']:.3f} "
                      f"fx->ref {c['fx->ref']['stoi']:.3f} fx->fx {c['fx->fx']['stoi']:.3f} | "
                      f"dec dist {row['decoder_mel_dist_db_fx_vs_ref_on_ref_bits']:.2f} dB | "
                      f"enc frames identical {row['encoder_agreement']['frames_identical']:.2f}", file=sys.stderr)
        ctl = controls(a.bench, td)
    summ = {}
    for mode in (3200, 1600):
        rs = [r for r in rows if r["mode"] == mode]
        s = {}
        for ch in ("ref->ref", "ref->fx", "fx->ref", "fx->fx"):
            s[ch] = {"stoi_mean": round(float(np.mean([r["chains"][ch]["stoi"] for r in rs])), 4),
                     "stoi_min": round(float(np.min([r["chains"][ch]["stoi"] for r in rs])), 4),
                     "mel_dist_db_mean": round(float(np.mean([r["chains"][ch]["mel_dist_db_to_input"] for r in rs])), 3)}
        s["decoder_mel_dist_db_fx_vs_ref_mean"] = round(float(np.mean(
            [r["decoder_mel_dist_db_fx_vs_ref_on_ref_bits"] for r in rs])), 3)
        s["encoder_frames_identical_mean"] = round(float(np.mean(
            [r["encoder_agreement"]["frames_identical"] for r in rs])), 4)
        names = list(rs[0]["encoder_agreement"]["field_equal"].keys())
        s["encoder_field_equal_mean"] = {n: round(float(np.mean([r["encoder_agreement"]["field_equal"][n] for r in rs])), 4)
                                         for n in names}
        summ[mode] = s
    tim = {k: {"host_us_avg": round(float(np.mean([t["host_us_avg"] for t in v])), 2),
               "host_us_max": round(float(np.max([t["host_us_max"] for t in v])), 2),
               "frame_ms": v[0]["frame_ms"]} for k, v in timing.items()}
    res = {"speech": [{"file": r, "desc": d} for r, d in speech], "summary": summ, "host_timing": tim, "controls": ctl, "rows": rows,
           "note": "objective measures on the host; not a listening test and not a radio measurement"}
    (out / ("quality_quick.json" if a.quick else "quality.json")).write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps({"summary": summ, "host_timing": tim}, indent=1))


if __name__ == "__main__":
    main()
