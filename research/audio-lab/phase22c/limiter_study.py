#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Phase 22C Task B: the radio mic limiter's ceiling (production 28000) against 24000, 20000, 16000 and 12000.
HOST, SYNTHETIC inputs only. The production limiter is not changed: the ceilings are run through the lab's bit-exact
Python port of RadioFoundry's hpf1 + miclimit (tools/audio-lab/audiolab/rfdsp.py, ceiling as a parameter) and the
radio fixed-point codecs (c2fx 3200, c2x1600 1600) of the audio lab's native backend.

    research/audio-lab/phase22c/build_native_lab.sh
    AUDIOLAB_NATIVE=$PWD/research/audio-lab/phase22c/build/native/libaudiolab_native.so \\
        python3 research/audio-lab/phase22c/limiter_study.py

Writes limiter_results.json and LIMITER_RESULTS.md next to this file.
"""
from __future__ import annotations

import ctypes
import json
import os
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
os.environ.setdefault("AUDIOLAB_NATIVE", str(HERE / "build" / "native" / "libaudiolab_native.so"))
sys.path.insert(0, str(ROOT / "research" / "audio-lab" / "phase22b"))
import run_22b as R  # noqa: E402  (Phase 22B helpers: raw_mic, ITEMS, _codec_metrics; imports audiolab)

codecs, corpus, metrics, rfdsp = R.codecs, R.corpus, R.metrics, R.rfdsp
try:
    from pystoi import stoi as pystoi_stoi
except ImportError:                                     # pystoi is optional; the lab's own STOI is always computed
    pystoi_stoi = None

FS = 8000
BACKEND = "radio-fx"
MODES = (3200, 1600)
CEILINGS = (28000, 24000, 20000, 16000, 12000)
STEPS = (5, 10)                                          # default step and the top step (as limiter_spot.py)
SECONDS = 5
LEVELS = dict(rfdsp.RAW_LEVELS)                          # quiet -68, normal -58, loud -48, shout -42 dBFS active RMS
LEVELS["shout_clipped"] = -6.0                           # raw mic so hot that the int16 input saturates before the chain
LABEL = "HOST (x86-64) / SYNTHETIC inputs; radio fixed-point codecs (radio-fx); bit-exact port of hpf1 + miclimit"


def db(v: float) -> float:
    return float(20 * np.log10(v)) if v > 0 else -240.0


def rms_dbfs(x) -> float:
    x = np.asarray(x, dtype=np.float64) / 32768
    return round(db(float(np.sqrt(np.mean(x ** 2)))), 2) if x.size else -240.0


def chain(raw: np.ndarray, step: int, ceiling: int):
    q8 = rfdsp.m17_gain_q8(step)
    pcm, info = rfdsp.m17_tx_chain(raw, q8, ceiling=ceiling)
    return pcm, info, q8


def linear_ref(raw: np.ndarray, q8: int) -> np.ndarray:
    """The same HPF and gain with no limiter and no int16 saturation: what a perfectly linear chain would give."""
    h, _ = rfdsp.m17_tx_chain(raw, rfdsp.MICLIMIT_UNITY)
    return h.astype(np.float64) * q8 / 256


def si_sdr(ref: np.ndarray, est: np.ndarray) -> float | None:
    ref = ref - ref.mean(); est = est.astype(np.float64) - est.mean()
    if not np.any(ref):
        return None
    a = np.dot(est, ref) / np.dot(ref, ref)
    e = est - a * ref
    return round(float(10 * np.log10(np.sum((a * ref) ** 2) / max(np.sum(e ** 2), 1e-12))), 2)


def thd(x: np.ndarray, f0: float, nh: int = 5) -> float:
    """THD in dB (harmonics 2..nh over the fundamental), Blackman-Harris window, on a steady 1 s segment."""
    seg = x[FS // 2: FS // 2 + FS].astype(np.float64)
    seg = seg - seg.mean()
    w = np.blackman(seg.size)
    S = np.abs(np.fft.rfft(seg * w))
    def band(f):
        k = int(round(f * seg.size / FS))
        return float(np.sum(S[max(k - 3, 0):k + 4] ** 2))
    fund = band(f0)
    harm = sum(band(f0 * h) for h in range(2, nh + 1) if f0 * h < FS / 2)
    return round(10 * np.log10(harm / fund), 2) if fund > 0 else None


def pre_metrics(pcm: np.ndarray, info: dict, ref_lin: np.ndarray | None) -> dict:
    a = np.abs(pcm.astype(np.int32))
    return {"in_peak_dbfs": round(db(a.max() / 32768), 2), "in_rms_dbfs": rms_dbfs(pcm),
            "in_ge32000_n": int(np.sum(a >= 32000)), "in_ge32000_pct": round(100 * float(np.mean(a >= 32000)), 4),
            "in_ge32767_n": int(np.sum(a >= 32767)),
            "limited_blocks_pct": round(100 * info["limited_blocks"] / max(info["blocks"], 1), 1),
            "limiter_low_gain_db": info["low_gain_db"], "set_gain_db": info["set_gain_db"],
            "limiter_si_sdr_db": si_sdr(ref_lin, pcm) if ref_lin is not None else None}


def codec_metrics(clean: np.ndarray | None, pcm: np.ndarray, mode: int) -> dict:
    run = codecs.run_codec(pcm.astype(np.float64) / 32768, mode, BACKEND,
                           delay_override=codecs.nominal_delay(BACKEND, mode))
    raw = run.raw_decoded.astype(np.int32)
    a = np.abs(raw)
    r = {"out_peak_dbfs": round(db(a.max() / 32768), 2) if a.size else -240.0, "out_rms_dbfs": rms_dbfs(raw),
         "out_clip_n": int(np.sum(a >= 32767)), "out_clip_pct": round(100 * float(np.mean(a >= 32767)), 4),
         "out_ge32000_pct": round(100 * float(np.mean(a >= 32000)), 4)}
    if clean is not None:
        y = run.decoded
        ref = clean[: y.size]
        r["stoi_lab"] = metrics._r(metrics.stoi(ref, y[: ref.size], FS), 4)
        r["stoi_pystoi"] = round(float(pystoi_stoi(ref, y[: ref.size], FS, extended=False)), 4) if pystoi_stoi else None
    return r


# ------------------------------------------------------------------------------------------------ 1. reproduction
def reproduce() -> dict:
    """limiter_spot.py (Phase 25.1): normal/loud/shout, steps 5 and 10, both voices, existing vs miclimit_16k, radio-fx;
    compared field by field with research/audio-lab/phase22b/results/limiter.json."""
    ref = json.loads((ROOT / "research/audio-lab/phase22b/results/limiter.json").read_text())["rows"]
    idx = {(r["item"], r["raw_level"], r["step"], r["chain"]): r for r in ref}
    sname = {5: "step5_default", 10: "step10_max"}
    out, n, same = [], 0, 0
    for iname, kw in R.ITEMS.items():
        clean = corpus.synth_speech(SECONDS, level_db=-20, **kw)
        for lname in ("normal", "loud", "shout"):
            raw = R.raw_mic(clean, R.RAW_LEVELS[lname])
            for step in STEPS:
                q8 = rfdsp.m17_gain_q8(step)
                for ch in ("existing", "miclimit_16k"):
                    pcm, _ = rfdsp.apply_chain(ch, raw, q8)
                    for m in MODES:
                        got = R._codec_metrics(clean[: pcm.size], pcm, m, BACKEND, 0)
                        want = idx[(iname, lname, sname[step], ch)][f"{BACKEND}_{m}"]
                        ok = all(got[k] == want[k] for k in ("stoi", "out_clip_pct", "out_peak_dbfs", "out_rms_dbfs"))
                        n += 1; same += ok
                        out.append({"item": iname, "level": lname, "step": step, "chain": ch, "mode": m,
                                    "got": got, "phase22b": {k: want[k] for k in got}, "identical": ok})
    return {"rows": out, "compared": n, "identical": same}


def c_chain_check() -> dict | None:
    """The Python port against RadioFoundry's own C (librfdsp_ref, ceiling 28000 only), on one loud input."""
    lib = Path(os.environ["AUDIOLAB_NATIVE"]).parent / "librfdsp_ref.so"
    if not lib.exists():
        return None
    L = ctypes.CDLL(str(lib))
    L.rr_m17_tx_chain.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint16,
                                  ctypes.c_int]
    res = {}
    for lname in ("normal", "shout", "shout_clipped"):
        clean = corpus.synth_speech(SECONDS, level_db=-20, **R.ITEMS["male"])
        raw = R.raw_mic(clean, LEVELS[lname])
        for step in STEPS:
            py, _, q8 = chain(raw, step, 28000)
            c = np.zeros_like(raw)
            n = raw.size // 160 * 160
            L.rr_m17_tx_chain(raw.ctypes.data, c.ctypes.data, n, 160, q8, 1)
            res[f"{lname}_step{step}"] = bool(np.array_equal(py, c[:n]))
    return res


# ------------------------------------------------------------------------------------------------ 2. ceilings
def study() -> dict:
    rows = []
    for iname, kw in R.ITEMS.items():
        clean = corpus.synth_speech(SECONDS, level_db=-20, **kw)
        for lname, lvl in LEVELS.items():
            raw = R.raw_mic(clean, lvl)
            raw_clip = int(np.sum(np.abs(raw.astype(np.int32)) >= 32767))
            for step in STEPS:
                for c in CEILINGS:
                    pcm, info, q8 = chain(raw, step, c)
                    row = {"input": f"{iname}_{lname}", "kind": "speech", "item": iname, "level": lname,
                           "raw_level_dbfs": lvl, "raw_clipped_n": raw_clip, "step": step, "ceiling": c}
                    row.update(pre_metrics(pcm, info, linear_ref(raw, q8)))
                    for m in MODES:
                        row[str(m)] = codec_metrics(clean[: pcm.size], pcm, m)
                    rows.append(row)
    # no speech: background noise only (office-like noise at two raw levels) and silence (DC + -84 dBFS floor)
    n = SECONDS * FS
    noise = corpus.office_noise(n)
    nz = {"noise_-60": noise / np.sqrt(np.mean(noise ** 2)) * 10 ** (-60 / 20),
          "noise_-50": noise / np.sqrt(np.mean(noise ** 2)) * 10 ** (-50 / 20)}
    for name, x in nz.items():
        raw = np.clip(np.round(x * 32768 + rfdsp.RAW_DC + np.random.default_rng(3).standard_normal(n)
                               * 10 ** (rfdsp.RAW_FLOOR_DB / 20) * 32768), -32768, 32767).astype(np.int16)
        _no_speech(rows, name, "noise", raw)
    _no_speech(rows, "silence", "silence", R.raw_mic(np.zeros(n) + 1e-9, -200))
    return {"rows": rows}


def _no_speech(rows, name, kind, raw):
    for step in STEPS:
        for c in CEILINGS:
            pcm, info, q8 = chain(raw, step, c)
            row = {"input": name, "kind": kind, "step": step, "ceiling": c, "raw_clipped_n": 0}
            row.update(pre_metrics(pcm, info, linear_ref(raw, q8)))
            for m in MODES:
                row[str(m)] = codec_metrics(None, pcm, m)
            rows.append(row)


def sine_thd() -> list:
    """1 kHz sine at the raw mic (DC + floor as the speech inputs), through the chain only: THD and SI-SDR vs linear."""
    out = []
    t = np.arange(2 * FS) / FS
    for lvl in (-45.0, -40.0, -35.0, -30.0):              # raw RMS dBFS; +33 dB at step 5 puts -45 just under 28000
        x = np.sqrt(2) * 10 ** (lvl / 20) * np.sin(2 * np.pi * 1000 * t)
        raw = np.clip(np.round(x * 32768 + rfdsp.RAW_DC), -32768, 32767).astype(np.int16)
        for step in STEPS:
            for c in CEILINGS:
                pcm, info, q8 = chain(raw, step, c)
                out.append({"raw_rms_dbfs": lvl, "step": step, "ceiling": c, "thd_db": thd(pcm, 1000),
                            "si_sdr_vs_linear_db": si_sdr(linear_ref(raw, q8)[FS // 2:], pcm[FS // 2:]),
                            "in_peak_dbfs": round(db(np.max(np.abs(pcm[FS // 2:].astype(int))) / 32768), 2),
                            "limited_blocks_pct": round(100 * info["limited_blocks"] / info["blocks"], 1)})
    return out


# ------------------------------------------------------------------------------------------------ report
def _f(v, nd=2):
    return "-" if v is None else (f"{v:.{nd}f}" if isinstance(v, float) else str(v))


def write_md(res: dict) -> None:
    rows = res["study"]["rows"]
    base = {(r["input"], r["step"]): r for r in rows if r["ceiling"] == 28000}
    for r in rows:
        b = base[(r["input"], r["step"])]
        r["d_in_rms_db"] = round(r["in_rms_dbfs"] - b["in_rms_dbfs"], 2)
        for m in MODES:
            r[str(m)]["d_out_rms_db"] = round(r[str(m)]["out_rms_dbfs"] - b[str(m)]["out_rms_dbfs"], 2)
    rp = res["reproduction"]
    L = ["# Phase 22C: limiter ceiling study (28000 production vs 24000, 20000, 16000, 12000)", "",
         f"**Label: {res['label']}.** No radio, microphone or network. The production limiter (ceiling 28000) is NOT "
         "changed; other ceilings exist only in this lab run. Raw numbers: `limiter_results.json`.", "",
         "Commands:", "", "```sh", "research/audio-lab/phase22c/build_native_lab.sh",
         "AUDIOLAB_NATIVE=$PWD/research/audio-lab/phase22c/build/native/libaudiolab_native.so \\",
         "    python3 research/audio-lab/phase22c/limiter_study.py", "```", "",
         f"Runtime {res['seconds']} s, no subsampling. Inputs: the lab's two synthetic voices "
         f"(`corpus.synth_speech`, male f0 115 Hz, female f0 210 Hz, {SECONDS} s) on the Phase 22B synthetic raw mic "
         "(DC 2750, -84 dBFS floor) at raw active-RMS levels " + ", ".join(f"{k} {v:g}" for k, v in LEVELS.items()) +
         " dBFS (`shout_clipped`: the synthetic raw mic itself saturates at int16 before the chain, see section 5); office-like noise only at -60 and -50 dBFS raw RMS; "
         "silence (DC + floor). Gain = DM-32UV mic chain, step 5 = +33.0 dB, step 10 = +43.0 dB. Codecs: c2fx 1.0.0 "
         "(3200) and c2x1600 (1600) as compiled for the radio. STOI against the clean voice: `stoi_lab` is the lab's "
         "implementation (the one Phase 22B used), `pystoi` the pystoi package (classic STOI).", "",
         "## Measured", "",
         "### 1. Reproduction of Phase 22B / 25.1", "",
         f"limiter_spot.py configuration (normal, loud and shout = its 24 rows, steps 5 and 10, both voices, 28000 vs 16000, radio-fx, both "
         f"codecs): **{rp['identical']} of {rp['compared']}** codec results identical to "
         "`research/audio-lab/phase22b/results/limiter.json` in STOI, output clip %, output peak and RMS.", ""]
    cc = res.get("c_chain_check")
    if cc is not None:
        L += [f"Python port vs RadioFoundry's C hpf1 + miclimit (librfdsp_ref, ceiling 28000), sample for sample: "
              + ", ".join(f"{k} {'identical' if v else 'DIFFERENT'}" for k, v in cc.items()) + ".", ""]
    L += ["Examples (from the reproduction): " + "; ".join(
        f"{r['item']} {r['level']} step {r['step']} {r['mode']} {r['chain']}: STOI {r['got']['stoi']}, clip "
        f"{r['got']['out_clip_pct']} %" for r in rp["rows"] if r["level"] == "shout" and r["item"] == "male"
        and ((r["step"] == 5 and r["mode"] == 3200) or (r["step"] == 10 and r["mode"] == 1600))), ""]
    L += ["### 2. Summary per ceiling (speech inputs; mean over 2 voices)", ""]
    for step in STEPS:
        L += [f"Step {step}:", "",
              "| level | ceiling | in peak dBFS | in RMS dBFS | in >=32000 % | limited blocks % | limiter SI-SDR dB | "
              "3200 STOI lab / pystoi | 3200 out RMS (d vs 28000) | 3200 out clip % | 1600 STOI lab / pystoi | "
              "1600 out RMS (d vs 28000) | 1600 out clip % |", "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for lname in LEVELS:
            for c in CEILINGS:
                rs = [r for r in rows if r["kind"] == "speech" and r.get("level") == lname and r["step"] == step
                      and r["ceiling"] == c]
                mn = lambda f: round(float(np.mean([f(r) for r in rs if f(r) is not None])), 4) \
                    if any(f(r) is not None for r in rs) else None  # noqa: E731
                cells = [lname, str(c), _f(mn(lambda r: r["in_peak_dbfs"])), _f(mn(lambda r: r["in_rms_dbfs"])),
                         _f(mn(lambda r: r["in_ge32000_pct"]), 4), _f(mn(lambda r: r["limited_blocks_pct"]), 1),
                         _f(mn(lambda r: r["limiter_si_sdr_db"]))]
                for m in ("3200", "1600"):
                    cells += [f"{_f(mn(lambda r: r[m]['stoi_lab']), 4)} / {_f(mn(lambda r: r[m]['stoi_pystoi']), 4)}",
                              f"{_f(mn(lambda r: r[m]['out_rms_dbfs']))} ({_f(mn(lambda r: r[m]['d_out_rms_db']))})",
                              _f(mn(lambda r: r[m]["out_clip_pct"]), 4)]
                L.append("| " + " | ".join(cells) + " |")
        L.append("")
    L += ["### 3. No speech: background noise and silence", "",
          "| input | step | ceiling | in RMS dBFS (d) | in peak dBFS | limited % | 3200 out RMS / peak dBFS | "
          "1600 out RMS / peak dBFS |", "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        if r["kind"] == "speech":
            continue
        L.append(f"| {r['input']} | {r['step']} | {r['ceiling']} | {r['in_rms_dbfs']} ({r['d_in_rms_db']}) | "
                 f"{r['in_peak_dbfs']} | {r['limited_blocks_pct']} | {r['3200']['out_rms_dbfs']} / "
                 f"{r['3200']['out_peak_dbfs']} | {r['1600']['out_rms_dbfs']} / {r['1600']['out_peak_dbfs']} |")
    L += ["", "### 4. Distortion indicator: 1 kHz sine through the chain only (no codec)", "",
          "THD = harmonics 2-5 over the fundamental on 0.5-1.5 s; SI-SDR vs the same HPF + gain without limiter or "
          "saturation (the limiter's own error).", "",
          "| raw RMS dBFS | step | " + " | ".join(f"{c} THD / SI-SDR / peak" for c in CEILINGS) + " |",
          "|---|---|" + "---|" * len(CEILINGS)]
    for lvl in sorted({s["raw_rms_dbfs"] for s in res["sine"]}):
        for step in STEPS:
            ss = {s["ceiling"]: s for s in res["sine"] if s["raw_rms_dbfs"] == lvl and s["step"] == step}
            L.append(f"| {lvl:g} | {step} | " + " | ".join(
                f"{_f(ss[c]['thd_db'])} / {_f(ss[c]['si_sdr_vs_linear_db'])} / {_f(ss[c]['in_peak_dbfs'])}"
                for c in CEILINGS) + " |")
    L += ["", "### 5. Per voice (shout and shout_clipped, step 10)", "",
          "| input | ceiling | in >=32000 n | raw clipped n | 3200 STOI lab | 3200 clip n | 1600 STOI lab | 1600 clip n |",
          "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        if r["kind"] == "speech" and r["level"] in ("shout", "shout_clipped") and r["step"] == 10:
            L.append(f"| {r['input']} | {r['ceiling']} | {r['in_ge32000_n']} | {r['raw_clipped_n']} | "
                     f"{r['3200']['stoi_lab']} | {r['3200']['out_clip_n']} | {r['1600']['stoi_lab']} | "
                     f"{r['1600']['out_clip_n']} |")
    L += ["", OBSERVATIONS, "", RECOMMENDATION, ""]
    (HERE / "LIMITER_RESULTS.md").write_text("\n".join(L) + "\n")
    print("wrote", HERE / "LIMITER_RESULTS.md")


OBSERVATIONS = """### 6. Observations (measured, HOST / SYNTHETIC)

- Quiet speech: identical at every ceiling and both steps (the limiter never engages). Normal speech: identical at
  step 5; at step 10 the 16000 ceiling limits 1.6 % of blocks (output -0.01 dB) and 12000 limits 45 % (-0.9 dB).
  Loud speech at step 5: identical down to 20000; 12000 limits 43 % of blocks (-0.9 dB, STOI -0.002 / -0.004).
- Shouted speech (shout at step 5, loud and shout at step 10, and the pre-clipped raw mic): every step down in ceiling
  raises STOI and lowers the decoded clipping monotonically. Shout, step 10, mean of both voices: 3200 STOI 0.779 /
  0.812 / 0.848 / 0.875 / 0.890 and decoded samples at full scale 0.273 / 0.189 / 0.067 / 0 / 0 % for 28000 / 24000
  / 20000 / 16000 / 12000; 1600 STOI 0.773 / 0.801 / 0.836 / 0.863 / 0.875, clipping 0.206 / 0.154 / 0.064 / 0.0024 /
  0 %. The output level cost of the same rows is 0 / -0.25 / -0.72 / -1.76 / -3.46 dB RMS.
- Before the encoder no sample reaches 32000 at any ceiling (the limiter caps at the ceiling, at most 28000 =
  -1.37 dBFS): **all full-scale samples are made by the codecs' decoders** overshooting an input that peaks at
  -1.4 dBFS. The male voice (f0 115 Hz) is hit much harder than the female voice (step 10 shout at 28000: 195 vs 26
  clipped samples at 3200; 168 vs 0 at 1600).
- The pre-clipped raw mic (`shout_clipped`, about 2.6 % of raw samples at int16) behaves like shout: lower ceilings
  remove the decoded clipping the same way; they cannot remove the raw clipping already in the input (its STOI stays
  0.02-0.05 below `shout` at 28000).
- Background noise only: at step 5 the -60 dBFS noise is never limited; -50 dBFS is limited only at 16000 (7.6 % of
  blocks) and 12000 (58 %). At step 10 -50 dBFS noise is limited almost all the time at every ceiling; lower ceilings
  cut the noise fed to the codec by 1.3 / 2.9 / 4.9 / 7.4 dB but the decoded noise by only 0.0-2.0 dB, and the decoded
  noise still reaches full scale at 28000 to 20000 (the codecs overshoot on loud noise too, even unlimited: -60 dBFS
  noise at step 10).
- Silence (DC + floor): identical at every ceiling. Its 1600 output peak of -30.7 dBFS is the start-up click of
  Task A (CLICK_RESULTS.md), not the limiter.
- Distortion indicator: on a steady 1 kHz tone the limiter adds no harmonic distortion at any ceiling (THD -52 to
  -88 dB, the same across ceilings at each level): miclimit is a per-block gain. Its cost is gain modulation, which
  SI-SDR against a linear chain shows on shouted speech (step 5 shout: 28.2 dB at 28000, 17.5-20.7 dB at 12000-24000).
  That cost is smaller, by STOI after the codec, than the codec overshoot clipping that a high ceiling allows.

Limits of this evidence: synthetic voices (crest factor about 10.5 dB, lower than real speech) through a model of the
radio chain; STOI does not penalise a lower level; no recording from the radio's microphone path exists (hardware
plan H-AUD-1); no listening test."""
RECOMMENDATION = """## Recommendations (separate from the measurements; nothing was changed)

- Keep the production ceiling at 28000 until H-AUD-1 (real microphone captures) and a listening test exist. This
  study changes no firmware, limiter or golden vector.
- If a change is pursued, the measured trade-off points to **16000** as the candidate (as Phase 22B proposed): it
  removes 98-100 % of the decoded full-scale samples on shouted speech at both rates (male shout step 10: 195 -> 0 at
  3200, 168 -> 2 at 1600), raises STOI by 0.04-0.13 per voice there (mean +0.09 to +0.10 for shout at step 10), is
  identical to 28000 for quiet and normal speech at the default step, and costs 0.7-2.2 dB of level on shouted
  speech (means 1.2-1.8 dB). **20000** is the conservative middle (about 70-75 % fewer clipped samples, -0.6 to -0.8 dB). **12000** gains
  little more STOI, costs about 3.5 dB on shouts and starts limiting normal speech at the top step and loud speech
  at the default step: not recommended.
- Confirm on hardware with low-pitched male voices first (they clip most), and check the decoded level against the
  receiver's AGC expectations before choosing between 16000 and 20000."""


def main() -> int:
    if not codecs.available_backends()[BACKEND]["available"]:
        print("radio-fx backend missing: run build_native_lab.sh (and set AUDIOLAB_NATIVE)", file=sys.stderr)
        return 1
    t0 = time.time()
    res = {"label": LABEL, "backend": codecs.available_backends()[BACKEND]["detail"], "ceilings": CEILINGS,
           "steps": STEPS, "levels_raw_dbfs": LEVELS, "seconds_per_input": SECONDS,
           "gain_db": {s: round(rfdsp.q8_db(rfdsp.m17_gain_q8(s)), 2) for s in STEPS}}
    res["reproduction"] = reproduce()
    print("reproduction:", res["reproduction"]["identical"], "of", res["reproduction"]["compared"], flush=True)
    res["c_chain_check"] = c_chain_check()
    print("C chain check:", res["c_chain_check"], flush=True)
    res["study"] = study()
    res["sine"] = sine_thd()
    res["seconds"] = round(time.time() - t0, 1)
    write_md(res)                                        # adds the 'd vs 28000' fields to the rows
    (HERE / "limiter_results.json").write_text(json.dumps(res, indent=1) + "\n")
    print("wrote", HERE / "limiter_results.json", res["seconds"], "s")
    return 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--md-only"]:
        write_md(json.loads((HERE / "limiter_results.json").read_text()))
        sys.exit(0)
    sys.exit(main())
