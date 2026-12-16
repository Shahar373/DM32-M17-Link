#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Phase 25.1 combined firmware evaluation (BUILD evidence only).

It BUILDS images and reads them: it never flashes, never opens a serial port, never writes a radio's flash and never
transmits. No profile in firmware/scripts/build_profiles.sh changes: every evaluation configuration is an existing
profile's make variables (``build_profiles.sh --vars``) with documented substitutions, built into its own directory
``build/eval25-<name>`` of the prepared tree.

    python tools/phase25_1/eval_matrix.py --out docs/phase25-1/data/eval_matrix.json [--only A D] [--no-build]

Prerequisites: firmware/scripts/fetch_toolchain.sh, fetch_radiofoundry.sh and ``build_profiles.sh --prepare`` (or a
tree prepared by build_profiles.sh). M17LINK_FW_WORK / M17LINK_FW_TREE are honoured as in build_profiles.sh.

Per configuration: exact make variables, compiler, source commit, linker FLASH/RAM, free and percent, .data/.bss,
every task's static stack margin (``make stack-check``), the stack gate against firmware/stack_floors.json (evaluation
configurations are held to the floors of the profile they derive from), the 32 KiB flash / 8 KiB RAM reserves,
compiler warnings and the image's SHA-256. Exit 1 if any build, stack check, gate or reserve fails.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
FW = ROOT / "firmware"
WORK = pathlib.Path(os.environ.get("M17LINK_FW_WORK", FW / "_work"))
TREE = pathlib.Path(os.environ.get("M17LINK_FW_TREE", WORK / "pr"))
TC = str(WORK / "toolchain/opt/csky-elf/bin") + "/"
BP = FW / "scripts/build_profiles.sh"
FLASH_TOTAL = 901_120          # boards/dm32/memory.ld FLASH region (the linker prints "880 KB")
RAM_TOTAL = 211_456            # boards/dm32/memory.ld RAM region (up to the codec window)
FLASH_RESERVE = 32 * 1024      # mandatory reserves (docs/memory)
RAM_RESERVE = 8 * 1024
UI_MIN = 384

# name -> (base profile, floors profile, description, transform of the base variables)


def _home6(v: str) -> str:
    out = re.sub(r"CONFIG_M17LINK_HOME=\d+", "CONFIG_M17LINK_HOME=6", v)
    assert "CONFIG_M17LINK_HOME=6" in out, "base profile has no home design"
    return out


def _v2(v: str) -> str:
    return v + " CONFIG_M17LINK_MSG_V2=y"


CONFIGS = {
    # the five existing profiles, unchanged
    "m17link-lean": ("m17link-lean", "m17link-lean", "profile as shipped", lambda v: v),
    "m17link-lean-net": ("m17link-lean-net", "m17link-lean-net", "profile as shipped", lambda v: v),
    "m17link-integration": ("m17link-integration", "m17link-integration", "profile as shipped", lambda v: v),
    "m17link-daily": ("m17link-daily", "m17link-daily", "profile as shipped", lambda v: v),
    "m17link-experimental": ("m17link-experimental", "m17link-experimental", "profile as shipped", lambda v: v),
    # evaluation-only configurations (never a profile default)
    "A": ("m17link-lean", "m17link-lean", "Lean baseline (home D)", lambda v: v),
    "B": ("m17link-lean", "m17link-lean", "Lean + Home E.3", _home6),
    "C": ("m17link-lean", "m17link-lean", "Lean + Messenger V2", _v2),
    "D": ("m17link-lean", "m17link-lean", "Lean + Home E.3 + Messenger V2", lambda v: _v2(_home6(v))),
    "E": ("m17link-lean-net", "m17link-lean-net", "Lean-net + Home E.3 + Messenger V2", lambda v: _v2(_home6(v))),
    "F": ("m17link-experimental", "m17link-experimental", "Experimental + Home E.3", _home6),
}
STACK_LINE = re.compile(r"^\s+(\S+)\s+(ok|FAIL\w*|over\w*)\s+stack\s+(\d+)\s+deepest\s+(\d+)\s+free\s+(-?\d+)")


def sh(cmd, **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def build(name: str, do_build: bool) -> dict:
    base, floors_p, desc, tf = CONFIGS[name]
    base_vars = sh([str(BP), "--vars", base]).stdout.strip()
    v = tf(base_vars)
    bdir = f"build/eval25-{name}"
    elf = TREE / bdir / "rfoundry_dm32.elf"
    args = ["make", "-s", "BOARD=dm32", f"BUILD={bdir}", f"CSKY_GCC_DIR={TC}"] + v.split()
    log = ""
    if do_build:
        for f in ("rfoundry_dm32.elf", "rfoundry_dm32.bin"):
            (TREE / bdir / f).unlink(missing_ok=True)
        r = sh(args + [f"-j{os.cpu_count()}"], cwd=TREE)
        log = r.stdout + r.stderr
        (TREE / bdir).mkdir(parents=True, exist_ok=True)
        (TREE / bdir / "eval25-build.log").write_text(log)
    else:
        p = TREE / bdir / "eval25-build.log"
        log = p.read_text() if p.exists() else ""
    res = {"name": name, "base_profile": base, "description": desc, "make_vars": v, "build_dir": bdir}
    if not elf.exists():
        res["error"] = "no image"
        res["log_tail"] = log[-2000:]
        return res
    fl = re.findall(r"FLASH:\s+(\d+) B", log)
    ra = re.findall(r"RAM:\s+(\d+) B", log)
    size = sh([TC + "csky-elf-size", "-A", str(elf)]).stdout
    sec = {m.group(1): int(m.group(2)) for m in re.finditer(r"^(\.\S+)\s+(\d+)\s+\d+", size, re.M)}
    flash = int(fl[-1]) if fl else None
    ram = int(ra[-1]) if ra else None
    warnings = [l for l in log.splitlines() if "warning" in l.lower()]
    st = sh(args + ["stack-check"], cwd=TREE)
    tasks = {}
    for line in st.stdout.splitlines():
        m = STACK_LINE.match(line)
        if m:
            tasks[m.group(1)] = {"stack": int(m.group(3)), "deepest": int(m.group(4)), "free": int(m.group(5)),
                                 "ok": m.group(2) == "ok"}
    (TREE / bdir / "stack.txt").write_text(st.stdout + st.stderr)
    floors = json.loads((FW / "stack_floors.json").read_text())["floors"].get(floors_p, {})
    gate = []
    for t, fv in floors.items():
        got = tasks.get(t, {}).get("free")
        if got is None or got < fv:
            gate.append(f"{t}: free {got} < floor {fv}")
    ui_free = tasks.get("ui", {}).get("free")
    if ui_free is None or ui_free < UI_MIN:
        gate.append(f"ui: free {ui_free} < {UI_MIN}")
    binp = TREE / bdir / "rfoundry_dm32.bin"
    cc = sh([TC + "csky-elf-gcc", "--version"]).stdout.splitlines()[0]
    res.update({
        "toolchain": cc,
        "flash_used": flash, "flash_free": FLASH_TOTAL - flash, "flash_pct": round(100 * flash / FLASH_TOTAL, 2),
        "ram_used": ram, "ram_free": RAM_TOTAL - ram, "ram_pct": round(100 * ram / RAM_TOTAL, 2),
        "data": sec.get(".data"), "bss": sec.get(".bss"), "sections": sec,
        "stack_check_every_task_fits": "every task fits" in st.stdout,
        "tasks": tasks, "floors_profile": floors_p, "stack_gate": "PASS" if not gate else "FAIL", "stack_gate_detail": gate,
        "flash_reserve_ok": FLASH_TOTAL - flash >= FLASH_RESERVE, "ram_reserve_ok": RAM_TOTAL - ram >= RAM_RESERVE,
        "warnings": warnings,
        "image_sha256": hashlib.sha256(binp.read_bytes()).hexdigest() if binp.exists() else None,
        "e3_linked": " m17l_home_e3_rx" in sh([TC + "csky-elf-nm", str(elf)]).stdout,
        "msg_v2": "CONFIG_M17LINK_MSG_V2=y" in v,
        "e3_requested": "CONFIG_M17LINK_HOME=6" in v,
    })
    return res


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", required=True)
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--no-build", action="store_true", help="collect from existing eval25 build directories")
    a = ap.parse_args()
    names = a.only or list(CONFIGS)
    commit = sh(["git", "-C", str(ROOT), "rev-parse", "HEAD"]).stdout.strip()
    rf = sh(["git", "-C", str(TREE), "rev-parse", "HEAD"]).stdout.strip()
    rows, bad = [], 0
    for n in names:
        print(f"=== {n}: {CONFIGS[n][2]}", flush=True)
        r = build(n, not a.no_build)
        rows.append(r)
        if "error" in r:
            print(f"{n}: {r['error']}\n{r.get('log_tail', '')}")
            bad = 1
            continue
        ok = (r["stack_check_every_task_fits"] and r["stack_gate"] == "PASS" and r["flash_reserve_ok"]
              and r["ram_reserve_ok"] and not r["warnings"]
              and r["e3_linked"] == r["e3_requested"])
        bad |= not ok
        print(f"{n}: flash {r['flash_used']} ({r['flash_pct']}%) RAM {r['ram_used']} ({r['ram_pct']}%) "
              f"ui free {r['tasks'].get('ui', {}).get('free')} gate {r['stack_gate']} warnings {len(r['warnings'])} "
              f"{'OK' if ok else 'FAIL'}", flush=True)
    out = {"source_commit": commit, "radiofoundry_commit": rf, "flash_total": FLASH_TOTAL, "ram_total": RAM_TOTAL,
           "flash_reserve": FLASH_RESERVE, "ram_reserve": RAM_RESERVE, "evidence": "BUILD", "configs": rows}
    pathlib.Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    pathlib.Path(a.out).write_text(json.dumps(out, indent=1) + "\n")
    print(f"written {a.out}")
    return bad


if __name__ == "__main__":
    sys.exit(main())
