#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Result files -> the tables in docs/hd-data/COMPARISON.md. Without --write it only checks that they are current (exit 1 if not)."""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / "docs/hd-data/COMPARISON.md"
NAMES = {"m17": "M17 once", "m17x3": "M17 3×", "apl": "APL", "apl_best": "APL, best size", "hd1": "HD 1", "hd2": "HD 2", "hd3": "HD 3"}


def compare():
    rows = json.loads((ROOT / "hddata/results/compare.json").read_text(encoding="utf-8"))["rows"]
    at = {(r["what"], r["link"], r["how"]): r for r in rows}
    out = []
    for what in dict.fromkeys(r["what"] for r in rows):
        n = next(r["bytes"] for r in rows if r["what"] == what)
        out += [f"### {what} ({n:,} bytes with envelope)", "", "| C/N0, dB-Hz | " + " | ".join(NAMES.values()) + " |", "|---|" + "---:|" * len(NAMES)]
        for link in dict.fromkeys(r["link"] for r in rows):
            c = []
            for how in NAMES:
                r = at.get((what, link, how))
                p = r.get("confirmed", r.get("arrived")) if r else None
                t = r.get("time_s") if r else None
                c.append("–" if p is None else f"{p * 100:.0f} %" + (f" · {t:.1f} s" if t is not None and p else ""))
            out.append(f"| {link} | " + " | ".join(c) + " |")
        out.append("")
    return "\n".join(out)


def soft():
    rows = json.loads((ROOT / "hddata/results/soft_bits.json").read_text(encoding="utf-8"))["rows"]
    keys = [k for k in rows[0] if k.startswith("fer")]
    out = ["| Rate | C/N0 | Doppler | " + " | ".join(k[4:] for k in keys) + " |", "|---|---|---|" + "---:|" * len(keys)]
    return "\n".join(out + [f"| {r['mcs']} | {r['cn0']} | {r['doppler']} Hz | " + " | ".join(f"{r[k] * 100:.1f} %" for k in keys) + " |" for r in rows])


def render(text):
    for name, body in (("compare", compare()), ("soft", soft())):
        text = re.sub(rf"(<!-- {name} -->\n).*?(<!-- /{name} -->)", lambda m, b=body: m[1] + "\n" + b.strip() + "\n\n" + m[2], text, flags=re.S)
    return text


if __name__ == "__main__":
    old = DOC.read_text(encoding="utf-8")
    new = render(old)
    if "--write" in sys.argv:
        DOC.write_text(new, encoding="utf-8")
    elif new != old:
        sys.exit("docs/hd-data/COMPARISON.md is out of date: python hddata/bench/tables.py --write")
