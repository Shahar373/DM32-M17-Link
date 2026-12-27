#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Sizes of text in bits: UTF-8, 5-bit pages, static models of growing order. Held-out sentences joined to whole messages of about 10, 20, 50, 100 visible
characters, and field messages written for the study. Every message is decoded again and compared. -> results/payload_text.csv, payload_messages.csv"""
import json, random, time
import numpy as np
from common import ROOT, save
from lrd import text as T

MODELS = tuple(m for m in ("0", "1", "2s", "2", "3") if (ROOT / "configs" / f"text_o{m}.tbl").exists())          # o3 (278 KB) is not kept in git: build_textmodel.py


def sizes(s):
    r = dict(utf8=8 * len(s.encode()), pages5=T.fixed_pages(s))
    for m in MODELS:
        e = T.encode(s, T.Model.load(m))
        assert T.decode(e + [0] * 9, T.Model.load(m)) == s, (m, s)
        r[f"o{m}"] = len(e)
    return r


if __name__ == "__main__":
    t, r, rows = time.time(), random.Random(3), []
    held = json.loads((ROOT / "configs" / "text_heldout.json").read_text())
    pick = {"Hebrew": lambda: r.choice(held["heb"])[1], "English": lambda: r.choice(held["eng"])[1], "mixed": lambda: r.choice(held[r.choice(["heb", "heb", "eng"])])[1]}
    for kind, f in pick.items():
        for n in (10, 20, 50, 100):
            a = []
            while len(a) < 150:
                s = f()
                while T.visible(s) < n * .92:
                    s += " " + f()
                if T.visible(s) <= n * 1.08 + 1:
                    a.append((s, sizes(s)))
            chars = np.array([T.visible(s) for s, _ in a])
            for m in a[0][1]:
                b = np.array([x[m] for _, x in a]) * n / chars
                rows.append(dict(text=kind, visible_chars=n, method=m, mean_bits=float(b.mean()), p95_bits=float(np.quantile(b, .95)), max_bits=float(b.max()), bits_per_char=float(b.mean() / n), messages=len(a), fits_448=float(np.mean([x[m] + 33 <= 448 for _, x in a])), fits_576=float(np.mean([x[m] + 33 <= 576 for _, x in a])),
                                 table_bytes=T.Model.load(m[1:]).flash_bytes() if m[0] == "o" else 0))
    save("payload_text", rows, t, seed=3)
    for k in ("Hebrew", "mixed", "English"):
        for m in ("utf8", "pages5", *("o" + x for x in MODELS)):
            print(k, m, *[f"{x['mean_bits']:.0f}/{x['p95_bits']:.0f}/{x['max_bits']:.0f}" for x in rows if x["text"] == k and x["method"] == m])
    rows = [dict(set=k, text=s, code_points=len(s), visible=T.visible(s), utf8_bytes=len(s.encode()), **sizes(s)) for k, v in json.loads((ROOT / "configs" / "field_messages.json").read_text()).items() if k != "note" for s in v]
    save("payload_messages", rows)
    for x in rows:
        print(x["set"], x["visible"], x["utf8"], x["pages5"], *[x["o" + m] for m in MODELS], x["text"][:40])
