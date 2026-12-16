#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Phase 26A: build the device diagnostics variants (disabled, minimal, full) and measure their cost (BUILD evidence).

For each base profile (m17link-lean, m17link-lean-net, m17link-experimental) this builds CONFIG_M17LINK_DEVDIAG=0, 1
and 2 with M17LINK_PROFILE naming the profile, through tools/phase25_1/eval_matrix.py's build step (flash, RAM, .data,
.bss, make stack-check, the stack gate against firmware/stack_floors.json, the 32 KiB / 8 KiB reserves, warnings,
SHA-256). It adds the symbol checks for this module (linked only when on; sections 51/52 only at level 2) and, with
--identity, proves that level 0 gives the same image as a tree without overlay 1400 (byte for byte).

    tools/device-diagnostics/build_variants.py --out docs/phase26a/data/build_variants.json [--identity]

Builds only. Never flashes, never connects to a radio.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "phase25_1"))
import eval_matrix as em  # noqa: E402

PROFILES = ("m17link-lean", "m17link-lean-net", "m17link-experimental")
LEVELS = {0: "disabled", 1: "minimal", 2: "full"}
# Global symbols left in the linked image. Link-time optimisation inlines or localises the snapshot and the screen
# table entry, so those are checked as defined in their object files and, for the screen, by its name in the image
SYMS_ANY = ("m17l_diag_begin", "m17l_diag_finish", "m17link_devdiag_view")
OBJ_SYMS = {"core/m17link/m17link_devdiag_rf.o": ("m17l_devdiag_snapshot", "m17link_devdiag_view"),
            "core/m17link/m17link_devdiag_ui.o": ("m17l_devdiag_screen", "m17l_devdiag_open")}
IMAGE_STRINGS = (b"Device info", b"dd.schema=")
# Linked into the image at level 1 and 2 (any binding: LTO may localise or rename them, hence the prefix). The screen
# is reached only through the UI's screen table, so this proves the table entry is built for this profile
LINKED_PREFIXES = ("m17l_devdiag_screen",)
SYMS_FULL = ("m17link_devdiag_audio_view", "m17link_devdiag_err_view", "vPortGetHeapStats")


def nm(elf: pathlib.Path) -> set[str]:
    out = em.sh([em.TC + "csky-elf-nm", str(elf)]).stdout
    return {ln.split()[-1] for ln in out.splitlines() if ln.strip()}


def variant(profile: str, level: int) -> dict:
    name = f"{profile}-dd{level}"

    def tf(v: str, lv=level, p=profile) -> str:
        return v + f" CONFIG_M17LINK_DEVDIAG={lv} M17LINK_PROFILE={p}" if lv else v

    em.CONFIGS[name] = (profile, profile, f"{profile}, device diagnostics {LEVELS[level]}", tf)
    r = em.build(name, True)
    r.update({"profile": profile, "level": level, "level_name": LEVELS[level]})
    if "error" in r:
        return r
    syms = nm(em.TREE / r["build_dir"] / "rfoundry_dm32.elf")
    image = (em.TREE / r["build_dir"] / "rfoundry_dm32.elf").read_bytes()
    problems = []
    for s in SYMS_ANY:
        if (s in syms) != (level >= 1):
            problems.append(f"{s} {'missing' if level else 'linked into a disabled image'}")
    for x in IMAGE_STRINGS:
        if (x in image) != (level >= 1):
            problems.append(f"string {x.decode()} {'missing' if level else 'in a disabled image'}")
    for pre in LINKED_PREFIXES:
        if any(n.startswith(pre) for n in syms) != (level >= 1):
            problems.append(f"{pre} {'not linked' if level else 'linked into a disabled image'}")
    if level >= 1:
        for obj, names in OBJ_SYMS.items():
            defined = nm(em.TREE / r["build_dir"] / obj)
            problems += [f"{obj}: {n} not defined" for n in names if n not in defined]
    for s in SYMS_FULL:
        if s == "vPortGetHeapStats" and level < 2:
            continue  # may be linked by RadioFoundry itself
        if (s in syms) != (level >= 2):
            problems.append(f"{s} {'missing' if level >= 2 else 'linked below level 2'}")
    r["symbol_check"] = "PASS" if not problems else "FAIL"
    r["symbol_problems"] = problems
    return r


def identity(profiles) -> dict:
    """Level 0 against a tree without overlay 1400, same identity: the SHA-256 must match"""
    base = em.WORK / "base1400"
    if base.exists():
        subprocess.run(["git", "-C", str(em.WORK / "rf"), "worktree", "remove", "--force", str(base)], check=False)
        shutil.rmtree(base, ignore_errors=True)
    rf = em.sh(["git", "-C", str(em.TREE), "rev-parse", "HEAD"]).stdout.strip()
    subprocess.run(["git", "-C", str(em.WORK / "rf"), "worktree", "add", "-q", "--detach", str(base), rf], check=True)
    subprocess.run(["git", "-C", str(base), "submodule", "update", "-q", "--init", "--depth", "1"], check=True)
    subprocess.run([str(ROOT / "firmware/scripts/sync_tree.sh"), str(base)], check=True, capture_output=True)
    for o in sorted((ROOT / "firmware/overlays").glob("*.patch")):
        if o.name.startswith("1400-"):
            continue
        subprocess.run(["git", "-C", str(base), "apply", str(o)], check=True)
    # the overlay-1400 sources are copied by sync_tree but nothing builds them without the switch
    out = {}
    for p in profiles:
        v = em.sh([str(em.BP), "--vars", p]).stdout.strip().split()
        bdir = f"build/id1400-{p}"
        r = em.sh(["make", "-s", "BOARD=dm32", f"BUILD={bdir}", f"CSKY_GCC_DIR={em.TC}", *v, f"-j{os.cpu_count()}"],
                  cwd=base)
        binp = base / bdir / "rfoundry_dm32.bin"
        out[p] = hashlib.sha256(binp.read_bytes()).hexdigest() if binp.exists() else "no image: " + r.stderr[-300:]
    subprocess.run(["git", "-C", str(em.WORK / "rf"), "worktree", "remove", "--force", str(base)], check=False)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", required=True)
    ap.add_argument("--profiles", nargs="*", default=list(PROFILES))
    ap.add_argument("--identity", action="store_true", help="also build level 0 without overlay 1400 and compare")
    a = ap.parse_args()
    rows, bad = [], 0
    for p in a.profiles:
        for lv in LEVELS:
            r = variant(p, lv)
            rows.append(r)
            if "error" in r:
                print(f"{p} dd{lv}: {r['error']}\n{r.get('log_tail', '')}")
                bad = 1
                continue
            ok = (r["stack_check_every_task_fits"] and r["stack_gate"] == "PASS" and r["flash_reserve_ok"]
                  and r["ram_reserve_ok"] and not r["warnings"] and r["symbol_check"] == "PASS")
            bad |= not ok
            print(f"{p} dd{lv}: flash {r['flash_used']} RAM {r['ram_used']} bss {r['bss']} ui free "
                  f"{r['tasks'].get('ui', {}).get('free')} host free {r['tasks'].get('host', {}).get('free')} gate "
                  f"{r['stack_gate']} symbols {r['symbol_check']} warnings {len(r['warnings'])} {'OK' if ok else 'FAIL'}",
                  flush=True)
    # cost against level 0 of the same profile
    by = {(r["profile"], r["level"]): r for r in rows if "error" not in r}
    for r in rows:
        z = by.get((r.get("profile"), 0))
        if z and "error" not in r:
            r["delta"] = {"flash": r["flash_used"] - z["flash_used"], "ram": r["ram_used"] - z["ram_used"],
                          "bss": (r["bss"] or 0) - (z["bss"] or 0), "data": (r["data"] or 0) - (z["data"] or 0),
                          "stack_free": {t: r["tasks"][t]["free"] - z["tasks"][t]["free"]
                                         for t in r["tasks"] if t in z["tasks"]}}
    ident = None
    if a.identity:
        ident = {"without_overlay_1400": identity(a.profiles)}
        ident["level0"] = {p: by[(p, 0)]["image_sha256"] for p in a.profiles if (p, 0) in by}
        ident["identical"] = {p: ident["level0"].get(p) == ident["without_overlay_1400"].get(p) for p in a.profiles}
        bad |= not all(ident["identical"].values())
        print("identity:", json.dumps(ident["identical"]))
    out = {"evidence": "BUILD", "source_commit": em.sh(["git", "-C", str(ROOT), "rev-parse", "HEAD"]).stdout.strip(),
           "radiofoundry_commit": em.sh(["git", "-C", str(em.TREE), "rev-parse", "HEAD"]).stdout.strip(),
           "flash_total": em.FLASH_TOTAL, "ram_total": em.RAM_TOTAL, "flash_reserve": em.FLASH_RESERVE,
           "ram_reserve": em.RAM_RESERVE, "variants": rows, "identity": ident}
    pathlib.Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    pathlib.Path(a.out).write_text(json.dumps(out, indent=1) + "\n")
    print(f"written {a.out}")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
