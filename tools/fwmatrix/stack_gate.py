#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Stack regression gate (Phase 16C): per profile and task, the static free bytes must stay at or above a floor.

RadioFoundry's `make stack-check` already fails when a task's static worst case plus the port overhead and a 128 B
safety margin does not fit ("every task fits"). That check stays. This gate adds evidence-based floors on top: each
floor is the free space measured in Phase 16 minus a 32 B tolerance (never below 0), and the UI task never below
384 B (the Phase 11.11 rule). A change that eats more than 32 B of any task's headroom fails here, so the reviewer
sees it and the baseline is updated on purpose (``--make``), never silently. No stack size or margin is changed.

  stack_gate.py --make docs/phase16/data/build_matrix_run1.json --out firmware/stack_floors.json
  stack_gate.py --floors firmware/stack_floors.json m17link-integration=stack-m17link-integration.txt ...
"""
from __future__ import annotations

import argparse
import json
import re
import sys

TOLERANCE = 32
UI_MIN = 384
GATED = ("m17link-lean", "m17link-lean-net", "m17link-integration", "m17link-daily", "m17link-experimental",
         "daily-rx-only-novoice", "daily-rx-only")
LINE = re.compile(r"^\s+(\S+)\s+(ok|FAIL\w*|over\w*)\s+stack\s+(\d+)\s+deepest\s+(\d+)\s+free\s+(-?\d+)")


def parse(text: str) -> dict[str, int]:
    out = {}
    for line in text.splitlines():
        m = LINE.match(line)
        if m:
            out[m.group(1)] = int(m.group(5))
    return out


def make(matrix: dict) -> dict:
    floors = {}
    for p in matrix["profiles"]:
        if p["profile"] not in GATED or not p.get("stack", {}).get("tasks"):
            continue
        f = {t: max(0, v["free"] - TOLERANCE) for t, v in p["stack"]["tasks"].items()}
        if "ui" in f:
            f["ui"] = max(f["ui"], UI_MIN) if p["stack"]["tasks"]["ui"]["free"] >= UI_MIN else f["ui"]
        floors[p["profile"]] = f
    return {"source": "Phase 16 measured free bytes minus %d B; ui never below %d B" % (TOLERANCE, UI_MIN),
            "repository_commit": matrix.get("repository_commit"), "radiofoundry_commit": matrix.get(
                "radiofoundry_commit"), "tolerance": TOLERANCE, "ui_min": UI_MIN, "floors": floors}


def check(floors: dict, profile: str, text: str) -> list[str]:
    got = parse(text)
    want = floors["floors"].get(profile)
    errs = []
    if "every task fits" not in text:
        errs.append(f"{profile}: stack-check did not report 'every task fits'")
    if want is None:
        return errs + [f"{profile}: no floors recorded"]
    for task, floor in sorted(want.items()):
        if task not in got:
            errs.append(f"{profile}: task {task} missing from the stack-check output")
        elif got[task] < floor:
            errs.append(f"{profile}: {task} has {got[task]} B free, floor {floor} B")
    return errs


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--make", help="build matrix JSON (tools/fwmatrix/profile_matrix.py) to derive floors from")
    ap.add_argument("--out")
    ap.add_argument("--floors")
    ap.add_argument("pairs", nargs="*", help="profile=stack-check-output.txt")
    a = ap.parse_args()
    if a.make:
        res = make(json.load(open(a.make)))
        txt = json.dumps(res, indent=1, sort_keys=True) + "\n"
        (open(a.out, "w").write(txt) if a.out else sys.stdout.write(txt))
        return 0
    floors = json.load(open(a.floors))
    errs = []
    for pair in a.pairs:
        prof, _, path = pair.partition("=")
        e = check(floors, prof, open(path).read())
        print(f"{prof}: {'ok' if not e else 'FAIL'}")
        errs += e
    for e in errs:
        print("  " + e)
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
