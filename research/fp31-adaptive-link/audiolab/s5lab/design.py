# SPDX-License-Identifier: MIT
"""The formal word test on paper: conditions, a balanced assignment without repeated words, workload and power. numpy only.
usage: python -m s5lab.design    the tables of docs/HEBREW_WORD_TEST_V2.md (about two minutes)"""
from __future__ import annotations

import dataclasses

import numpy as np

CODECS = ("imbe_4400", "codec2_3200", "mbe_2400", "codec2_1600")


@dataclasses.dataclass(frozen=True)
class Design:
    name: str
    conditions: tuple                           # (codec or "original", "none" | "isolated" | "burst", rate)
    lists: int = 20
    words: int = 30                             # per list
    per: int = 2                                # lists per condition and listener

    def check(self):
        """Feasible: a listener's lists fit in the corpus, so that no word comes twice."""
        need, have = len(self.conditions) * self.per * self.words, self.lists * self.words
        return need <= have, need, have

    def slot(self, listener, lst):
        """Which condition this listener hears list `lst` in, or None. Cyclic: over `period` listeners every list meets every condition equally."""
        s = (lst + listener) % self.lists
        n = len(self.conditions)
        return self.conditions[s % n] if s < n * self.per else None

    @property
    def period(self):
        n = len(self.conditions)
        return n if n * self.per == self.lists else self.lists


CORE = Design("core", (("original", "none", 0.), *((c, k, r) for c in CODECS for k, r in (("none", 0.), ("isolated", .10))), ("mbe_2400", "isolated", .20)))
BURST = Design("losses", (*((c, k, r) for c in ("imbe_4400", "mbe_2400") for k, r in (("isolated", .05), ("isolated", .20), ("burst", .10), ("burst", .20))), ("imbe_4400", "none", 0.), ("mbe_2400", "none", 0.)))
# what the first protocol asked for: 4 codecs in 7 loss conditions, and the uncoded original
FIRST = Design("as first written", (("original", "none", 0.), *((c, k, r) for c in CODECS for k, r in (("none", 0.), *((k, r) for k in ("isolated", "burst") for r in (.05, .10, .20))))))
DESIGNS = {d.name: d for d in (CORE, BURST)}


def workload(d, listeners, item_s=9.5, effort_s=2.5, effort_share=1 / 3, block_min=10, pause_min=3):
    ok, need, have = d.check()
    m = need * (item_s + effort_s * effort_share) / 60
    return {"feasible": ok, "words_per_listener": need, "corpus": have, "minutes_listening": round(m), "minutes_with_breaks": round(m + pause_min * (np.ceil(m / block_min) - 1) + 10),
            "answers_per_condition": listeners * d.per * d.words, "answers": listeners * need}


def simulate(d, listeners, p, r, sd_listener=.5, sd_word=1.0, sd_lc=.25, sd_lw=.4):
    """One experiment: logistic, with a random listener, word, listener x condition, and list x condition (a speaker suits a codec).
    p: true mean score per condition for a typical listener and word. -> (listeners, words, conditions) arrays of answers."""
    L, W, C = listeners, d.lists * d.words, len(d.conditions)
    # logit so that the *average* over words and listeners is p
    z = r.normal(size=4000) * np.hypot(sd_listener, sd_word)
    grid = np.linspace(-6, 6, 601)
    mean = (1 / (1 + np.exp(-(grid[:, None] + z[None])))).mean(1)
    base = np.interp(p, mean, grid)
    li, wo, lc, sc = r.normal(size=L) * sd_listener, r.normal(size=W) * sd_word, r.normal(size=(L, C)) * sd_lc, r.normal(size=(d.lists, C)) * sd_lw
    lst = np.repeat(np.arange(d.lists), d.words)
    c = np.array([[d.conditions.index(d.slot(j, i)) if d.slot(j, i) else -1 for i in range(d.lists)] for j in range(L)])[:, lst]
    eta = base[np.maximum(c, 0)] + li[:, None] + wo[None] + np.take_along_axis(lc, np.maximum(c, 0), 1) + sc[lst[None].repeat(L, 0), np.maximum(c, 0)]
    y = (r.uniform(size=c.shape) < 1 / (1 + np.exp(-eta))).astype(float)
    return np.where(c < 0, np.nan, y), c


T975 = {9: 2.262, 19: 2.093, 29: 2.045, 39: 2.023, 59: 2.001}


def t975(df):
    k = [x for x in T975 if x <= df]
    return T975[max(k)] if k else 2.262 + (9 - df) * .25


def two_way(y, w, unit_l, unit_w):
    """Variance of sum(y w) where answers share a listener and share a list: by listener + by list - by both (Cameron, Gelbach, Miller 2011)."""
    e = np.where(w != 0, y * w, 0.)
    nl, nw = unit_l.max() + 1, unit_w.max() + 1
    cell = np.zeros((nl, nw))
    np.add.at(cell, (unit_l[:, None], unit_w[None]), e)
    v = [((cell.sum(1) ** 2).sum() * nl / (nl - 1)), ((cell.sum(0) ** 2).sum() * nw / (nw - 1)), (cell ** 2).sum()]
    return max(v[0] + v[1] - v[2], v[0], v[1] / 2), min(nl, nw) - 1


def interval(y, c, a, b, lists, how="difference"):
    """-> estimate, low, high (95 %) of score a - score b, or of a / b. y: listeners x words, nan where nothing was heard. lists: list of each word."""
    ma, mb = ((c == q) & ~np.isnan(y) for q in (a, b))
    z = np.nan_to_num(y)
    pa, pb = z[ma].mean(), z[mb].mean()
    if how == "ratio":
        w = ma / ma.sum() / max(pa, .02) - mb / mb.sum() / max(pb, .02)
    else:
        w = ma / ma.sum() - mb / mb.sum()
    res = np.where(ma, z - pa, np.where(mb, z - pb, 0.))
    v, df = two_way(res, w, np.arange(len(y)), np.unique(lists, return_inverse=True)[1])
    h = t975(df) * np.sqrt(v)
    if how == "ratio":
        q = pa / max(pb, .02)
        return float(q), float(q * np.exp(-h)), float(q * np.exp(h))
    return float(pa - pb), float(pa - pb - h), float(pa - pb + h)


def power(d, listeners, a, b, pa, pb, how="difference", runs=400, seed=1, **sd):
    """Share of experiments whose 95 % interval excludes no difference, coverage of the true value, and the median half width."""
    r, hit, cover, half = np.random.default_rng(seed), 0, 0, []
    p = np.full(len(d.conditions), .6)
    p[a], p[b] = pa, pb
    true, null = (pa - pb, 0.) if how == "difference" else (pa / pb, 1.)
    lists = np.repeat(np.arange(d.lists), d.words)
    for _ in range(runs):
        y, c = simulate(d, listeners, p, r, **sd)
        e, lo, hi = interval(y, c, a, b, lists, how)
        hit += lo > null or hi < null
        cover += lo <= true <= hi
        half.append((hi - lo) / 2)
    return hit / runs, cover / runs, float(np.median(half))


def main():
    for d, n in ((FIRST, 12), (CORE, 20), (BURST, 20)):
        print(d.name, len(d.conditions), "conditions", workload(d, n))
    hd, lr = CORE.conditions.index(("imbe_4400", "none", 0.)), CORE.conditions.index(("mbe_2400", "none", 0.))
    print("\nlisteners  true HD  true LR  power  coverage  +-points")
    for n in (10, 20, 30, 40):
        for pa in (.75, .70, .65):
            print(n, .75, pa, *(round(x, 3) for x in power(CORE, n, lr, hd, pa, .75)), flush=True)
    print("\nratio LR/HD: listeners, true ratio -> half width of the interval, coverage")
    for n in (10, 20, 40):
        for q in (.6, .7, .8):
            _, cov, h = power(CORE, n, lr, hd, .75 * q, .75, "ratio")
            print(n, q, round(h, 3), round(cov, 3))


if __name__ == "__main__":
    main()
