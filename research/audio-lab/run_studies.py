#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Phase 22A research runs (HOST, SYNTHETIC inputs unless stated). Writes results/*.json and results/*.md.

  python run_studies.py comparison   codec comparison over the corpus (reference float vs radio fixed-point)
  python run_studies.py processing   pre-processing candidates x corpus x codec
  python run_studies.py bench        Python-level and native benchmarks
  python run_studies.py storage      voice message storage table
  python run_studies.py all
Inputs are generated locally; Codec 2's own sample recordings are added when research/codec2/fetch.sh has fetched
them (LGPL test vectors: used locally, only numbers are committed).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "audio-lab"))
os.environ.setdefault("AUDIOLAB_NO_DEVICES", "1")

from audiolab import corpus, metrics  # noqa: E402
from audiolab import processing as P  # noqa: E402
from audiolab.codecs import available_backends, platform_summary, run_codec  # noqa: E402

OUT = Path(__file__).resolve().parent / "results"
AV = {k for k, v in available_backends().items() if v["available"]}
BACKENDS = [b for b in ("reference", "radio-fx") if b in AV]


def _save(name, obj, md):
    OUT.mkdir(exist_ok=True)
    (OUT / f"{name}.json").write_text(json.dumps(obj, indent=1, ensure_ascii=False), encoding="utf-8")
    (OUT / f"{name}.md").write_text(md, encoding="utf-8")
    print(f"wrote results/{name}.json, .md")


def clean_reference(item: str) -> np.ndarray | None:
    """The clean speech a degraded corpus item was made from (for STOI/LSD against clean)."""
    if item in ("office_10db", "outdoor_5db"):
        return corpus.synth_speech(6, seed=3)
    if item == "clipped":
        return corpus.synth_speech(5, seed=4, level_db=-6) * 4.0
    return None


def inputs():
    for k, it in corpus.ITEMS.items():
        yield k, it.category, corpus.generate(k), "SYNTHETIC"
    for s in corpus.corpus_sources():
        if s["kind"] == "raw_s16_8k":
            x = np.frombuffer(Path(s["path"]).read_bytes(), dtype="<i2").astype(np.float64) / 32768
            yield s["id"], "codec2-sample", x, "LOCAL-REFERENCE-SAMPLE"


# ------------------------------------------------------------------------------------------------ comparison
def comparison():
    rows = []
    for k, cat, x, label in inputs():
        ref = clean_reference(k)
        for b in BACKENDS:
            for m in (3200, 1600):
                r = run_codec(x, m, b)
                d = metrics.describe(r.decoded, 8000)
                c = metrics.compare(x, r.decoded, 8000)
                cc = metrics.compare(ref, r.decoded, 8000) if ref is not None else {}
                rows.append({"item": k, "category": cat, "input": label, "backend": b, "mode": m,
                             "frames": r.frames, "bytes": r.frames * 8, "stoi": c["stoi"], "lsd_db": c["lsd_db"],
                             "envelope_corr": c["envelope_corr"], "si_sdr_db": c["si_sdr_db"],
                             "level_change_db": c["level_change_db"], "stoi_vs_clean": cc.get("stoi"),
                             "out_peak_dbfs": d.get("peak_dbfs"), "out_clipping_pct": d.get("clipping_pct"),
                             "in_peak_dbfs": metrics.describe(x, 8000).get("peak_dbfs"),
                             "decode_failures": r.decode_failures, "silent_out": d.get("silent")})
        print(k, "done", flush=True)
    md = ["# Codec comparison (HOST; inputs SYNTHETIC unless marked LOCAL-REFERENCE-SAMPLE)", "",
          f"Environment: {platform_summary()}", "",
          "| item | input | backend | mode | STOI | LSD dB | env r | SI-SDR dB | level Δ dB | in peak | out peak | out clip % |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        md.append(f"| {r['item']} | {r['input']} | {r['backend']} | {r['mode']} | {r['stoi']} | {r['lsd_db']} | "
                  f"{r['envelope_corr']} | {r['si_sdr_db']} | {r['level_change_db']} | {r['in_peak_dbfs']} | "
                  f"{r['out_peak_dbfs']} | {r['out_clipping_pct']} |")
    # summary over speech-like synthetic items
    md += ["", "## Mean over speech items (demo_male, female, slow, fast, short, long, low/high volume)", "",
           "| backend | mode | mean STOI | mean LSD dB | mean env r |", "|---|---|---|---|---|"]
    sp = {"demo_male", "female", "slow", "fast", "short", "long", "low_volume", "high_volume"}
    summ = []
    for b in BACKENDS:
        for m in (3200, 1600):
            sel = [r for r in rows if r["item"] in sp and r["backend"] == b and r["mode"] == m]
            s = {k: round(float(np.mean([r[k] for r in sel if r[k] is not None])), 4)
                 for k in ("stoi", "lsd_db", "envelope_corr")}
            summ.append({"backend": b, "mode": m, **s})
            md.append(f"| {b} | {m} | {s['stoi']} | {s['lsd_db']} | {s['envelope_corr']} |")
    _save("codec_comparison", {"evidence": "HOST", "environment": platform_summary(), "rows": rows,
                               "summary_speech": summ}, "\n".join(md) + "\n")


# ------------------------------------------------------------------------------------------------ processing study
CONFIGS = [("none", [])] + [(s, [s]) for s in ("dc", "hpf", "lpf", "normalize", "agc", "nr", "gate", "softlimit",
                                                  "peaklimit")] + [(f"preset:{k}", v) for k, v in P.PRESETS.items()
                                                                   if v]
STUDY_ITEMS = ["demo_male", "female", "low_volume", "high_volume", "clipped", "office_10db", "outdoor_5db",
               "noise_floor"]


def processing():
    b = "reference" if "reference" in AV else BACKENDS[0]
    rows = []
    for k in STUDY_ITEMS:
        x = corpus.generate(k)
        clean = clean_reference(k)
        ref = clean if clean is not None else x
        for name, stages in CONFIGS:
            y, log = P.apply(x, stages)
            for m in (3200, 1600):
                r = run_codec(y, m, b)
                c = metrics.compare(ref, r.decoded, 8000)
                d = metrics.describe(r.decoded, 8000)
                rows.append({"item": k, "config": name, "mode": m, "stoi": c["stoi"], "lsd_db": c["lsd_db"],
                             "envelope_corr": c["envelope_corr"], "out_active_rms_dbfs": d.get("active_rms_dbfs"),
                             "out_peak_dbfs": d.get("peak_dbfs"), "out_snr_est_db": d.get("snr_estimate_db"),
                             "out_clipping_pct": d.get("clipping_pct"), "python_ms_per_audio_s":
                                 round(sum(e["python_ms_per_audio_s"] for e in log), 3),
                             "latency_ms": sum(e["latency_ms"] for e in log)})
        print(k, "done", flush=True)
    # deltas vs "none" per item/mode
    base = {(r["item"], r["mode"]): r for r in rows if r["config"] == "none"}
    for r in rows:
        b0 = base[(r["item"], r["mode"])]
        for key in ("stoi", "lsd_db"):
            r[f"d_{key}"] = None if r[key] is None or b0[key] is None else round(r[key] - b0[key], 4)
    md = [f"# Pre-processing study (HOST, SYNTHETIC inputs, backend {b})", "",
          "STOI/LSD are measured against the CLEAN speech for office/outdoor/clipped items and against the input "
          "otherwise. ΔSTOI > 0 is better, ΔLSD < 0 is better, relative to the unprocessed codec output.", "",
          "| item | config | mode | STOI | ΔSTOI | LSD | ΔLSD | out RMS dBFS | out peak | SNR est | py ms/s | latency ms |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        md.append(f"| {r['item']} | {r['config']} | {r['mode']} | {r['stoi']} | {r['d_stoi']} | {r['lsd_db']} | "
                  f"{r['d_lsd_db']} | {r['out_active_rms_dbfs']} | {r['out_peak_dbfs']} | {r['out_snr_est_db']} | "
                  f"{r['python_ms_per_audio_s']} | {r['latency_ms']} |")
    md += ["", "## Mean ΔSTOI / ΔLSD per config over all study items and both modes", "",
           "| config | mean ΔSTOI | worst ΔSTOI (item, mode) | mean ΔLSD |", "|---|---|---|---|"]
    summ = []
    for name, _ in CONFIGS:
        sel = [r for r in rows if r["config"] == name and r["d_stoi"] is not None]
        if not sel:
            continue
        worst = min(sel, key=lambda r: r["d_stoi"])
        s = {"config": name, "mean_d_stoi": round(float(np.mean([r["d_stoi"] for r in sel])), 4),
             "worst_d_stoi": worst["d_stoi"], "worst_at": f"{worst['item']} {worst['mode']}",
             "mean_d_lsd": round(float(np.mean([r["d_lsd_db"] for r in sel if r["d_lsd_db"] is not None])), 3)}
        summ.append(s)
        md.append(f"| {name} | {s['mean_d_stoi']} | {s['worst_d_stoi']} ({s['worst_at']}) | {s['mean_d_lsd']} |")
    stages = [{"id": s.id, "title": s.title, "causal": s.causal, "latency_ms": s.latency_samples / 8,
               "state_bytes": s.state_bytes, "ops_per_sample": s.ops_per_sample, "note": s.note}
              for s in P.STAGES.values()]
    _save("processing_study", {"evidence": "HOST/SYNTHETIC", "backend": b, "rows": rows, "summary": summ,
                               "stages": stages, "environment": platform_summary()}, "\n".join(md) + "\n")


# ------------------------------------------------------------------------------------------------ benchmarks
def bench():
    from audiolab.bench import run_bench
    py = run_bench(repeats=30, seconds=10.0, backends=[b for b in ("reference", "radio-fx", "ref-pinned") if b in AV])
    native = None
    nb = ROOT / "tools" / "audio-lab" / "build" / "native" / "al_bench"
    if nb.exists():
        x = (corpus.synth_speech(10.0, seed=42) * 32767).astype("<i2")
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "in.s16"
            p.write_bytes(x.tobytes())
            native = json.loads(subprocess.run([str(nb), str(p), "30"], capture_output=True, text=True,
                                               check=True).stdout)
    import platform
    cpu = "unknown"
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                cpu = line.split(":", 1)[1].strip()
                break
    except OSError:
        pass
    env = {**platform_summary(), "cpu": cpu, "cores": os.cpu_count(),
           "note": "shared cloud container; other load possible; HOST only"}
    md = ["# Benchmarks (HOST; not the DM-32UV)", "", f"Environment: {env}", "",
          "## Python level (lab call path, includes ctypes/Cython overhead), µs per frame", "",
          "| backend | mode | op | mean | median | p95 | p99 | max | n |", "|---|---|---|---|---|---|---|---|---|"]
    for r in py["results"]:
        if not r.get("available"):
            continue
        for op in ("init", "encode", "decode", "round_trip"):
            s = r[op]
            md.append(f"| {r['backend']} | {r['mode']} | {op} | {s['mean_us']} | {s['median_us']} | {s['p95_us']} | "
                      f"{s['p99_us']} | {s['max_us']} | {s['n']} |")
    if native:
        md += ["", "## Native C (al_bench, -O2, CLOCK_MONOTONIC), µs per frame", "",
               "| impl | mode | op | mean | median | p95 | p99 | max | n |", "|---|---|---|---|---|---|---|---|---|"]
        for r in native["results"]:
            for op in ("init", "encode", "decode", "round_trip"):
                s = r[op]
                md.append(f"| {r['impl']} | {r['mode']} | {op} | {s['mean_us']} | {s['median_us']} | {s['p95_us']} | "
                          f"{s['p99_us']} | {s['max_us']} | {s['n']} |")
        md += ["", "## Native memory (x86-64 host)", "",
               "| impl | mode | heap at init B | heap peak in run B | stack baseline B | stack enc B | stack enc+dec B | static state B |",
               "|---|---|---|---|---|---|---|---|"]
        for r in native["results"]:
            st = r.get("state_bytes")
            sts = f"enc {st['encoder']} / dec {st['decoder']} / scratch {st['scratch']}" if st else "heap (malloc)"
            md.append(f"| {r['impl']} | {r['mode']} | {r['heap_init_peak_bytes']} | {r['heap_run_peak_bytes']} | "
                      f"{r['stack_baseline_bytes']} | {r['stack_encode_bytes']} | {r['stack_encode_plus_decode_bytes']} | {sts} |")
    _save("benchmarks", {"evidence": "HOST", "environment": env, "python": py, "native": native}, "\n".join(md) + "\n")


# ------------------------------------------------------------------------------------------------ storage
def storage():
    durs = [5, 10, 15, 20, 30, 60]
    rows = []
    for d in durs:
        pcm8 = d * 8000 * 2
        c3200 = d * 3200 // 8
        c1600 = d * 1600 // 8
        m17_3200 = int(np.ceil(d / 0.04)) * 16   # M17 stream payload: 16 B per 40 ms
        rows.append({"seconds": d, "pcm_8k_16bit": pcm8, "pcm_48k_16bit": d * 48000 * 2, "codec2_3200": c3200,
                     "codec2_1600": c1600, "m17_3200_payload": m17_3200,
                     "frames_3200": d * 50, "frames_1600": d * 25})
    md = ["# Voice recording storage (exact arithmetic, bytes, payload only)", "",
          "| s | PCM 8 kHz 16-bit | PCM 48 kHz 16-bit | Codec 2 3200 | Codec 2 1600 | 3200 frames | 1600 frames |",
          "|---|---|---|---|---|---|---|"]
    for r in rows:
        md.append(f"| {r['seconds']} | {r['pcm_8k_16bit']:,} | {r['pcm_48k_16bit']:,} | {r['codec2_3200']:,} | "
                  f"{r['codec2_1600']:,} | {r['frames_3200']} | {r['frames_1600']} |")
    _save("storage", {"rows": rows}, "\n".join(md) + "\n")


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "all"
    t0 = time.time()
    for name, fn in (("comparison", comparison), ("processing", processing), ("bench", bench),
                     ("storage", storage)):
        if what in (name, "all"):
            fn()
    print(f"done in {time.time() - t0:.1f} s")
