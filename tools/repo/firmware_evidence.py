#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Sizes and SHA-256 of the firmware images a CI job built, as JSON text evidence (Phase 16.2, K7).

The images themselves are not uploaded; this record lets the owner compare a local build with the CI build.

  python tools/repo/firmware_evidence.py --build-root firmware/_work/pr/build --out sizes.json
  python tools/repo/firmware_evidence.py --compare a.json b.json --profile m17link-daily-rx-only-novoice
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys


def collect(root: str) -> dict:
    out = {}
    if not os.path.isdir(root):
        return out
    for prof in sorted(os.listdir(root)):
        d = os.path.join(root, prof)
        img = os.path.join(d, "rfoundry_dm32.bin")
        if not os.path.isfile(img):
            continue
        h = hashlib.sha256()
        with open(img, "rb") as f:
            for b in iter(lambda: f.read(1 << 20), b""):
                h.update(b)
        rec = {"image_bytes": os.path.getsize(img), "image_sha256": h.hexdigest()}
        for name in ("version", "flags"):
            p = os.path.join(d, name)
            if os.path.isfile(p):
                rec[name] = open(p, encoding="utf-8", errors="replace").read().strip()[:2000]
        out[prof] = rec
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--build-root")
    ap.add_argument("--out")
    ap.add_argument("--compare", nargs=2)
    ap.add_argument("--profile")
    a = ap.parse_args()
    if a.compare:
        x, y = (json.load(open(p)) for p in a.compare)
        profs = [a.profile] if a.profile else sorted(set(x) & set(y))
        for p in profs:
            hx, hy = (x.get(p) or {}).get("image_sha256"), (y.get(p) or {}).get("image_sha256")
            ok = hx is not None and hx == hy
            print(f"{p}: {'identical' if ok else 'DIFFERENT'} ({hx} / {hy})")
            if not ok:
                print(f"::warning::{p}: the rebuilt image differs from the firmware job's image")
        return 0
    data = collect(a.build_root)
    with open(a.out, "w") as f:
        json.dump(data, f, indent=1)
    print(f"{len(data)} images recorded in {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
