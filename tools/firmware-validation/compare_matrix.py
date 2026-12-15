#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Compare two profile matrices (tools/fwmatrix/profile_matrix.py --out) and print Markdown tables: flash and RAM per
profile with the change, the remaining capacity after the Phase 16.1 reserve (8 KiB RAM, 32 KiB flash), and the static
free stack per task. BUILD and STATIC ANALYSIS figures only.

  compare_matrix.py BEFORE.json AFTER.json [--stack-profiles p1,p2]
"""
from __future__ import annotations

import argparse
import json
import sys

RESERVE_RAM = 8 * 1024
RESERVE_FLASH = 32 * 1024


def load(path):
    d = json.load(open(path))
    return d, {p["profile"]: p for p in d["profiles"]}


def sign(n):
    return f"{n:+,}" if n else "0"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("before")
    ap.add_argument("after")
    ap.add_argument("--stack-profiles", default="m17link-lean,m17link-lean-net,m17link-integration,m17link-daily,"
                                                "m17link-experimental,daily-rx-only-novoice")
    a = ap.parse_args()
    db, b = load(a.before)
    da, f = load(a.after)
    print(f"Before: `{db['repository_commit'][:7]}`; after: `{da['repository_commit'][:7]}`; "
          f"flash total {da['flash_total']:,} B, RAM total {da['ram_total']:,} B.\n")
    print("| Profile | Flash before | Flash after | Δ flash | RAM before | RAM after | Δ RAM | Flash left after 32 KiB reserve "
          "| RAM left after 8 KiB reserve | Warnings | SHA-256 (after, first 16) |")
    print("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|")
    for name, x in f.items():
        y = b.get(name, {})
        if not x.get("built"):
            print(f"| {name} | | NOT BUILT | | | | | | | | |")
            continue
        fl, ra = x["flash_bytes"], x.get("ram_bytes")
        fb, rb = y.get("flash_bytes"), y.get("ram_bytes")

        def n(v):
            return f"{v:,}" if v is not None else "n/a"
        dr = sign(ra - rb) if ra is not None and rb is not None else "n/a"
        rl = n(da["ram_total"] - ra - RESERVE_RAM) if ra is not None else "n/a"
        print(f"| {name} | {n(fb)} | {fl:,} | {sign(fl - fb) if fb is not None else 'n/a'} | {n(rb)} | {n(ra)} | {dr} | "
              f"{da['flash_total'] - fl - RESERVE_FLASH:,} | {rl} | "
              f"{x.get('warnings')} | `{x['sha256'][:16]}` |")
    print()
    for name in a.stack_profiles.split(","):
        x, y = f.get(name), b.get(name)
        if not x or not x.get("stack"):
            continue
        print(f"**{name}** (static free bytes per task; `every task fits`: {x['stack'].get('fits')})\n")
        print("| Task | Stack | Free before | Free after | Δ |")
        print("|---|---:|---:|---:|---:|")
        for t, s in x["stack"]["tasks"].items():
            fb = (y or {}).get("stack", {}).get("tasks", {}).get(t, {}).get("free")
            print(f"| {t} | {s['stack']} | {fb if fb is not None else '-'} | {s['free']} | "
                  f"{sign(s['free'] - fb) if fb is not None else '-'} |")
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
