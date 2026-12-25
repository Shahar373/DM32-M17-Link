#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Phase 27A: 10,000 SYNTHETIC diagnostics snapshots through the host collector (HOST, SYNTHETIC; no radio).

Each snapshot is one of the Phase 26A fixtures with seeded damage (lines dropped, values replaced by junk, a view
cut off, foreign keys and control characters added) and goes through devdiag.parse_text, summary_text and render_html.
Checked for each: no exception, an overall grade from the four known, the privacy flags all false, no control
character in the summary, and no key outside the documented lists in the snapshot.

    python tools/phase27a/diag_campaign.py --count 10000 --seed 27 --out docs/phase27a/data/diag_campaign.json
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import pathlib
import random
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("devdiag", ROOT / "tools/device-diagnostics/devdiag.py")
dd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dd)
JUNK = ["", "-", "x" * 300, "\x1b[2J", "99999999999999999999", "-5", "0x7fffffff", "nan", "דוגמה", "1,2", ";rm -rf /"]
KEYS = ["zz", "lat", "call", "x\x07"]


def damage(rng: random.Random, text: str) -> str:
    out = []
    for ln in text.splitlines():
        r = rng.random()
        if r < 0.03:
            continue
        if r < 0.06 and "=" in ln:
            ln = ln.split("=", 1)[0] + "=" + rng.choice(JUNK)
        if r < 0.065 and ln.startswith("## view"):
            break
        out.append(ln)
        if rng.random() < 0.01:
            out.append(f"{rng.choice(['dd.', 'atest.', 'evil.', 'stk.'])}{rng.choice(KEYS)}=1")
    return "\n".join(out) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--count", type=int, default=10000)
    ap.add_argument("--seed", type=int, default=27)
    ap.add_argument("--out")
    a = ap.parse_args()
    rng = random.Random(a.seed)
    fixtures = {p.stem: p.read_text(encoding="utf-8") for p in sorted((ROOT / "tools/device-diagnostics/fixtures").glob("*.txt"))}
    grades, fails = {}, []
    t0 = time.monotonic()
    for i in range(a.count):
        name = rng.choice(sorted(fixtures))
        text = damage(rng, fixtures[name])
        try:
            s = dd.parse_text(text, kind="SYNTHETIC", source=f"campaign:{i}", label=name, collected="2026-12-01T00:00:00Z")
            summ = dd.summary_text(s)
            dd.render_html(s)
            assert s["overall"] in (dd.PASS, dd.WARN, dd.FAIL, dd.UNKNOWN), s["overall"]
            assert not any(s["privacy"].values()), s["privacy"]
            assert not any(ord(c) < 32 and c not in "\n\t" for c in summ), "control character in the summary"
            # an undocumented key is dropped; only its cleaned name is listed (parse.dropped_names), never its value
            names = s.get("parse", {}).pop("dropped_names", [])
            assert all(all(32 <= ord(c) < 127 for c in n) for n in names), "a dropped key's name is not cleaned"
            blob = json.dumps(s, ensure_ascii=False)
            assert "evil." not in blob and "\x07" not in blob, "an undocumented key reached the snapshot"
            grades[s["overall"]] = grades.get(s["overall"], 0) + 1
        except Exception as e:  # noqa: BLE001 - every failure is recorded
            fails.append({"i": i, "fixture": name, "error": f"{type(e).__name__}: {e}"[:200]})
    res = {"evidence": "HOST, SYNTHETIC", "seed": a.seed, "snapshots": a.count, "failures": len(fails),
           "first_failures": fails[:10], "grades": grades, "seconds": round(time.monotonic() - t0, 1)}
    print(json.dumps(res))
    if a.out:
        pathlib.Path(a.out).write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
