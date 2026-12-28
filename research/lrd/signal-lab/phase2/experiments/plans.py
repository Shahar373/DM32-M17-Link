# SPDX-License-Identifier: MIT
"""Exchange plans for phase 2: any deadline, S1's modulations, thresholds from few well-placed levels. Uses phase 1's exchange() unchanged."""
import dataclasses

import numpy as np

from base import run
from lrd import exchange as E, fec, linear as N, modem as X, units as U

FEEDBACK = {15: (128, 192), 20: (96, 144), 30: (64, 96), 60: (40, 64)}             # front and answer, tones
FEEDBACK_POS = {15: (192, 256), 20: (128, 192), 30: (96, 128), 60: (96, 80)}


def lrdm(k, tone_ms, deadline, scale=1.):
    """One long burst that, with its answer, ends 0.1 s before the deadline. None when the message does not fit."""
    f, a = (FEEDBACK_POS if k == 96 else FEEDBACK)[tone_ms]
    f, a = max(24, int(f * scale) // 8 * 8), max(32, int(a * scale) // 8 * 8)
    old, E.DEADLINE_S = E.DEADLINE_S, deadline
    try:
        p = E._mf(f"LRD-M {tone_ms} ms, {deadline:g} s", k, 1, tone_ms, f, a, word=8)
    finally:
        E.DEADLINE_S = old
    if p.mode.nsym * 2 < 1.12 * k:
        return None
    return dataclasses.replace(p, formats=(p.mode,), bits8=True)


def lrdl(k, deadline):
    old, E.DEADLINE_S = E.DEADLINE_S, deadline
    try:
        p = E.linear_plan(k)
    finally:
        E.DEADLINE_S = old
    return dataclasses.replace(p, name=f"LRD-L, {deadline:g} s")


def s1(k, rate, tries, whole=False):
    """S1's 4-FSK, outer deviation 300 Hz. As S1 sketched it: 16 tones of sync, K = 7 code of rate 1/2, a short answer of about 1.3 s, repeats. whole: the same modulation with
    phase 2's long burst, code and answer, to compare the modulation alone."""
    reps = 4800 // rate
    ms = 1000 * reps / 4800
    if whole:
        f, a = int(64 * 30 / ms) // 8 * 8, int(96 * 30 / ms) // 8 * 8
        n = int((E.DEADLINE_S - .1 - E.DECODE_S - E.TURN_S - E.NOTICE_S) / (reps / 4800)) - a - f - 32
        m = X.Mode(f"{k}s1w{rate}", k, n // 2 * 2, reps=reps, dev=300., front=f, word=8)
        return E.Plan(f"S1 {rate}/s, S2's frame", m, 1, a, (m,), True)
    m = X.Mode(f"{k}s1{rate}", k, k, reps=reps, dev=300., front=16, tags=1, gens=fec.K7)
    p = E.Plan(f"S1 {rate}/s as sketched, {tries} tries", m, tries, int(1.3 * rate), (m,), True)
    return p


def job(a):
    p, w, seed = a
    return E.exchange(p, w, seed, "linear" if p.linear else "remod")


def sweep(points, n, first=300_000, chunk=2):
    """[(key, plan, world)] -> {key: list of results}; every key gets the same seeds, so plans are compared on the same luck."""
    out = {}
    jobs = [(p, w, [s, int(round(w.cn0 * 10))]) for s in range(first, first + n) for _, p, w in points]
    for i, r in enumerate(run(job, jobs, chunk)):
        out.setdefault(points[i % len(points)][0], []).append(r)
    return out


def curve(levels, share, n, target=.9):
    """Level where the share reaches target: a logistic curve by maximum likelihood, with a bootstrap range. nan when the levels do not bracket it."""
    from scipy.optimize import minimize
    x, k = np.asarray(levels, float), np.round(np.asarray(share) * n)
    if len(x) < 2 or k.max() < target * n or k.min() > target * n:
        return float("nan"), float("nan"), float("nan")

    def fit(k):
        def cost(v):
            z = np.clip((x - v[0]) * np.exp(v[1]), -40, 40)
            return float(np.sum(n * np.logaddexp(0, z) - k * z)) + .02 * (v[1] - 1) ** 2
        v = min((minimize(cost, (c, 1.), method="Nelder-Mead") for c in (x.mean(), x.min(), x.max())), key=lambda r: r.fun).x
        return v[0] + np.log(target / (1 - target)) / np.exp(v[1])
    r = np.random.default_rng(1)
    b = [fit(r.binomial(n, np.clip(k / n, .5 / n, 1 - .5 / n))) for _ in range(60)]
    return float(fit(k)), float(np.percentile(b, 5)), float(np.percentile(b, 95))


def bracket(specs, runner, n, off=(-1.6, -.8, 0., .8, 1.8), rounds=4, share=lambda v: v):
    """Levels until the 90 % point of every spec lies between two of them. specs: {key: first guess dB-Hz}. runner([(key, level)]) -> {(key, level): results of n runs}.
    share: results -> the share that counts. -> {key: {level: results}}"""
    have = {k: {} for k in specs}
    for i in range(rounds):
        todo = []
        for k, c in specs.items():
            h = have[k]
            if not h:
                todo += [(k, round(c + o, 1)) for o in off]
                continue
            s = {x: share(v) for x, v in h.items()}
            if min(s.values()) > .8:
                todo += [(k, round(min(h) - o, 1)) for o in (1., 2., 3.)]
            elif max(s.values()) < .93:
                todo += [(k, round(max(h) + o, 1)) for o in (1., 2., 4.)]
        if not todo:
            break
        for (k, x), v in runner(todo).items():
            have[k][x] = v
    return {k: dict(sorted(h.items())) for k, h in have.items()}
