#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Paired, per-clip differences against a baseline, with a bootstrap 95 % interval over clips (results/compare.md).
Reads results/metrics.json. Negative dCER = fewer character errors than the baseline."""
import json
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
PAIRS = [("current", ["float_encoder", "dm32_to_dm32", "pf_off", "pf_strong", "post_eq_warm", "post_eq_presence",
                      "post_agc", "post_denoise", "post_rnnoise", "pre_eq_presence", "pre_rnnoise", "pre_denoise",
                      "mbe_2400", "imbe_4400", "codec2_1600", "opus_6k", "opus_12k"]),
         ("noisy_current", ["noisy_float_encoder", "noisy_mbe_2400", "noisy_pre_denoise", "noisy_post_denoise",
                            "noisy_pre_rnnoise", "noisy_post_rnnoise"])]


def main() -> None:
    rows = json.loads((HERE / "results" / "metrics.json").read_text(encoding="utf-8"))["rows"]
    at = {(r["condition"], r["clip"]): r for r in rows}
    clips = sorted({r["clip"] for r in rows})
    rng = np.random.default_rng(21)
    out = ["# Paired differences per clip (95 % bootstrap interval over clips)", "",
           "An interval that contains 0 means this run cannot tell the two apart. CER in percentage points.", "",
           "| condition vs baseline | dSTOI (16) | dCER he (8) | dCER en (8) |", "|---|---:|---:|---:|"]
    for base, names in PAIRS:
        for n in names:
            cells = []
            for lang, key in ((None, "stoi"), ("he", "cer"), ("en", "cer")):
                ids = [c for c in clips if lang is None or c.startswith(lang)]
                if key == "stoi":
                    d = np.array([at[n, c]["stoi"] - at[base, c]["stoi"] for c in ids])
                    pick = rng.integers(0, d.size, (4000, d.size))
                    means = d[pick].mean(1)
                    cells.append(f"{d.mean():+.3f} [{np.percentile(means, 2.5):+.3f}, {np.percentile(means, 97.5):+.3f}]")
                else:
                    a = np.array([[at[n, c]["ce"], at[base, c]["ce"], at[base, c]["cn"]] for c in ids], float)
                    pick = rng.integers(0, len(ids), (4000, len(ids)))
                    s = a[pick]
                    means = 100 * (s[:, :, 0] - s[:, :, 1]).sum(1) / s[:, :, 2].sum(1)
                    mean = 100 * (a[:, 0] - a[:, 1]).sum() / a[:, 2].sum()
                    cells.append(f"{mean:+.1f} [{np.percentile(means, 2.5):+.1f}, {np.percentile(means, 97.5):+.1f}]")
            out.append(f"| {n} vs {base} | " + " | ".join(cells) + " |")
    (HERE / "results" / "compare.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    print("\n".join(out))


if __name__ == "__main__":
    main()
