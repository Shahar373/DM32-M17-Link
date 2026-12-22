#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Exhaustive search for the HD sync words (HOST). A word must differ from every M17 sync word not only when aligned but also when the
M17 receiver looks one or two symbols early or late (the first choice, 0xDD7F, was M17's packet sync shifted by one symbol)."""
import itertools
import numpy as np
M17 = {"LSF": 0x55F7, "stream": 0xFF5D, "packet": 0x75FF, "BERT": 0xDF55, "EOT": 0x555D}
PREAMBLE = (0x7777, 0xDDDD)


def signs(w):
    return np.array([{1: 1, 3: -1}[w >> (14 - 2 * i) & 3] for i in range(8)])


def dist(a, b, k):
    """Known symbols that differ when b is looked for k symbols after a."""
    s = np.zeros(24, int)
    s[8:16] = a
    s = s[8 + k:16 + k]
    return int(((s != 0) & (s != b)).sum())


def word(a):
    return int("".join("01" if y > 0 else "11" for y in a), 2)


def side(a):
    return max(abs(int((a[:-k] * a[k:]).sum())) for k in range(1, 8))


def search():
    refs = [signs(w) for w in M17.values()]
    cands = [np.array(v) for v in itertools.product((1, -1), repeat=8) if abs(sum(v)) <= 4]
    for need in ({0: 3, 1: 3, -1: 3, 2: 2, -2: 2}, {0: 3, 1: 2, -1: 2, 2: 2, -2: 2}, {0: 3, 1: 2, -1: 2, 2: 1, -2: 1}, {0: 2, 1: 2, -1: 2, 2: 1, -2: 1}):
        good = [a for a in cands if all(dist(a, b, k) >= n for b in refs for k, n in need.items()) and all((a != signs(p)).sum() >= 3 for p in PREAMBLE)]
        best = None
        for q in itertools.combinations(good, 4):
            pairs = list(itertools.combinations(q, 2))
            d0 = min(int((a != b).sum()) for a, b in pairs)
            d1 = min(dist(a, b, k) for a, b in itertools.permutations(q, 2) for k in (1, -1))
            s = (min(d0, 4), min(d1, 2), -sum(side(a) for a in q))
            if best is None or s > best[0]:
                best = (s, [hex(word(a)) for a in q])
        print(need, len(good), [hex(word(a)) for a in good], best)
        if best:
            return best


if __name__ == "__main__":
    search()
    from pathlib import Path
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from hdlab.hdproto import SYNC
    for n, w in SYNC.items():
        print(n, hex(w), "distance to M17 by shift:", {k: min(dist(signs(w), signs(m), k) for m in M17.values()) for k in range(-3, 4)}, "to the other HD words:",
              min(int((signs(w) != signs(o)).sum()) for o in SYNC.values() if o != w), "side lobe:", side(signs(w)))
