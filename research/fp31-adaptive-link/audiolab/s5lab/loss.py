# SPDX-License-Identifier: MIT
"""Which 40 ms radio frames are lost. The same pattern is given to every codec."""
from __future__ import annotations

import numpy as np

BURST = 5                       # frames: 200 ms
KINDS = ("none", "isolated", "random", "burst")


def pattern(n, kind, rate, seed, burst=BURST):
    """isolated: exactly round(rate n) losses, no two adjacent. random: the same number anywhere. burst: runs of `burst` frames with a good frame
    or more between them, as many as come nearest to the rate (at least one)."""
    rng, out, k = np.random.default_rng(seed), np.zeros(n, bool), int(round(rate * n))
    if kind not in KINDS or not 0 <= rate <= .5 or not 1 <= burst <= 25:
        raise ValueError("loss pattern")
    if kind == "none" or not k:
        return out
    if kind == "random":
        out[rng.choice(n, k, replace=False)] = True
        return out
    size, runs = (1, k) if kind == "isolated" else (burst, max(1, int(round(k / burst))))
    runs = min(runs, (n + 1) // (size + 1))
    if not runs:
        return out
    free = n - runs * size - (runs - 1)                      # good frames left to spread over the gaps
    at = np.sort(rng.choice(free + runs, runs, replace=False)) - np.arange(runs)
    for i, a in enumerate(at):
        s = a + i * (size + 1)
        out[s:s + size] = True
    return out


def describe(p):
    p = np.asarray(p, bool)
    e = np.flatnonzero(np.diff(np.concatenate([[0], p.astype(int), [0]])))
    r = e[1::2] - e[::2]
    return {"frames": int(p.size), "lost": int(p.sum()), "lost_pct": round(100 * float(p.mean()), 1) if p.size else 0.0,
            "longest_ms": int(r.max()) * 40 if r.size else 0}
