# SPDX-License-Identifier: MIT
"""HOST (arithmetic only). How far the experimental sync words are from standard M17's, and from each other, in the terms an M17 receiver uses."""
import re

import pytest

M17 = {"preamble": 0x7777, "lsf": 0x55F7, "stream": 0xFF5D, "packet": 0x75FF, "bert": 0xDF55, "eot": 0x555D}
LEVEL = (1, 3, -1, -3)


def sym(w):
    return [LEVEL[w >> (14 - 2 * i) & 3] for i in range(8)]


def corr(a, b):
    x, y = sym(a), sym(b)
    return sum(p * q for p, q in zip(x, y)) / (sum(p * p for p in x) * sum(q * q for q in y)) ** .5


def words(tree):
    src = (tree("hdlab") / "firmware/rf_tree/core/m17hd/m17hd.h").read_text()
    return {k.lower(): int(v, 16) for k, v in re.findall(r"#define M17HD_SYNC_(HEADER|VOICE|DATA|EOT)\s+0x(\w+)u", src)}


def test_no_experimental_word_can_pass_for_a_standard_one(tree):
    hd = words(tree)
    assert len(hd) == 4
    print()
    for n, w in hd.items():
        for m, v in M17.items():
            c = corr(w, v)
            bits = bin(w ^ v).count("1")
            print(f"HD {n:6} {w:04X}  M17 {m:8} {v:04X}  correlation {c:+.2f}  {bits} bits")
            # a correlating receiver accepts near 1; +-0.75 leaves a margin in both polarities
            assert abs(c) <= 0.75, (n, m, c, bits)


def test_the_experimental_words_differ_from_each_other(tree):
    w = list(words(tree).values())
    assert all(abs(corr(a, b)) <= .75 for i, a in enumerate(w) for b in w[i + 1:])


def test_both_hd_branches_and_the_integration_agree_on_the_words(tree):
    hd = words(tree)
    py = {k: int(v, 16) for k, v in re.findall(r'"(\w+)": (0x\w+)', re.search(r"^SYNC = .*$", (tree("data") / "hddata/m17link_hd/wire.py").read_text(), re.M)[0])}
    assert py == hd


def test_two_words_cannot_both_match_one_sign_pattern(tree):
    """The radio's framer compares only the eight signs and allows one wrong (m17hd_air.c, MASK7). Two words of one receiver therefore need
    a sign distance of three, or a single pattern would start two kinds of frame."""
    words_ = {**{f"HD {k}": v for k, v in words(tree).items()}, **{k: M17[k] for k in ("lsf", "stream", "packet", "eot")}}
    signs = {k: sum((s < 0) << i for i, s in enumerate(sym(w))) for k, w in words_.items()}
    near = {(a, b): bin(signs[a] ^ signs[b]).count("1") for a in signs for b in signs if a < b and "HD" in a + b}
    assert min(near.values()) >= 3, {k: v for k, v in near.items() if v < 3}
