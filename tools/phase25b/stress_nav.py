#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Phase 25B navigation stress campaign on the Preview image's host simulator (SIMULATION, SYNTHETIC events).

Seeded random key presses (never PTT, never a key that transmits) mixed with received calls, texts and reports, run
in chunks of separate simulator processes. Each chunk ends by pressing Back until the home and checking the stack is
empty. A chunk fails on a non-zero exit, a sanitizer report or a stack that does not return. Reproducible: the same
seed gives the same scripts, written next to the results.

    make -C firmware/_work/pr/tests/host -B SANITIZE=1 uiSimPreview      # ASan + UBSan simulator
    python tools/phase25b/stress_nav.py --sim firmware/_work/pr/tests/host/uiSimPreview \\
        --actions 10000 --seed 25 --out docs/phase25b/data/stress_en.json

Nothing here touches a radio.
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import random
import re
import resource
import subprocess
import time

BASE = "m17 dlmode:m17 m17tx:3,ALL"
KEYS = [("up", 14), ("down", 16), ("ok", 14), ("back", 12), ("left", 3), ("right", 3), ("ctx", 4),
        ("long:back", 2)] + [(str(d), 2) for d in range(10)]
CALLS = ["4X1ABC", "4Z5XYZ", "N0PEER", "MM9PDY", "4X1LNGNM"]
TEXTS = ["QRV", "hi", "On_my_way", "הגעתי_לנקודה", "Meeting_at_08:30_(גבעה_3)"]
UNWIND = "back back back back long:back"	# Back four times, then the home gesture (Back alone stops at a discard question, by design)
SAN = re.compile(r"ERROR: AddressSanitizer|runtime error:|LeakSanitizer|SUMMARY: UndefinedBehaviorSanitizer")


def _event(rng):
    r = rng.random()
    c = rng.choice(CALLS)
    if r < 0.35:
        return f"m17apps:msg,{c},{rng.choice(TEXTS)}"
    if r < 0.55:
        return f"m17apps:report,{c}"
    if r < 0.80:
        # random digits can leave the radio on an FM or DMR channel: a received M17 call needs an M17 channel
        return f"dlmode:m17 rssi:{rng.randint(-125, -60)} m17rx:{c},ALL,3,{rng.choice(['voice', 'voice-data', 'data'])} " \
               f"wait:{rng.randint(100, 1500)} m17end"
    return f"wait:{rng.choice([100, 500, 2000, 60000, 700000])}"


def script(rng, n):
    keys, weights = zip(*KEYS)
    out = []
    for _ in range(n):
        out.append(_event(rng) if rng.random() < 0.06 else rng.choices(keys, weights)[0])
    return out


def _probe(exe, host, text, key, png):
    """read one value the simulator checks: an expectation that cannot hold prints what it got"""
    r = subprocess.run([exe, "--geom", "240x320", "--map", "D", "--script", f"{text} expect:{key}=PROBE",
                        "--out", str(png)], cwd=host, capture_output=True, text=True, timeout=600)
    m = re.search(rf"expected {key}=PROBE, got (\S*)", r.stdout + r.stderr)
    return m.group(1) if m else None


def run(exe, host, seed=25, actions=10000, chunk=500, out=None):
    out = pathlib.Path(out or ".")
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    res = {"evidence": "SIMULATION", "seed": seed, "actions": actions, "chunk": chunk, "sim": os.path.basename(exe),
           "chunks": [], "failures": []}
    done = 0
    t0 = time.monotonic()
    while done < actions:
        n = min(chunk, actions - done)
        acts = script(rng, n)
        text = f"{BASE} wait:300 {' '.join(acts)} {UNWIND} wait:300"
        before = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
        t = time.monotonic()
        r = subprocess.run([exe, "--geom", "240x320", "--map", "D", "--script", f"{text} expect:depth=0",
                            "--out", str(out / "stress.png")], cwd=host, capture_output=True, text=True, timeout=900)
        dt = time.monotonic() - t
        rss = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
        log = r.stdout + r.stderr
        c = {"index": len(res["chunks"]), "actions": n, "rc": r.returncode, "seconds": round(dt, 2),
             "max_rss_kib": max(rss, before)}
        if r.returncode != 0 or SAN.search(log):
            m = re.search(r"(?:FAIL |expected ).*", log)
            why = m.group(0) if m else (SAN.search(log).group(0) if SAN.search(log) else f"exit {r.returncode}")
            c["failure"] = why[:300]
            res["failures"].append({"chunk": c["index"], "why": why[:300], "script": f"chunk{c['index']:03}.txt"})
            (out / f"chunk{c['index']:03}.txt").write_text(text + "\n", encoding="utf-8")
        else:
            c["sends"] = _probe(exe, host, text, "m17a_sends", out / "stress.png")
        res["chunks"].append(c)
        done += n
    res["seconds"] = round(time.monotonic() - t0, 1)
    res["max_rss_kib"] = max(c["max_rss_kib"] for c in res["chunks"])
    res["actions_per_second"] = round(actions / max(res["seconds"], 0.001), 1)
    # idle redraw: the home drawn 50 ms apart with nothing changing must be the same frame (no flicker). Each frame
    # comes from its own run of the same script, differing only in the last wait. An age on the screen ("0s ago" ->
    # "1s ago") is a real change, so three pairs at different offsets are drawn: at most one can cross a second, and
    # at least two must be identical
    idle = {}
    for name, pre in (("home_quiet", "rssi:-101"), ("home_heard", "m17lq:full m17apps:msg,4X1ABC,QRV rssi:-90"),
                      ("home_rx", "rssi:-78 m17rx:4Z5XYZ,ALL,3,voice")):
        same = 0
        for w in (1200, 1450, 1700):
            frames = []
            for d in (0, 50):
                png = out / f"idle_{name}_{w + d}.png"
                subprocess.run([exe, "--geom", "240x320", "--map", "D", "--scale", "1", "--script",
                                f"{BASE} {pre} wait:{w + d}", "--out", str(png)], cwd=host, capture_output=True,
                               text=True, timeout=120)
                frames.append(png.read_bytes() if png.exists() else None)
            same += frames[0] is not None and frames[0] == frames[1]
        idle[name] = same >= 2
    res["idle_frames_identical"] = idle
    return res


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--sim", required=True)
    ap.add_argument("--actions", type=int, default=10000)
    ap.add_argument("--chunk", type=int, default=500)
    ap.add_argument("--seed", type=int, default=25)
    ap.add_argument("--sanitizers", default="", help="recorded in the results (how the simulator was built)")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    exe = os.path.abspath(a.sim)
    res = run(exe, os.path.dirname(exe), a.seed, a.actions, a.chunk, pathlib.Path(a.out).resolve().with_suffix(""))
    res["sanitizers"] = a.sanitizers
    pathlib.Path(a.out).write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{a.actions} actions, {len(res['chunks'])} chunks, {len(res['failures'])} failed, {res['seconds']} s, "
          f"max RSS {res['max_rss_kib']} KiB, idle {res['idle_frames_identical']}")
    return 1 if res["failures"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
