#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Trains the static text models from Tatoeba sentences (CC BY 2.0 FR, https://tatoeba.org): build_textmodel.py heb.tsv.bz2 eng.tsv.bz2
Sentences whose number ends in 0 are held out for tests and never seen here; a sample goes to configs/text_heldout.json with their numbers."""
import bz2, collections, json, random, sys
from common import ROOT
from lrd import text as T


def read(p):
    for l in bz2.open(p, "rt", encoding="utf-8"):
        n, _, s = l.rstrip("\n").split("\t")
        yield int(n), s


def numbers(r, n):
    f = [lambda: f"{r.randint(0, 23):02d}:{r.randint(0, 59):02d}", lambda: str(r.randint(0, 99999)), lambda: f"05{r.randint(0, 9)}{r.randint(0, 9999999):07d}", lambda: f"{r.uniform(29, 34):.5f}",
         lambda: f"{r.randint(1, 31)}/{r.randint(1, 12)}", lambda: f"{r.randint(1, 100)}%", lambda: f"{r.randint(1, 900)}.{r.randint(0, 975):03d}"]
    return [r.choice([" ", "", "ב-", "at "]) + r.choice(f)() + r.choice([" ", ".", "", ", "]) for _ in range(n)]


def main(heb, eng):
    r = random.Random(1)
    train, held = [], []
    for w, p in ((3, heb), (1, eng)):
        a = list(read(p))
        held.append([x for x in a if x[0] % 10 == 0])
        a = [s for n, s in a if n % 10]
        r.shuffle(a)
        train += [(w, s) for s in a[:190000]]
    train += [(2, s) for s in numbers(r, 20000)]
    cnt = collections.defaultdict(collections.Counter)
    for i, (w, s) in enumerate(train):
        h = []
        y = [T.ID.get(c, T.ESC) for c in s]
        if i % 3 == 0:
            y.append(T.END)                                     # messages are longer than these sentences: end less often than they do
        else:
            y.append(T.ID[" "])
        for q in y:
            for k in range(min(4, len(h)) + 1):
                cnt[tuple(h[len(h) - k:])][q] += w
            h = (h + [q])[-4:]
    base = cnt[()]
    # name, order, least count of a context, least weight (of 200) of an entry in a context of two or more
    for name, order, floor, least in (("0", 0, 0, .5), ("1", 1, 0, .5), ("2s", 2, 1500, 5), ("2", 2, 60, .5), ("3", 3, 250, .5)):
        t = {}
        for c, k in cnt.items():
            if len(c) > order or c and (T.ESC in c or T.END in c):
                continue
            tot = sum(k.values())
            if len(c) >= 2 and tot < floor:
                continue
            top = k.most_common(255)
            if not c:
                scale = 255 / top[0][1]
                items = [(s, max(1, round(base[s] * scale))) for s in sorted(range(T.NS), key=lambda s: -base[s])]
                t[c] = (0, items)
                continue
            scale = 200 / top[0][1]
            items = [(s, min(255, round(n * scale))) for s, n in top if n * scale >= (least if len(c) > 1 else .5)]
            rest = tot - sum(k[s] for s, _ in items)
            t[c] = (max(1, min(255, round((rest + .5 * len(k)) * scale))), items)
        m = T.Model(order, t)
        (ROOT / "configs" / f"text_o{name}.tbl").write_bytes(m.pack())
        print(name, len(t), "contexts, flash estimate", m.flash_bytes())
    out = {}
    for name, h in zip(("heb", "eng"), held):
        h = [x for x in h if all(ord(c) < 0x3000 for c in x[1])]
        r.shuffle(h)
        out[name] = h[:1500]
    (ROOT / "configs" / "text_heldout.json").write_text(json.dumps({"source": "Tatoeba, CC BY 2.0 FR, sentence numbers given; never used for training", **out}, ensure_ascii=False, indent=0) + "\n")


if __name__ == "__main__":
    main(*sys.argv[1:])
