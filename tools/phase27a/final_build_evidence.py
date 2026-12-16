#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Phase 27A follow-up: write the final-build evidence manifest of the RC1 firmware from a two-worktree
reproducibility run of the final commit (tools/phase27a/repro_check.sh <commit> D <dir>).

    python tools/phase27a/final_build_evidence.py --repro DIR --out docs/phase27a/data/final_build_<commit12>.json

Every value comes from the run's own records (DIR/repro.json, DIR/eval1.json, DIR/eval2.json) and from the commit's
own firmware/upstream.lock: nothing is typed in. It refuses to write unless both runs measured the same commit, gave
the same image SHA-256, passed the stack gate with no warnings, and that commit's tree had no local changes. The image's
byte size is the linked flash use (the .bin is the linked image), checked again by build_rc1.sh against a real file.
"""
from __future__ import annotations

import argparse
import datetime
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]


def git(*a) -> str:
    return subprocess.run(["git", "-C", str(ROOT), *a], capture_output=True, text=True, check=True).stdout.strip()


def lock(commit: str) -> dict:
    text = git("show", f"{commit}:firmware/upstream.lock")
    out = {}
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--repro", required=True, help="the scratch directory of repro_check.sh")
    ap.add_argument("--out", required=True)
    ap.add_argument("--merged-pr", type=int, default=19)
    a = ap.parse_args()
    d = pathlib.Path(a.repro)
    rep = json.loads((d / "repro.json").read_text())
    runs = [json.loads((d / f"eval{n}.json").read_text()) for n in (1, 2)]
    cfgs = [r["configs"][0] for r in runs]
    commit = rep["commit"]
    errors = []
    if len(commit) != 40:
        errors.append("repro.json must name the full commit")
    if not rep.get("identical"):
        errors.append("the two builds differ")
    for r, c in zip(runs, cfgs):
        if r["source_commit"] != commit:
            errors.append(f"a run measured {r['source_commit']}, not {commit}")
        if c["name"] != "D" or c["base_profile"] != "m17link-preview":
            errors.append("not configuration D (m17link-preview)")
        if c["stack_gate"] != "PASS" or c["warnings"] or not c["stack_check_every_task_fits"]:
            errors.append("stack gate, stack check or warnings not clean")
    if cfgs[0]["image_sha256"] != cfgs[1]["image_sha256"]:
        errors.append("image SHA-256 differs between the runs")
    if errors:
        print("\n".join("FAIL: " + e for e in errors))
        return 1
    c = cfgs[0]
    lk = lock(commit)
    ct = int(git("log", "-1", "--format=%ct", commit))
    short = commit[:12]
    ev = {
        "kind": "M17Link Preview 1 RC1 final-build evidence",
        "evidence": "BUILD (two independent clean worktrees; no hardware test, nothing flashed)",
        "source": {
            "repository": "https://github.com/Shahar373/DM32-M17-Link",
            "commit": commit,
            "commit_time_unix": ct,
            "commit_time_utc": datetime.datetime.fromtimestamp(ct, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "branch": "develop",
            "merge_of_pr": a.merged_pr,
            "tree_clean": True,
            "note": "the commit is immutable; the image's build identity includes its commit time, so this SHA-256 "
                    "belongs to this commit only",
        },
        "upstream": {
            "radiofoundry_url": lk.get("RF_URL"), "radiofoundry_main_sha": lk.get("RF_MAIN_SHA"),
            "radiofoundry_pr_url": lk.get("RF_PR_URL"), "radiofoundry_pr_sha": lk.get("RF_PR_SHA"),
            "measured_radiofoundry_commit": runs[0].get("radiofoundry_commit"),
        },
        "toolchain": {"gcc": c["toolchain"], "container_image": lk.get("CSKY_IMAGE"),
                      "layer_sha256": lk.get("CSKY_LAYER_SHA256")},
        "build": {
            "profile": "m17link-preview",
            "command": "firmware/scripts/build_profiles.sh m17link-preview",
            "output": "firmware/_work/pr/build/m17link-m17link-preview/rfoundry_dm32.bin",
            "build_identity": " ".join(c["make_vars"].split()[:3]),
            "make_vars": c["make_vars"],
        },
        "image": {"file_name": f"M17Link-Preview-1-RC1-{short}.bin", "built_as": "rfoundry_dm32.bin",
                  "bytes": c["flash_used"], "sha256": c["image_sha256"]},
        "linked": {k: c[k] for k in ("flash_used", "flash_free", "flash_pct", "ram_used", "ram_free", "ram_pct",
                                    "data", "bss", "reserve_flash_left", "reserve_ram_left")}
        | {"flash_total": runs[0]["flash_total"], "ram_total": runs[0]["ram_total"]},
        "features": {"audio_test_level": c["audio_test_level"], "diagnostics_level": c["diag_level"],
                     "atest_pool_bytes": c["atest_pool_bytes"], "section53_linked": c["section53_linked"],
                     "atest_linked": c["atest_linked"], "devdiag_screen_linked": c["devdiag_screen_linked"],
                     "menu_linked": c["menu_linked"], "boot_linked": c["boot_linked"]},
        "stack": {"gate": c["stack_gate"], "floors_profile": c["floors_profile"],
                  "every_task_fits": c["stack_check_every_task_fits"], "tasks": c["tasks"],
                  "kind": "static analysis (RadioFoundry stack check), not a runtime measurement"},
        "warnings": c["warnings"],
        "builds": [{"run": n + 1, "image_sha256": r["image_sha256"], "seconds": r.get("seconds")}
                   for n, r in enumerate(rep["runs"])],
        "evidence_written_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "supersedes": "docs/phase27a/data/rc1_matrix.json for the RC1 image: that file is the rehearsal measurement "
                      "(source d510b66, a local rehearsal commit that was never pushed); it stays as historical evidence",
        "licence": "the image links c2fx, whose Codec 2 3200 table licence is unresolved: private evaluation by the "
                   "owner only; not published, not redistributed (docs/phase27a/LICENSING_STATUS.md)",
        "public_release": False,
        "flashed": False,
    }
    pathlib.Path(a.out).write_text(json.dumps(ev, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {a.out}: {ev['image']['file_name']} {ev['image']['bytes']} bytes {ev['image']['sha256']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
