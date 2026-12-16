#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Phase 22C Task A: the Codec 2 start-up click, 3200 (c2fx) and 1600 (c2x1600). HOST, SYNTHETIC inputs only.

    research/audio-lab/phase22c/build_click_study.sh          # builds build/click_study from the pinned sources
    python3 research/audio-lab/phase22c/click_study.py         # writes click_results.json and CLICK_RESULTS.md here

Every input is generated here (seeded); nothing touches a radio, a microphone or the network. The codecs are run by
build/click_study exactly as the firmware calls them; the remedies only drop, replace or prepend whole frames at the
decoder, prime the decoder with extra frames, or fade the decoder output. No codec source, golden vector or
production setting is changed.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
from scipy.signal import lfilter

HERE = Path(__file__).resolve().parent
TOOL = HERE / "build" / "click_study"
FS = 8000
N = 2 * FS                    # 2 s per input (a whole number of 1600 frames)
PAD = 640                     # two 1600 frames (four 3200 frames) of zeros after each input, to flush the encoder
LEAD = FS                     # warm reference: 1 s of digital silence before the same input (frame-aligned)
SPF = {3200: 160, 1600: 320}
DELAY = {3200: 320, 1600: 480}   # decoder output lag behind the encoder input (codecs.NOMINAL_DELAY, radio-fx)
BLOCK = 80                    # 10 ms
NBLK = 12                     # first 120 ms
STEADY = (4000, 15200)        # 0.5 .. 1.9 s
SPEECH_WIN = 640              # first 80 ms of decoded speech
VARIANTS = {3200: ["asis", "skip0", "prime", "prime_skip0", "fade40", "fade80"],
            1600: ["asis", "skip0", "neutral0", "prime", "prime_skip0", "fade40", "fade80", "diag_lsp0", "diag_nlsp"]}
LABEL = "HOST (x86-64) / SYNTHETIC inputs"


# ------------------------------------------------------------------------------------------------ inputs
def db(v: float) -> float:
    return float(20 * np.log10(v)) if v > 0 else -240.0


def to_i16(x: np.ndarray) -> tuple[np.ndarray, int]:
    y = np.round(x * 32768)
    clipped = int(np.sum((y > 32767) | (y < -32768)))
    return np.clip(y, -32768, 32767).astype(np.int16), clipped


def speech_like(n: int, level_db: float, *, abrupt: bool = False, seed: int = 5) -> np.ndarray:
    """Glottal pulse train (~120 Hz, slow contour, 1 % jitter) through three formant resonators, with a syllable
    envelope (about 4 syllables/s). abrupt: the first syllable is at full level from sample 0 (no rise)."""
    rng = np.random.default_rng(seed)
    t = np.arange(n) / FS
    f0 = 120 * (1 + 0.08 * np.sin(2 * np.pi * 0.7 * t))
    src = np.zeros(n)
    pos = 0.0
    while pos < n:
        i = int(pos)
        src[i] = 1.0
        pos += FS / f0[i] * (1 + 0.01 * rng.standard_normal())
    src = lfilter([1.0], [1, -1.6, 0.64], src)          # glottal pulse shape (double pole at 0.8: about -12 dB/oct)
    src += 0.02 * rng.standard_normal(n)                  # aspiration
    vowels = [(730, 1090, 2440), (300, 2290, 3010), (570, 840, 2410), (530, 1840, 2480)]
    bws = (90, 110, 170)
    syl, gap, rise = int(0.20 * FS), int(0.07 * FS), int(0.03 * FS)
    y = np.zeros(n)
    env = np.zeros(n)
    s, k = 0, 0
    while s < n:
        e = min(s + syl, n)
        L = e - s
        a = np.ones(L)
        r = min(rise, L // 2)
        if not (abrupt and s == 0):
            a[:r] = 0.5 - 0.5 * np.cos(np.pi * np.arange(r) / r)
        a[L - r:] = 0.5 + 0.5 * np.cos(np.pi * np.arange(r) / r)
        env[s:e] = a
        lo = max(0, s - 400)                              # let the resonators settle on earlier samples
        seg = src[lo:e]
        acc = np.zeros(seg.size)
        for f, b, g in zip(vowels[k % 4], bws, (1.0, 0.5, 0.25)):
            rr = np.exp(-np.pi * b / FS)
            acc += g * lfilter([1 - rr], [1, -2 * rr * np.cos(2 * np.pi * f / FS), rr * rr], seg)
        y[s:e] = acc[s - lo:]
        s = e + gap
        k += 1
    y *= env
    act = y[env > 0.5]
    return y * (10 ** (level_db / 20) / np.sqrt(np.mean(act ** 2)))


def inputs() -> dict:
    n = N
    t = np.arange(n) / FS
    rng = np.random.default_rng(22)
    d = {}
    d["silence"] = (np.zeros(n), "digital silence", None)
    d["noise_-60"] = (rng.standard_normal(n) * 10 ** (-60 / 20), "white noise, RMS -60 dBFS", None)
    d["sine440_-20"] = (10 ** (-20 / 20) * np.sin(2 * np.pi * 440 * t), "440 Hz sine, peak -20 dBFS, from sample 0", 0)
    d["sine1k_-6"] = (10 ** (-6 / 20) * np.sin(2 * np.pi * 1000 * t), "1 kHz sine, peak -6 dBFS, from sample 0", 0)
    d["speech_normal"] = (speech_like(n, -20), "speech-like, -20 dBFS active RMS, starts at 0 ms (30 ms rise)", 0)
    d["speech_low"] = (speech_like(n, -40), "speech-like, -40 dBFS active RMS, starts at 0 ms", 0)
    d["speech_loud"] = (speech_like(n, -6), "speech-like, -6 dBFS active RMS (clipped at int16), starts at 0 ms", 0)
    ab = speech_like(n, -20, abrupt=True)
    d["onset_abrupt"] = (ab, "speech-like -20 dBFS, first syllable at full level from sample 0", 0)
    fade = np.minimum(1.0, np.arange(n) / (0.2 * FS))
    d["onset_gradual"] = (ab * fade, "the abrupt signal with a 200 ms linear fade-in", 0)
    d["speech_at_100ms"] = (np.concatenate([np.zeros(800), speech_like(n, -20)])[:n],
                            "speech_normal starting at 100 ms (800 zero samples first)", 800)
    return d


# ------------------------------------------------------------------------------------------------ codec runs
def run(args: list[str]) -> str:
    return subprocess.run([str(TOOL)] + args, check=True, capture_output=True, text=True).stdout


def encode(tmp: Path, mode: int, x16: np.ndarray, tag: str) -> Path:
    pin, bits = tmp / f"{tag}.raw", tmp / f"{tag}_{mode}.bits"
    np.concatenate([x16, np.zeros(PAD, np.int16)]).astype("<i2").tofile(pin)
    run(["enc", str(mode), str(pin), str(bits)])
    return bits


def decode(tmp: Path, mode: int, bits: Path, variant: str, neutral: str) -> np.ndarray:
    base = "asis" if variant.startswith("fade") else variant
    out = tmp / f"{bits.stem}_{base}.out"
    run(["dec", str(mode), base, str(bits), str(out), neutral])
    y = np.fromfile(out, dtype="<i2").astype(np.int32)
    if variant.startswith("fade"):                     # playback-side linear fade-in on the decoder output
        L = int(variant[4:]) * 8
        g = np.minimum(1.0, np.arange(y.size) / L)
        y = np.round(y * g).astype(np.int32)
    return y


def block_peaks(y: np.ndarray, nb: int = NBLK) -> list[int]:
    return [int(np.max(np.abs(y[b * BLOCK:(b + 1) * BLOCK]))) if y[b * BLOCK:(b + 1) * BLOCK].size else 0
            for b in range(nb)]


def snr_corr(ref: np.ndarray, est: np.ndarray) -> tuple[float | None, float | None]:
    ref = ref.astype(float); est = est.astype(float)
    if not np.any(ref) or not np.any(est):
        return None, None
    e = np.sum((ref - est) ** 2)
    snr = 10 * np.log10(np.sum(ref ** 2) / e) if e > 0 else 99.0
    c = float(np.corrcoef(ref, est)[0, 1])
    return round(float(snr), 2), round(c, 4)


# ------------------------------------------------------------------------------------------------ study
def main() -> int:
    if not TOOL.exists():
        print(f"{TOOL} missing: run build_click_study.sh first", file=sys.stderr)
        return 1
    t0 = time.time()
    neutral = {m: run(["neutral", str(m)]).strip() for m in (3200, 1600)}
    neutral_from_frame1 = {m: run(["neutral", str(m), "25", "1"]).strip() for m in (3200, 1600)}
    ins = inputs()
    res = {"label": LABEL, "fs": FS, "seconds": N / FS, "block_ms": 10, "first_ms": NBLK * 10,
           "delay_samples": DELAY, "neutral_frame": neutral, "neutral_frame_from_encoder_frame1": neutral_from_frame1,
           "variants": VARIANTS, "inputs": {}, "modes": {}}
    with tempfile.TemporaryDirectory(dir=HERE / "build") as td:
        tmp = Path(td)
        floor = {}
        for mode in (1600, 3200):                       # silence first: its warm steady peak is the noise floor
            res["modes"][mode] = {}
            for name, (x, desc, onset) in ins.items():
                x16, nclip = to_i16(x)
                res["inputs"][name] = {"desc": desc, "onset_sample": onset, "in_peak_dbfs": round(db(np.max(np.abs(x16)) / 32768), 2),
                                       "in_rms_dbfs": round(db(np.sqrt(np.mean((x16 / 32768.0) ** 2))), 2),
                                       "in_clipped_samples": nclip}
                bits = encode(tmp, mode, x16, name)
                raw = bits.read_bytes()
                frames = [raw[i:i + 8].hex() for i in range(0, 24, 8)]
                wbits = encode(tmp, mode, np.concatenate([np.zeros(LEAD, np.int16), x16]), name + "_warm")
                warm_full = decode(tmp, mode, wbits, "asis", neutral[mode])
                warm = warm_full[LEAD:LEAD + N]
                if name == "silence":
                    floor[mode] = max(int(np.max(np.abs(warm[STEADY[0]:STEADY[1]]))), 1)
                wpk = block_peaks(warm)
                entry = {"frame0": frames[0], "frame1": frames[1], "frame2": frames[2],
                         "frame0_all_zero": frames[0] == "00" * 8, "warm_peaks": wpk, "variants": {}}
                for v in VARIANTS[mode]:
                    y = decode(tmp, mode, bits, v, neutral[mode])[:N]
                    pk = block_peaks(y)
                    steady = int(np.max(np.abs(y[STEADY[0]:STEADY[1]])))
                    ref = [max(w, floor[mode]) for w in wpk]
                    flag = [p > 2 * r for p, r in zip(pk, ref)]
                    excess = [db(p / r) if p > 0 else -99 for p, r in zip(pk, ref)]
                    r = {"peaks_10ms": pk, "peak_120ms": max(pk), "peak_120ms_dbfs": round(db(max(pk) / 32768), 2),
                         "steady_peak": steady, "steady_peak_dbfs": round(db(steady / 32768), 2),
                         "click_blocks": [i for i, f in enumerate(flag) if f],
                         "click_ms": 10 * sum(flag),
                         "click_peak_dbfs": round(db(max(p for p, f in zip(pk, flag) if f) / 32768), 2) if any(flag) else None,
                         "max_excess_db_vs_warm": round(max(excess), 2)}
                    if onset is not None:
                        a = DELAY[mode] + onset
                        r["first80_vs_warm_snr_db"], r["first80_vs_warm_corr"] = snr_corr(warm[a:a + SPEECH_WIN], y[a:a + SPEECH_WIN])
                        asis = entry["variants"].get("asis", {}).get("_y")
                        if asis is not None:
                            r["first80_vs_asis_snr_db"], r["first80_vs_asis_corr"] = snr_corr(asis[a:a + SPEECH_WIN], y[a:a + SPEECH_WIN])
                        sd = int(np.max(np.abs(y[a:a + SPEECH_WIN])))
                        r["first80_peak_dbfs"] = round(db(sd / 32768), 2)
                    r["_y"] = y
                    entry["variants"][v] = r
                for v in entry["variants"].values():
                    v.pop("_y")
                res["modes"][mode][name] = entry
                print(f"{mode} {name:16s} frame0 {frames[0]} asis {entry['variants']['asis']['peaks_10ms'][:8]} "
                      f"click {entry['variants']['asis']['click_ms']} ms", flush=True)
        res["noise_floor_peak"] = floor
    res["runtime_s"] = round(time.time() - t0, 1)
    res["commands"] = ["research/audio-lab/phase22c/build_click_study.sh",
                       "python3 research/audio-lab/phase22c/click_study.py"]
    res["lsp_fields"] = {"zero_frame": lsp_fields("00" * 8), "neutral_1600": lsp_fields(neutral[1600])}
    (HERE / "click_results.json").write_text(json.dumps(res, indent=1) + "\n")
    print("wrote", HERE / "click_results.json", res["runtime_s"], "s")
    write_md(json.loads(json.dumps(res)))      # string keys, as in the file
    return 0


# ------------------------------------------------------------------------------------------------ report
LSP_GRID = [(225, 25, 4), (325, 25, 4), (500, 50, 4), (700, 100, 4), (950, 100, 4), (1100, 100, 4), (1500, 100, 4),
            (2300, 100, 3), (2500, 100, 3), (2900, 200, 2)]       # research/codec2/c2x1600/c2x1600.c grid[]


def lsp_fields(hexbits: str) -> dict:
    """The 1600 frame's fields (c2x1600 bit layout, Gray coded), and the LSP grid values in Hz."""
    bits = "".join(f"{b:08b}" for b in bytes.fromhex(hexbits))
    p = 0

    def get(w):
        nonlocal p
        v = int(bits[p:p + w], 2); p += w
        n = v >> 1
        while n:
            v ^= n; n >>= 1
        return v
    head = [get(1), get(1), get(7), get(5), get(1), get(1), get(7), get(5)]
    idx = [get(w) for _, _, w in LSP_GRID]
    return {"v": [head[0], head[1], head[4], head[5]], "w0_idx": [head[2], head[6]], "energy_idx": [head[3], head[7]],
            "lsp_idx": idx, "lsp_hz": [f + s * i for (f, s, _), i in zip(LSP_GRID, idx)]}


def _pk(lst, n=8):
    return ", ".join(str(v) for v in lst[:n])


def write_md(res: dict) -> None:
    M = res["modes"]
    ins = res["inputs"]
    speech = [k for k, v in ins.items() if v["onset_sample"] is not None and k.startswith(("speech", "onset"))]
    L = ["# Phase 22C: Codec 2 start-up click (3200 and 1600)", "",
         f"**Label: {res['label']}.** Radio fixed-point codecs: c2fx 1.0.0 (d0b42dc, 3200) and c2x1600 (1600), "
         "compiled unchanged from the pinned sources and called as the firmware calls them (20 ms calls, 1600 in "
         "halves). No radio, microphone, network or real recording. Generated by `click_study.py`; raw numbers in "
         "`click_results.json`.", "",
         "Commands:", "", "```sh", "research/audio-lab/phase22c/build_click_study.sh",
         "python3 research/audio-lab/phase22c/click_study.py", "```", "",
         "Definitions: *peaks* = max |x| per 10 ms block of the decoder output from its first sample; *warm "
         "reference* = the same input encoded after 1 s of digital silence (frame-aligned) and decoded, so the codec "
         "has no start-up; *click ms* = 10 ms blocks in the first 120 ms whose peak exceeds 2x max(warm reference "
         f"block peak, noise floor) (floor = warm steady peak of digital silence: {res['noise_floor_peak']}); "
         "*excess* = largest block peak over that reference, dB; *first 80 ms* = the decoded speech window starting "
         f"at the codec delay ({res['delay_samples']} samples) plus the input onset, compared with the warm "
         "reference (SNR, correlation). Steady peak = max |x| over 0.5-1.9 s.", "",
         "## 1. Frame 0 (verification of the Phase 25.1 claim)", "",
         "| mode | frame 0 for every one of the 10 inputs | all-zero | encoder's frame for digital silence after warm-up |",
         "|---|---|---|---|"]
    for m in ("1600", "3200"):
        f0 = sorted({e["frame0"] for e in M[m].values()})
        L.append(f"| {m} | {', '.join(f0)} | {all(e['frame0_all_zero'] for e in M[m].values())} | "
                 f"{res['neutral_frame'][m]} |")
    z, n = res["lsp_fields"]["zero_frame"], res["lsp_fields"]["neutral_1600"]
    L += ["", "1600 fields (c2x1600 layout): the all-zero frame and the neutral silence frame differ **only in the LSP "
          "indices**; voicing, w0 and energy are 0 in both.", "",
          "| frame | voicing | w0 idx | energy idx | LSP idx | LSP Hz (grid) |", "|---|---|---|---|---|---|",
          f"| all-zero (frame 0) | {z['v']} | {z['w0_idx']} | {z['energy_idx']} | {z['lsp_idx']} | {z['lsp_hz']} |",
          f"| neutral {res['neutral_frame']['1600']} | {n['v']} | {n['w0_idx']} | {n['energy_idx']} | {n['lsp_idx']} | {n['lsp_hz']} |",
          ""]
    for m in ("1600", "3200"):
        L += [f"## {2 if m == '1600' else 3}. {m}: as shipped (decode from frame 0)", "",
              "| input | peaks 0-80 ms | peak 0-120 ms dBFS | steady peak | click ms | click peak dBFS | excess dB |",
              "|---|---|---|---|---|---|---|"]
        for k, e in M[m].items():
            a = e["variants"]["asis"]
            L.append(f"| {k} | {_pk(a['peaks_10ms'])} | {a['peak_120ms_dbfs']} | {a['steady_peak']} | {a['click_ms']} | "
                     f"{a['click_peak_dbfs'] if a['click_peak_dbfs'] is not None else '-'} | {a['max_excess_db_vs_warm']} |")
        L += ["", "Warm reference peaks 0-80 ms, same inputs: " + "; ".join(
            f"{k} {_pk(e['warm_peaks'])}" for k, e in M[m].items() if k in ("silence", "speech_normal", "sine1k_-6")), ""]
    L += ["## 4. Source attribution (1600, digital silence)", "",
          "| frame 0 decoded as | peaks 0-80 ms | click ms | click peak dBFS |", "|---|---|---|---|"]
    names = {"asis": "all-zero frame (as shipped)", "diag_lsp0": "neutral frame with LSP indices set to 0",
             "diag_nlsp": "all-zero frame with the neutral frame's LSP indices", "neutral0": "neutral frame"}
    for v, t in names.items():
        a = M["1600"]["silence"]["variants"][v]
        L.append(f"| {t} | {_pk(a['peaks_10ms'])} | {a['click_ms']} | {a['click_peak_dbfs'] or '-'} |")
    for m in ("1600", "3200"):
        L += ["", f"## {5 if m == '1600' else 6}. Remedies, {m} (playback only; codec and golden vectors unchanged)", "",
              "| remedy | silence peaks 0-80 ms | silence click ms / peak dBFS | inputs with a click (of 10) | "
              "worst click peak dBFS | first-80 ms SNR vs warm, speech inputs (min / median dB) | corr (min) |",
              "|---|---|---|---|---|---|---|"]
        for v in res["variants"][m]:
            if v.startswith("diag"):
                continue
            s = M[m]["silence"]["variants"][v]
            allv = [e["variants"][v] for e in M[m].values()]
            nck = sum(1 for a in allv if a["click_ms"] > 0)
            worst = max((a["click_peak_dbfs"] for a in allv if a["click_peak_dbfs"] is not None), default=None)
            sn = [M[m][k]["variants"][v]["first80_vs_warm_snr_db"] for k in speech]
            cr = [M[m][k]["variants"][v]["first80_vs_warm_corr"] for k in speech]
            L.append(f"| {v} | {_pk(s['peaks_10ms'])} | {s['click_ms']} / {s['click_peak_dbfs'] or '-'} | {nck} | "
                     f"{worst if worst is not None else '-'} | {min(sn)} / {round(float(np.median(sn)), 2)} | {min(cr)} |")
        L += ["", f"Click ms per input and remedy ({m}):", "",
              "| input | " + " | ".join(v for v in M[m]["silence"]["variants"] if not v.startswith("diag")) + " |",
              "|---|" + "---|" * sum(1 for v in M[m]["silence"]["variants"] if not v.startswith("diag"))]
        for k, e in M[m].items():
            L.append(f"| {k} | " + " | ".join(str(a["click_ms"]) for v, a in e["variants"].items()
                                               if not v.startswith("diag")) + " |")
    L += ["", "## 7. Inputs (SYNTHETIC, seeded, 2 s, 8 kHz int16)", "", "| id | description | peak dBFS | RMS dBFS | clipped samples |",
          "|---|---|---|---|---|"]
    for k, v in ins.items():
        L.append(f"| {k} | {v['desc']} | {v['in_peak_dbfs']} | {v['in_rms_dbfs']} | {v['in_clipped_samples']} |")
    L += ["", FINDINGS, ""]
    (HERE / "CLICK_RESULTS.md").write_text("\n".join(L) + "\n")
    print("wrote", HERE / "CLICK_RESULTS.md")


FINDINGS = """## 8. Findings (HOST / SYNTHETIC; interpretation of the tables above)

Measured:

- **Only 1600 is affected.** At 1600 the first decoded 120 ms carry the same added transient for every input (the
  first four blocks are bit-identical across all ten inputs: 106, 385, 772, 956), peaking at 956 = -30.7 dBFS in
  the 30-40 ms block and lasting 50-70 ms above 2x the warm reference. At 3200 no input shows more than 0.4 dB over
  the warm reference except white noise at -60 dBFS: two blocks at -51.8 dBFS, 7.6 dB over the warm reference,
  one of which remains with the frame-0 skip, none with priming; the warm reference itself peaks at 384 (-38.6 dBFS)
  in the same window. This is the noise-like signal varying, not a start-up transient (22 dB below the 1600 click).
- **Source: frame 0 of c2x1600's encoder** (`research/codec2/c2x1600/c2x1600.c`, `c2x1600_encode_half`, the
  `c2x1600_idx z = {0}` branch taken while `e->ready == 0`). It is all-zero for every input (table 1). Its
  voicing, w0 and energy fields equal those of a real silence frame (all 0); **only its LSP indices differ**: index
  0 on every grid puts the ten LSPs at 225, 325, 500, 700, 950, 1100, 1500, 2300, 2500, 2900 Hz, close pairs that
  make a peaky envelope, where real silence encodes 225 ... 3500 Hz spread evenly. Decoding the neutral frame with its
  LSPs zeroed reproduces the click bit for bit; the zero frame with the neutral LSPs removes it (table 4). The tail
  to 70 ms is frame 1's sub-frames 0-2, which interpolate from frame 0's LSPs, plus the overlap-add.
- c2fx (3200) has no equivalent: its first frame is a fixed, valid silence frame (000009439ce42108, as c2fx.h
  documents) and decodes at the noise floor.
- Remedies (1600): replacing frame 0 by the neutral silence frame (`neutral0`) or dropping it and playing 40 ms of
  silence (`skip0`) removes the click: `neutral0` on all ten inputs, `skip0` on nine (on the 1 kHz -6 dBFS sine one
  10 ms block at -37.5 dBFS remains). `neutral0` also matches the warm reference best in the first 80 ms of speech
  (SNR 27.8-54.0 dB); `skip0` decodes frame 1 in the decoder's start-up mode, so its first 80 ms are further from
  the warm reference (16.9-40.2 dB on speech, 3.0 dB on the 1 kHz sine) but carry no click.
  Priming alone (`prime`) does not help (peak 1152, -29.1 dBFS: the zero frame itself is loud); priming plus the
  skip (`prime_skip0`) is as good as `neutral0`. A 40 ms fade-in leaves the click almost intact (848 at 30-40 ms,
  60 ms flagged); an 80 ms fade lowers it to -37.8 dBFS but still flags 50 ms and, at 3200, cuts the first 80 ms of
  speech starting at 0 ms (SNR vs warm 15.2-23.2 dB instead of 32.0-68.5 dB).
- Frame 0 carries no input audio at either rate (the encoders emit the previous frame; frame k describes input frame
  k - 1), so dropping or replacing it loses nothing.
- Separate from the start-up click: pure tones show an onset overshoot at both rates **with the warm reference too**
  (1600, 1 kHz -6 dBFS: 25323 in the 60-70 ms block against a steady 744; 3200: 18459 against 4055). It is a property
  of how both codecs code a tone onset, not of frame 0; speech-like inputs show no such overshoot.

Not verified: whether the radio's 1600 TX path transmits this placeholder frame (then other receivers would click
too); this needs a source review of the TX path and an SDR capture (Phase 25.1 hardware plan C-3). Nothing here was
run on a radio.

Recommendation (separate from the measurements): for the diagnostic playback, substitute the neutral silence frame
for 1600 frame 0 (or skip frame 0 and output 40 ms of silence); do not rely on a fade or on priming. The upstream
fix (encoder emits a valid silence frame instead of all-zero indices) changes the 1600 golden vectors and belongs to
the codec owner.
"""

if __name__ == "__main__":
    if sys.argv[1:] == ["--md-only"]:
        write_md(json.loads((HERE / "click_results.json").read_text()))
        sys.exit(0)
    sys.exit(main())
