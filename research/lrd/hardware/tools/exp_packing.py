#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Can lossless packing bring the raw samples under what 115200 baud carries? SYNTHETIC: the path model's noise, not a radio's.

    python3 tools/exp_packing.py        (5 s; writes results/packing.json)"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(HERE, "tools"), os.path.join(HERE, "lab-host")]
import lrdhost  # noqa: E402
import path_model as pm  # noqa: E402

N = 256


def rice_bits(res):
    """Bits a sample of the best Rice code for these whole numbers."""
    u = np.where(res >= 0, 2 * res, -2 * res - 1).astype(np.int64)
    return min(float(np.mean((u >> k) + 1 + k)) for k in range(20))


def packed(x, order):
    """Each block of 256 coded for itself (a lost block must not spoil the next): prediction from that block's own statistics,
    14 bits a coefficient, the first samples as they are, a stored block when nothing helps."""
    out = []
    for b in x[:len(x) // N * N].reshape(-1, N).astype(np.int64):
        best = 16.0
        if order:
            r = np.correlate(b, b, "full")[N - 1:N + order].astype(float)
            a = np.linalg.solve(r[np.abs(np.subtract.outer(range(order), range(order)))] + np.eye(order) * (r[0] * 1e-9 + 1), r[1:order + 1])
            a = np.round(a * 2**11) / 2**11
            pred = np.round(sum(a[i] * b[order - 1 - i:N - 1 - i] for i in range(order))).astype(np.int64)
            best = min(best, (rice_bits(b[order:] - pred) * (N - order) + 16 * order + 14 * order + 8) / N)
        else:
            best = min(best, rice_bits(b) + 8 / N)
        out.append(best)
    return float(np.mean(out)), float(np.percentile(out, 95))


def main():
    rng = np.random.default_rng(11)
    noise = lambda edge, cn0, s=16: pm.firmware_samples(pm.discriminator(pm.if_filter(pm.add_noise(  # noqa: E731
        np.ones(s * pm.FS) * (cn0 is not None), 30 if cn0 is None else cn0, rng), edge)))
    p = lrdhost.plan(115200)
    may = 16 * p["blocks_per_s"] / p["needed_per_s"]
    out = {"class": "SYNTHETIC", "bits_a_sample_115200_carries": round(may, 1), "cases": {}}
    for name, edge, cn0 in (("no signal, 3.75 kHz filter", 3750, None), ("no signal, 3.0 kHz filter", 3000, None), ("no signal, 1.7 kHz filter", 1700, None),
                            ("carrier at 25 dB-Hz, 3.75 kHz", 3750, 25), ("carrier at 45 dB-Hz, 3.75 kHz", 3750, 45), ("carrier at 60 dB-Hz, 3.75 kHz", 3750, 60)):
        x = noise(edge, cn0)[800:]
        best = min((packed(x, o) + (o,) for o in (0, 2, 4, 8)), key=lambda t: t[0])
        out["cases"][name] = {"rms_counts": round(float(np.std(x))), "clipped_percent": round(100 * float(np.mean(np.abs(x) >= 32767)), 3),
                              "bits_a_sample": round(best[0], 1), "worst_5_percent_of_blocks": round(best[1], 1), "predictor_order": best[2], "fits_115200": best[1] < may}
        print(name, out["cases"][name])
    print("115200 carries", round(may, 1), "bits a sample")
    with open(os.path.join(HERE, "results", "packing.json"), "w") as f:
        json.dump(out, f, indent=1)
        f.write("\n")


if __name__ == "__main__":
    main()
