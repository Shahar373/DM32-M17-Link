# SPDX-License-Identifier: MIT
"""Shared by the Phase 2 tests: signals as samples (SIMULATION). Nothing here reaches a radio."""
import functools

import numpy as np
from hdlab.wave import Wave, add_noise, modulate

HD = Wave("hd", 4800, 4, 2400, "rrc", .2, osr=10)
M17 = Wave("m17", 4800, 4, 2400, "rrc", .5, osr=10)


def air(parts, cn0=60, cfo=0., seed=1, gap=9600):
    """parts: (symbols, wave) or a number of samples of silence; at 48 kHz, with noise and an offset."""
    z = [np.zeros(gap)]
    for p in parts:
        z.append(np.zeros(p) if isinstance(p, int) else modulate(*p))
    z = np.concatenate([*z, np.zeros(gap)])
    return add_noise(z * np.exp(2j * np.pi * cfo * np.arange(z.size) / 48000), 48000, cn0, np.random.default_rng(seed))


@functools.cache
def speech(seconds=4.0, seed=0):
    """Synthetic, voiced and unvoiced stretches: no recording is used."""
    g = np.random.default_rng(seed)
    t = np.arange(int(8000 * seconds)) / 8000
    f0 = 120 + 40 * np.sin(2 * np.pi * .7 * t)
    ph = 2 * np.pi * np.cumsum(f0) / 8000
    v = sum(np.sin(k * ph) / k for k in range(1, 20)) * (.6 + .4 * np.sin(2 * np.pi * 3 * t))
    n = g.normal(0, 1, t.size) * .3
    return np.clip(4500 * np.where((t * 2).astype(int) % 4 == 3, n, v), -32000, 32000).astype(np.int16)
