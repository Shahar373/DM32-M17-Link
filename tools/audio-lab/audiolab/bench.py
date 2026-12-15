# SPDX-License-Identifier: MIT
"""Phase 22A.7 Python-level benchmark (HOST). Repeated encode/decode timing per frame for each backend and mode,
initialisation cost and peak traced Python memory. The native C benchmark (build/native/al_bench) measures the same
without Python overhead, plus heap and stack. Neither says anything about the radio's CPU."""
from __future__ import annotations

import time
import tracemalloc

import numpy as np

from . import corpus
from .codecs import FRAME_SAMPLES, CodecUnavailable, open_session, platform_summary
from .wavio import to_int16


def _stats(v: np.ndarray) -> dict:
    us = v / 1e3
    return {"n": int(us.size), "mean_us": round(float(us.mean()), 3), "median_us": round(float(np.median(us)), 3),
            "p95_us": round(float(np.percentile(us, 95)), 3), "p99_us": round(float(np.percentile(us, 99)), 3),
            "max_us": round(float(us.max()), 3), "min_us": round(float(us.min()), 3),
            "std_us": round(float(us.std()), 3)}


def run_bench(repeats: int = 30, seconds: float = 10.0, backends=("reference", "radio-fx", "ref-pinned")) -> dict:
    x = to_int16(corpus.synth_speech(seconds, seed=42))
    out = {"category": "HOST", "note": "Desktop figures; not the DM-32UV. Python call overhead included.",
           "environment": platform_summary(), "audio_seconds": seconds, "repeats": repeats, "results": []}
    for b in backends:
        for m in (3200, 1600):
            spf = FRAME_SAMPLES[m]
            frames = x.size // spf
            try:
                init = []
                for _ in range(50):
                    t0 = time.perf_counter_ns()
                    s = open_session(m, b)
                    init.append(time.perf_counter_ns() - t0)
                    s.close()
            except CodecUnavailable as e:
                out["results"].append({"backend": b, "mode": m, "available": False, "detail": str(e)})
                continue
            enc = np.zeros(frames * repeats, dtype=np.int64)
            dec = np.zeros(frames * repeats, dtype=np.int64)
            k = 0
            tracemalloc.start()
            for _ in range(repeats):
                s = open_session(m, b)
                for f in range(frames):
                    fr = x[f * spf:(f + 1) * spf]
                    t0 = time.perf_counter_ns()
                    bits = s.encode(fr)
                    t1 = time.perf_counter_ns()
                    s.decode(bits)
                    t2 = time.perf_counter_ns()
                    enc[k], dec[k] = t1 - t0, t2 - t1
                    k += 1
                s.close()
            _, peak = tracemalloc.get_traced_memory()
            tracemalloc.stop()
            rt = enc + dec
            out["results"].append({
                "backend": b, "mode": m, "available": True, "frame_ms": spf / 8, "frames_per_pass": frames,
                "init": _stats(np.array(init)), "encode": _stats(enc), "decode": _stats(dec), "round_trip": _stats(rt),
                "cpu_share_of_realtime_pct": round(100 * float(rt.mean()) / (spf / 8 * 1e6), 3),
                "python_traced_peak_bytes": int(peak),
                "input_buffer_bytes": spf * 2, "output_buffer_bytes": spf * 2, "bits_bytes": 8})
    return out
