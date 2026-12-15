#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Regenerate the toolkit's reference data from local builds (Linux/WSL, needs firmware/_work):

  data/stack_expected.json  per profile and task: stack size, official static free, refined static free
                            (tools/firmware-validation/stack_refine.py over the built profiles)
  data/build_records.json   SHA-256, size and identity of each image recorded by firmware/lean/build_lean.sh
                            (firmware/_work/memory/candidates/<profile>.txt)

  gen_data.py [--profiles P ...]

It BUILDS nothing: build first (firmware/scripts/build_profiles.sh or build_lean.sh). STATIC ANALYSIS and BUILD
figures only; nothing here is a measurement on a radio.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import stack_refine  # noqa: E402

PROFILES = ["m17link-lean", "m17link-lean-net", "m17link-integration", "m17link-daily", "m17link-experimental",
            "daily-rx-only-novoice"]


def records(cand: pathlib.Path) -> list[dict]:
    out = []
    for f in sorted(cand.glob("*.txt")):
        kv = {}
        for line in f.read_text().splitlines():
            k, _, v = line.partition(": ")
            kv[k.strip()] = v.strip()
        if not re.fullmatch(r"[0-9a-f]{64}", kv.get("sha256", "")):
            continue
        size = re.search(r"FLASH:\s+(\d+) B", f.read_text())
        out.append({"profile": kv.get("profile"), "commit": kv.get("repository commit"),
                    "commit_time": kv.get("repository commit time"), "sha256": kv["sha256"],
                    "size": int(size.group(1)) if size else None,
                    "modified_tracked_files": int(kv.get("modified tracked files", "-1")),
                    "reproducible": kv.get("reproducible"), "radiofoundry": kv.get("RadioFoundry tree"),
                    "role": "Phase 16.1 build record (BUILD; not hardware verified)"})
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--profiles", nargs="*", default=PROFILES)
    ap.add_argument("--no-stack", action="store_true")
    a = ap.parse_args()
    (HERE / "data").mkdir(exist_ok=True)
    if not a.no_stack:
        prof = {}
        for p in a.profiles:
            r = stack_refine.analyse(p)
            prof[p] = {"tasks": {t: {k: v[k] for k in ("stack", "official_free", "refined_free")}
                                 for t, v in r["tasks"].items()}}
        (HERE / "data" / "stack_expected.json").write_text(json.dumps(
            {"kind": "STATIC ANALYSIS", "margin_bytes": 128, "port_overhead_bytes": 68,
             "note": "free = stack - (deepest static chain + 68 B port overhead + 128 B margin)",
             "profiles": prof}, indent=1) + "\n")
    recs = records(ROOT / "firmware" / "_work" / "memory" / "candidates")
    (HERE / "data" / "build_records.json").write_text(json.dumps({"kind": "BUILD", "records": recs}, indent=1) + "\n")
    print(f"stack profiles: {0 if a.no_stack else len(a.profiles)}, build records: {len(recs)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
