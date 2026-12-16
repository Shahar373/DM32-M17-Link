#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Phase 22B studies (HOST; inputs SYNTHETIC). Writes research/audio-lab/phase22b/results/*.json and *.md.

    python research/audio-lab/phase22b/run_22b.py memory|limiter|codec1600|examples|all

memory     22B.3  bytes for PCM / A-law / Codec 2 at 1-30 s, the diagnostic pool, against each profile's free RAM
limiter    22B.4  the radio's own mic chain (bit-exact hpf1 + miclimit) against candidates, through both codecs
codec1600  22B.5  1600 silence hiss, saturation threshold, repeatability, init, partial frames, fx vs reference
examples   genuine processed WAVs for the gallery (docs/development/ui-previews/phase22b/audio)

Every figure is labelled by how it was obtained. Nothing here touches a radio, a microphone or the network.
"""
from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools" / "audio-lab"))

from audiolab import adiag, codecs, corpus, metrics, rfdsp  # noqa: E402
from audiolab.wavio import write_wav  # noqa: E402

RES = Path(__file__).resolve().parent / "results"
FS = 8000


def _save(name: str, data: dict, md: str):
    RES.mkdir(parents=True, exist_ok=True)
    (RES / f"{name}.json").write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n")
    (RES / f"{name}.md").write_text(md)
    print(f"wrote {RES / name}.json/.md")


def _env() -> dict:
    av = codecs.available_backends()
    return {"label": "HOST (x86-64) / SYNTHETIC inputs", "platform": codecs.platform_summary(),
            "backends": {k: v["available"] for k, v in av.items()},
            "radio_fx": av.get("radio-fx", {}).get("detail")}


# ------------------------------------------------------------------------------------------------ 22B.3 memory
# Free RAM of each profile (MEASURED from linker maps in earlier phases; quoted, not re-measured here)
PROFILES = {
    "m17link-daily": {"free": 211456 - 181616, "src": "firmware/profiles.md (RAM 181,616 of 211,456 B)"},
    "m17link-integration": {"free": 27256, "src": "docs/memory/RAM_ANALYSIS.md §1 (B00)"},
    "m17link-lean": {"free": 47152, "src": "docs/memory/RAM_ANALYSIS.md §1 (B18)"},
    "m17link-lean-net": {"free": 37608, "src": "docs/memory/RAM_ANALYSIS.md §1 (B19)"},
}
BUDGET_SHARE = 0.25          # Phase 22B rule: a diagnostic may take at most a quarter of a profile's free static RAM
CTX_BYTES = 408              # sizeof(m17l_adiag_t) on CK803S (results/csky_adiag.txt)
CODEC_OWN = 1476 + 512 + 5392  # dedicated codec memory if the voice path's static buffers could NOT be lent


def memory():
    durs = [1, 2, 3, 5, 10, 15, 30]
    rows = []
    for s in durs:
        n = s * FS
        r = {
            "seconds": s,
            "pcm16_B": n * 2,
            "alaw_B": n,
            "c3200_B": (n // 160) * 8,
            "c3200_frames": n // 160,
            "c1600_B": (n // 320) * 8,
            "c1600_frames": n // 320,
            "diag_pool_B": adiag.pool_for_ms(s * 1000),          # A-law + 3200 + 1600 + flush frames
            "codec_only_pool_B": (n // 160 + 1) * 8 + (n // 320 + 1) * 8,
        }
        r["diag_total_reuse_B"] = r["diag_pool_B"] + CTX_BYTES
        r["diag_total_own_codec_B"] = r["diag_pool_B"] + CTX_BYTES + CODEC_OWN
        fits = {}
        for p, v in PROFILES.items():
            budget = int(v["free"] * BUDGET_SHARE)
            fits[p] = {"pool_pct_of_free": round(100 * r["diag_total_reuse_B"] / v["free"], 1),
                       "within_budget": r["diag_total_reuse_B"] <= budget,
                       "codec_only_within_budget": r["codec_only_pool_B"] + CTX_BYTES <= budget}
        r["profiles"] = fits
        rows.append(r)
    budget_ms = {}
    for p, v in PROFILES.items():
        b = max(int(v["free"] * BUDGET_SHARE) - CTX_BYTES, 0)
        budget_ms[p] = {"free_B": v["free"], "budget_B": int(v["free"] * BUDGET_SHARE), "pool_B": b,
                        "capacity_ms": {k: adiag.capacity_ms(b, k) for k in adiag.KINDS},
                        "source": v["src"]}
    # The proposed evaluation pool sizes and what each kind of take gets from them (the 10 s cap applies)
    pools = {n: {k: adiag.capacity_ms(n, k) for k in adiag.KINDS} for n in (4096, 6144, 8192, 12288, 16384, 26624)}
    data = {"env": {"label": "ARITHMETIC (exact) + CSKY-BUILD sizes + MEASURED free RAM quoted from earlier phases"},
            "rate": FS, "bits": 16, "block": 160, "budget_share": BUDGET_SHARE, "ctx_bytes": CTX_BYTES,
            "codec_state_if_own_B": CODEC_OWN, "rows": rows, "budget": budget_ms, "profiles": PROFILES,
            "pools": pools, "max_ms_cap": adiag.MAX_MS,
            "per_kind_bytes_per_s": {"compare": 8600, "original": 8000, "3200": 400, "1600": 200}}
    md = ["# Phase 22B.3 memory table (exact arithmetic)\n",
          "| s | PCM16 | A-law | 3200 | 1600 | diag pool (A-law+3200+1600) | + ctx (reuse codec) | + own codec state |",
          "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        md.append(f"| {r['seconds']} | {r['pcm16_B']:,} | {r['alaw_B']:,} | {r['c3200_B']:,} | {r['c1600_B']:,} | "
                  f"{r['diag_pool_B']:,} | {r['diag_total_reuse_B']:,} | {r['diag_total_own_codec_B']:,} |")
    md += ["", f"Budget rule: at most {int(BUDGET_SHARE * 100)} % of a profile's free static RAM.", "",
           "| profile | free | budget (pool after ctx) | compare | original | 3200 | 1600 |", "|---|---|---|---|---|---|---|"]
    for p, b in budget_ms.items():
        c = b["capacity_ms"]
        md.append(f"| {p} | {b['free_B']:,} | {b['budget_B']:,} ({b['pool_B']:,}) | {c['compare'] / 1000:g} s | "
                  f"{c['original'] / 1000:g} s | {c['3200'] / 1000:g} s | {c['1600'] / 1000:g} s |")
    md += ["", "Capacity per pool size (10 s cap; 0 = under 1 s, 'memory unavailable'):", "",
           "| pool B | compare | original | 3200 | 1600 |", "|---|---|---|---|---|"]
    for n, c in pools.items():
        md.append(f"| {n:,} | {c['compare'] / 1000:g} s | {c['original'] / 1000:g} s | {c['3200'] / 1000:g} s | "
                  f"{c['1600'] / 1000:g} s |")
    _save("memory", data, "\n".join(md) + "\n")
    return data


# ------------------------------------------------------------------------------------------------ 22B.4 limiter
RAW_LEVELS = {"quiet": -68.0, "normal": -58.0, "loud": -48.0, "shout": -42.0}
RAW_DC = 2750                 # boards/dm32/radio_dm32.c: "the standing offset (about 2750)"
ITEMS = {"male": dict(f0=115, seed=31), "female": dict(f0=210, female=True, seed=32)}


def raw_mic(clean: np.ndarray, level_db: float, seed: int = 1) -> np.ndarray:
    """A synthetic DM-32UV-like raw mic: speech at an active level, the standing DC offset and a -84 dBFS floor."""
    g = 10 ** (level_db / 20) / max(1e-12, _active_rms(clean))
    rng = np.random.default_rng(seed)
    x = clean * g * 32768 + RAW_DC + rng.standard_normal(clean.size) * (10 ** (-84 / 20) * 32768)
    return np.clip(np.round(x), -32768, 32767).astype(np.int16)


def _active_rms(x):
    fr = x[: x.size // 160 * 160].reshape(-1, 160)
    e = np.sqrt(np.mean(fr ** 2, axis=1))
    act = e[e > np.median(e)]
    return float(np.sqrt(np.mean(act ** 2))) if act.size else 0.0


def _codec_metrics(clean, pcm, mode, backend, extra_delay=0):
    x = pcm.astype(np.float64) / 32768
    run = codecs.run_codec(x, mode, backend, delay_override=codecs.nominal_delay(backend, mode) + extra_delay)
    raw = run.raw_decoded
    y = run.decoded
    ref = clean[: y.size]
    return {"stoi": metrics._r(metrics.stoi(ref, y[: ref.size], FS), 4),
            "out_peak_dbfs": round(metrics.db(np.max(np.abs(raw)) / 32768) if raw.size else -240, 2),
            "out_clip_pct": round(100 * float(np.mean(np.abs(raw.astype(np.int32)) >= 32767)), 4),
            "out_rms_dbfs": round(metrics.db(np.sqrt(np.mean((raw.astype(float) / 32768) ** 2))), 2)}


def _chain_time(chain, raw, q8, reps=1):
    t = time.perf_counter()
    for _ in range(reps):
        rfdsp.apply_chain(chain, raw, q8)
    return (time.perf_counter() - t) / reps / (raw.size / FS) * 1e3    # ms per audio second (Python)


def _c_chain_ns_per_sample(raw, q8):
    """HOST-x86 time of RadioFoundry's own C chain (librfdsp_ref), when a RadioFoundry tree was given to the build."""
    import ctypes
    p = codecs.native_library_path()
    lib = p.parent / "librfdsp_ref.so" if p else None
    if not lib or not lib.exists():
        return None
    L = ctypes.CDLL(str(lib))
    L.rr_m17_tx_chain.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint16,
                                  ctypes.c_int]
    out = np.zeros_like(raw)
    n = raw.size // 160 * 160
    best = 1e9
    for _ in range(20):
        t = time.perf_counter_ns()
        L.rr_m17_tx_chain(raw.ctypes.data, out.ctypes.data, n, 160, q8, 1)
        best = min(best, (time.perf_counter_ns() - t) / n)
    return round(best, 2)


def limiter(quick: bool = False):
    backends = [b for b in ("radio-fx", "reference") if codecs.available_backends()[b]["available"]]
    steps = {"step5_default": 5, "step10_max": 10, "step0_min": 0}
    rows = []
    t0 = time.time()
    items = dict(list(ITEMS.items())[:1]) if quick else ITEMS
    for iname, kw in items.items():
        clean = corpus.synth_speech(5, level_db=-20, **kw)
        for lname, lvl in RAW_LEVELS.items():
            raw = raw_mic(clean, lvl)
            for sname, step in steps.items():
                q8 = rfdsp.m17_gain_q8(step)
                for ch in rfdsp.CHAINS:
                    if step == 0 and ch.id not in ("existing", "none"):
                        continue
                    pcm, info = rfdsp.apply_chain(ch.id, raw, q8)
                    a = np.abs(pcm.astype(np.int32))
                    row = {"item": iname, "raw_level": lname, "raw_level_dbfs": lvl, "step": sname,
                           "gain_db": round(rfdsp.q8_db(q8), 2), "chain": ch.id,
                           "in_peak_dbfs": round(metrics.db(a.max() / 32768), 2),
                           "in_rms_dbfs": round(metrics.db(np.sqrt(np.mean((pcm.astype(float) / 32768) ** 2))), 2),
                           "in_clip_pct": round(100 * float(np.mean(a >= 32767)), 4),
                           "in_dc": round(float(np.mean(pcm)), 1),
                           "limiter_low_gain_db": info.get("low_gain_db"),
                           "latency_ms": ch.latency_samples / 8}
                    for b in backends:
                        for m in (3200, 1600):
                            row[f"{b}_{m}"] = _codec_metrics(clean[: pcm.size], pcm, m, b, ch.latency_samples)
                    rows.append(row)
    # silence: the raw mic with no speech (DC offset + -84 dBFS floor), at the default and the top step
    sil = []
    zero = np.zeros(4 * FS)
    for sname in ("step5_default", "step10_max"):
        q8 = rfdsp.m17_gain_q8(steps[sname])
        raw = raw_mic(zero + 1e-9, -200)                 # level irrelevant: only the DC and the floor remain
        for ch in rfdsp.CHAINS:
            pcm, _ = rfdsp.apply_chain(ch.id, raw, q8)
            r = {"step": sname, "chain": ch.id,
                 "in_rms_dbfs": round(metrics.db(np.sqrt(np.mean(((pcm.astype(float) - 0) / 32768) ** 2))), 2),
                 "in_dc": round(float(np.mean(pcm)), 1)}
            for b in backends:
                for m in (3200, 1600):
                    rr = codecs.run_codec(pcm.astype(float) / 32768, m, b, align=False).raw_decoded.astype(float)
                    r[f"{b}_{m}_out_rms_dbfs"] = round(metrics.db(np.sqrt(np.mean((rr / 32768) ** 2))), 2)
                    r[f"{b}_{m}_out_peak_dbfs"] = round(metrics.db(np.max(np.abs(rr)) / 32768), 2)
            sil.append(r)
    # cost
    clean = corpus.synth_speech(5, level_db=-20, **ITEMS["male"])
    raw = raw_mic(clean, RAW_LEVELS["loud"])
    q8 = rfdsp.m17_gain_q8(5)
    cost = {c.id: {"python_ms_per_audio_s": round(_chain_time(c.id, raw, q8), 2), "ops_per_sample_est": c.ops_per_sample,
                   "state_bytes_est": c.state_bytes, "latency_ms": c.latency_samples / 8} for c in rfdsp.CHAINS}
    cost["existing"]["c_host_ns_per_sample"] = _c_chain_ns_per_sample(raw, q8)
    data = {"env": _env(), "raw_levels_dbfs": RAW_LEVELS, "raw_dc": RAW_DC,
            "gain_note": "gain = DM-32UV mic_pcm_db 24 + step offset + M17 codec gain 9 (RadioFoundry 56417e3e)",
            "chains": [c.__dict__ for c in rfdsp.CHAINS], "rows": rows, "silence": sil, "cost": cost,
            "seconds": round(time.time() - t0, 1)}
    data["summary"] = _limiter_summary(rows, backends)
    _save("limiter", data, _limiter_md(data, backends))
    return data


def _limiter_summary(rows, backends):
    out = {}
    for ch in rfdsp.CHAIN_IDS:
        rs = [r for r in rows if r["chain"] == ch and r["step"] != "step0_min"]
        if not rs:
            continue
        d = {"n": len(rs)}
        for b in backends:
            for m in (3200, 1600):
                k = f"{b}_{m}"
                st = [r[k]["stoi"] for r in rs if r[k]["stoi"] is not None]
                d[f"{k}_stoi_mean"] = round(float(np.mean(st)), 4)
                d[f"{k}_stoi_min"] = round(float(np.min(st)), 4)
                d[f"{k}_out_clip_pct_max"] = max(r[k]["out_clip_pct"] for r in rs)
                d[f"{k}_runs_with_out_clip"] = sum(1 for r in rs if r[k]["out_clip_pct"] > 0)
        d["in_clip_pct_max"] = max(r["in_clip_pct"] for r in rs)
        d["in_peak_dbfs_max"] = max(r["in_peak_dbfs"] for r in rs)
        q = [r for r in rs if r["raw_level"] == "quiet"]
        if q and backends:
            d["quiet_stoi_mean_fx3200"] = round(float(np.mean([r[f"{backends[0]}_3200"]["stoi"] for r in q])), 4)
        out[ch] = d
    return out


def _limiter_md(d, backends):
    s = d["summary"]
    b0 = backends[0] if backends else "reference"
    L = ["# Phase 22B.4 limiter comparison (HOST, SYNTHETIC raw mic; gain steps 5 and 10)\n",
         f"Backends: {', '.join(backends)}. Raw mic: speech at {d['raw_levels_dbfs']} dBFS active RMS + DC {d['raw_dc']} "
         "+ -84 dBFS floor. STOI against the clean synthetic speech.\n",
         f"| chain | STOI {b0} 3200 mean / min | STOI {b0} 1600 mean / min | runs with decoder-output clipping "
         f"({b0} 3200 / 1600) | max output clip % | max codec-input clip % | quiet STOI |",
         "|---|---|---|---|---|---|---|"]
    for ch, v in s.items():
        L.append(f"| {ch} | {v.get(f'{b0}_3200_stoi_mean')} / {v.get(f'{b0}_3200_stoi_min')} | "
                 f"{v.get(f'{b0}_1600_stoi_mean')} / {v.get(f'{b0}_1600_stoi_min')} | "
                 f"{v.get(f'{b0}_3200_runs_with_out_clip')} / {v.get(f'{b0}_1600_runs_with_out_clip')} of {v['n']} | "
                 f"{max(v.get(f'{b0}_3200_out_clip_pct_max', 0), v.get(f'{b0}_1600_out_clip_pct_max', 0))} | "
                 f"{v['in_clip_pct_max']} | {v.get('quiet_stoi_mean_fx3200')} |")
    L += ["", "## Cost", "", "| chain | latency ms | Python ms / audio s | est. ops / sample | est. state B |",
          "|---|---|---|---|---|"]
    for k, v in d["cost"].items():
        L.append(f"| {k} | {v['latency_ms']} | {v['python_ms_per_audio_s']} | {v['ops_per_sample_est']} | "
                 f"{v['state_bytes_est']} |")
    if d["cost"]["existing"].get("c_host_ns_per_sample"):
        L.append(f"\nRadioFoundry's own C chain on this host: {d['cost']['existing']['c_host_ns_per_sample']} ns per "
                 "sample (HOST-x86).")
    L += ["", "## Silence (DC offset + floor only)", "", "| step | chain | codec input RMS | input DC | "
          + " | ".join(f"{b} {m} out RMS" for b in backends for m in (3200, 1600)) + " |",
          "|---|---|---|---|" + "---|" * (2 * len(backends))]
    for r in d["silence"]:
        L.append(f"| {r['step']} | {r['chain']} | {r['in_rms_dbfs']} | {r['in_dc']} | " +
                 " | ".join(str(r[f'{b}_{m}_out_rms_dbfs']) for b in backends for m in (3200, 1600)) + " |")
    return "\n".join(L) + "\n"


# ------------------------------------------------------------------------------------------------ 22B.5 1600
def codec1600():
    have_fx = codecs.available_backends()["radio-fx"]["available"]
    bks = [b for b in ("radio-fx", "reference", "ref-pinned") if codecs.available_backends()[b]["available"]]
    out: dict = {"env": _env()}
    # 1. silence hiss over time, per backend and mode
    hiss = {}
    for b in bks:
        for m in (1600, 3200):
            for name, x in (("digital_silence", np.zeros(10 * FS)),
                            ("floor_-70dBFS", 10 ** (-70 / 20) * corpus.pink_noise(10 * FS, np.random.default_rng(3)))):
                y = codecs.run_codec(x, m, b, align=False).raw_decoded.astype(float) / 32768
                seg = [round(metrics.db(np.sqrt(np.mean(y[i:i + FS] ** 2))), 1) for i in range(0, 10 * FS, FS)]
                spec = np.abs(np.fft.rfft(y[FS:] * np.hanning(y.size - FS))) ** 2
                f = np.fft.rfftfreq(y.size - FS, 1 / FS)
                cen = float(np.sum(f * spec) / (np.sum(spec) + 1e-30))
                hiss[f"{b}_{m}_{name}"] = {"rms_dbfs_per_second": seg, "peak_dbfs": round(metrics.db(np.max(np.abs(y))), 1),
                                           "centroid_hz": round(cen, 0)}
    out["silence_hiss"] = hiss
    # 2. saturation threshold: a speech item scaled to peaks from -12 to 0 dBFS
    clean = corpus.synth_speech(5, level_db=-20, seed=41)
    clean = clean / np.max(np.abs(clean))
    sat = []
    for pk in range(-12, 1):
        x = clean * 10 ** (pk / 20) * (32767 / 32768)
        r = {"input_peak_dbfs": pk}
        for b in bks:
            for m in (3200, 1600):
                y = codecs.run_codec(x, m, b, align=False).raw_decoded.astype(np.int32)
                r[f"{b}_{m}_out_peak_dbfs"] = round(metrics.db(np.max(np.abs(y)) / 32768), 2)
                r[f"{b}_{m}_full_scale_samples"] = int(np.sum(np.abs(y) >= 32767))
        sat.append(r)
    out["saturation"] = sat
    # 3. repeatability: fresh encoders/decoders on the same input
    rep = {}
    x = corpus.generate("demo_male")
    for b in bks:
        for m in (1600, 3200):
            r1 = codecs.run_codec(x, m, b, align=False)
            r2 = codecs.run_codec(x, m, b, align=False)
            rep[f"{b}_{m}"] = {"bits_identical": r1.bits == r2.bits,
                               "pcm_identical": bool(np.array_equal(r1.raw_decoded, r2.raw_decoded)),
                               "pcm_max_diff": int(np.max(np.abs(r1.raw_decoded.astype(int) - r2.raw_decoded.astype(int))))}
    out["repeatability"] = rep
    # 4. fx vs reference: same bits? decoded agreement?
    if have_fx:
        cmp = {}
        for m in (1600, 3200):
            items = ["demo_male", "female", "fast", "low_volume", "high_volume", "office_10db"]
            same, total, snrs = 0, 0, []
            for it in items:
                x = corpus.generate(it)
                rf = codecs.run_codec(x, m, "radio-fx", align=False)
                rr = codecs.run_codec(x, m, "ref-pinned" if "ref-pinned" in bks else "reference", align=False)
                # the fx encoder delays by one frame: compare fx frame i+1 with reference frame i
                fb = [rf.bits[i:i + 8] for i in range(0, len(rf.bits), 8)][1:]
                rb = [rr.bits[i:i + 8] for i in range(0, len(rr.bits), 8)]
                k = min(len(fb), len(rb))
                same += sum(1 for i in range(k) if fb[i] == rb[i])
                total += k
            cmp[str(m)] = {"frames": total, "identical_frames": same,
                           "identical_pct": round(100 * same / max(total, 1), 2)}
        out["fx_vs_reference_bits"] = cmp
    # 5. decoder start-up: the first 100 ms after init on speech
    if have_fx:
        x = corpus.generate("demo_male")
        st = {}
        for b in bks:
            for m in (1600, 3200):
                y = codecs.run_codec(x, m, b, align=False).raw_decoded.astype(float) / 32768
                st[f"{b}_{m}"] = [round(metrics.db(np.sqrt(np.mean(y[i:i + 160] ** 2))), 1) for i in range(0, 1600, 160)]
        out["startup_rms_dbfs_per_20ms"] = st
    # 6. partial frames: lengths around a frame boundary
    part = []
    for n in (319, 320, 321, 479, 481, 8000 + 7):
        x = 0.2 * np.sin(2 * np.pi * 300 * np.arange(n) / FS)
        r = codecs.run_codec(x, 1600, bks[0])
        part.append({"samples": n, "frames": r.frames, "pad": r.pad_samples, "out_len": int(r.decoded.size),
                     "aligned_len_equals_input": int(r.decoded.size) == n})
    out["partial_frames"] = part
    out["partial_frames_note"] = ("The lab pads the last frame with zeros. The radio has no partial frames: the audio "
                                  "task always delivers 160-sample blocks and 1600 runs in 2 halves. The diagnostic "
                                  "candidate drops an odd final 20 ms block so its take is whole 40 ms frames.")
    # 7. golden vectors still pass
    from audiolab import golden
    g = None
    try:
        g = golden.check_golden()
    except Exception as e:  # noqa: BLE001
        g = {"error": str(e)}
    out["golden"] = g
    _save("codec1600", out, _codec1600_md(out, bks))
    return out


def _codec1600_md(d, bks):
    L = ["# Phase 22B.5 Codec 2 1600 investigation (HOST; SYNTHETIC inputs)\n", "## Silence hiss (RMS dBFS, seconds 2-10 mean)\n",
         "| backend / mode / input | mean RMS s2-10 | peak | centroid Hz |", "|---|---|---|---|"]
    for k, v in d["silence_hiss"].items():
        s = v["rms_dbfs_per_second"][1:]
        fin = [x for x in s if x > -200]
        L.append(f"| {k} | {round(float(np.mean(fin)), 1) if fin else '-inf'} | {v['peak_dbfs']} | {v['centroid_hz']} |")
    L += ["", "## Saturation (decoder output vs input peak)", "",
          "| input peak dBFS | " + " | ".join(f"{b} {m} out peak / FS samples" for b in bks for m in (3200, 1600)) + " |",
          "|---|" + "---|" * (2 * len(bks))]
    for r in d["saturation"]:
        L.append(f"| {r['input_peak_dbfs']} | " + " | ".join(
            f"{r[f'{b}_{m}_out_peak_dbfs']} / {r[f'{b}_{m}_full_scale_samples']}" for b in bks for m in (3200, 1600)) + " |")
    L += ["", "## Repeatability (fresh codec, same input)", "", "| backend mode | bits identical | PCM identical | max PCM diff |",
          "|---|---|---|---|"]
    for k, v in d["repeatability"].items():
        L.append(f"| {k} | {v['bits_identical']} | {v['pcm_identical']} | {v['pcm_max_diff']} |")
    if "fx_vs_reference_bits" in d:
        L += ["", "## Fixed-point encoder vs reference encoder (frames, fx shifted by its one-frame delay)", ""]
        for m, v in d["fx_vs_reference_bits"].items():
            L.append(f"- {m}: {v['identical_frames']} of {v['frames']} frames identical ({v['identical_pct']} %)")
    return "\n".join(L) + "\n"


# ------------------------------------------------------------------------------------------------ examples
def examples(dest: Path | None = None):
    """Genuine processed audio for the gallery: the synthetic raw mic through the radio's chain and a candidate, both
    codecs, from the native diagnostic engine when built (radio fixed point), else the Python model."""
    dest = dest or ROOT / "docs" / "development" / "ui-previews" / "phase22b" / "audio"
    dest.mkdir(parents=True, exist_ok=True)
    eng_name = "native" if adiag.native_path() else "python"
    manifest = []
    clean = corpus.synth_speech(4, level_db=-20, **ITEMS["male"])
    for lname in ("normal", "shout"):
        raw = raw_mic(clean, RAW_LEVELS[lname])
        q8 = rfdsp.m17_gain_q8(5)
        for chain in ("existing", "existing_soft"):
            pcm, _ = rfdsp.apply_chain(chain, raw, q8)
            t = adiag.run_take(adiag.make_engine(eng_name), raw[: pcm.size], pcm, pool_len=adiag.pool_for_ms(5000),
                               kind="compare")
            for what, y in t.outputs.items():
                name = f"{lname}_{chain}_{what}.wav"
                write_wav(dest / name, y.astype(float) / 32768, FS)
                a = np.abs(y.astype(np.int32))
                manifest.append({"file": name, "raw_level": lname, "chain": chain, "playback": what,
                                 "engine": t.engine, "peak_dbfs": round(metrics.db(a.max() / 32768), 2),
                                 "full_scale_samples": int(np.sum(a >= 32767)),
                                 "rms_dbfs": round(metrics.db(np.sqrt(np.mean((y.astype(float) / 32768) ** 2))), 2),
                                 "warnings": t.final.warnings})
    (dest / "manifest.json").write_text(json.dumps({"label": "HOST / SYNTHETIC speech; codec output is genuine "
                                                    f"({'radio fixed-point c2fx/c2x1600' if eng_name == 'native' else 'reference libcodec2'})",
                                                    "files": manifest}, indent=1) + "\n")
    print(f"wrote {len(manifest)} WAVs to {dest}")
    return manifest


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "all"
    if what in ("memory", "all"):
        memory()
    if what in ("codec1600", "all"):
        codec1600()
    if what in ("limiter", "all"):
        limiter(quick="--quick" in sys.argv)
    if what in ("examples", "all"):
        examples()
