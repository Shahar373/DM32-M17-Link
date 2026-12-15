#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Firmware profile matrix (Phase 16B): build every profile, run the static stack check, and record the results.

Host-only. It BUILDS images and reads them; it never flashes, opens a serial port or transmits.

    python tools/fwmatrix/profile_matrix.py --build --out docs/phase16/data/build_matrix.json --md docs/phase16/data/build_matrix.md
    python tools/fwmatrix/profile_matrix.py --out ...            # collect from the existing build trees only

Per profile: build result, warnings, flash and RAM use and free, every task's stack margin (static worst case after
the RTOS port overhead and the 128-byte margin), switches on and off, the image's SHA-256, the compiler, this
repository's commit and the RadioFoundry commit.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
FW = ROOT / "firmware"
WORK = FW / "_work"
TREE = WORK / "pr"
TC = str(WORK / "toolchain/opt/csky-elf/bin") + "/"
SCRIPT = FW / "scripts/build_profiles.sh"
FLASH_TOTAL = 880 * 1024
RAM_TOTAL = 211_456

# every profile build_profiles.sh knows, in the order of firmware/profiles.md
PROFILES = ["m17link-lean", "m17link-lean-net", "m17link-integration", "m17link-daily", "m17link-experimental",
            "m17link-c1a", "m17link-c1a-ramfft", "m17link-msg-long", "daily-rx-only", "daily-rx-only-novoice",
            "daily", "daily-no-kiss", "daily-aprs", "baseline", "lab-rx-only", "m17-voice", "m17-voice-packet",
            "m17-full-exp", "m17link-daily-5b", "m17link-experimental-5b"]
# the profiles whose UI task is gated at 384 bytes free in CI (Hebrew UI) and the RX+TX ones that must fit at all
UI_GATED = ("m17link-integration", "m17link-experimental", "m17link-lean", "m17link-lean-net")


def sh(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def profile_vars(p: str) -> str:
    return sh([str(SCRIPT), "--vars", p]).stdout.strip()


def switches(v: str) -> tuple[list[str], list[str]]:
    on, off = [], []
    for tok in v.split():
        m = re.fullmatch(r"(CONFIG_\w+|TCP_CONNS)=(.*)", tok)
        if not m:
            continue
        k, val = m.groups()
        (off if val == "n" else on).append(k if val in ("y", "n") else f"{k}={val}")
    # a later assignment wins (make semantics): keep the last state of each switch
    last = {}
    for tok in v.split():
        m = re.fullmatch(r"(CONFIG_\w+|TCP_CONNS)=(.*)", tok)
        if m:
            last[m.group(1)] = m.group(2)
    on = sorted(k if val == "y" else f"{k}={val}" for k, val in last.items() if val != "n")
    off = sorted(k for k, val in last.items() if val == "n")
    return on, off


def parse_build_log(log: str) -> dict:
    """Per profile: the FLASH/RAM lines, warnings and errors from build_profiles.sh's output."""
    out: dict[str, dict] = {}
    cur = None
    for line in log.splitlines():
        m = re.match(r"=== (\S+): make", line)
        if m:
            cur = out.setdefault(m.group(1), {"warnings": 0, "errors": 0, "checks": []})
            continue
        if cur is None:
            continue
        # GNU ld prints the used size in B, or in KB/MB when it is an exact multiple (179200 B is "175 KB")
        mm = re.search(r"(FLASH|RAM):\s+(\d+) (B|KB|MB)\b", line)
        if mm:
            cur["linker_" + mm.group(1).lower()] = int(mm.group(2)) * {"B": 1, "KB": 1024, "MB": 1024 * 1024}[mm.group(3)]
        if re.search(r"\bwarning\b", line, re.I):
            cur["warnings"] += 1
        if re.search(r"\berror\b", line, re.I) and "0 errors" not in line:
            cur["errors"] += 1
        if line.rstrip().endswith(": OK"):
            cur["checks"].append(line.split(": ", 1)[1].rsplit(": OK", 1)[0])
    return out


def stack_check(p: str, v: str) -> dict:
    r = sh(["make", "-s", "BOARD=dm32", f"BUILD=build/m17link-{p}", f"CSKY_GCC_DIR={TC}", *v.split(), "stack-check"],
           cwd=TREE)
    tasks = {}
    for line in r.stdout.splitlines():
        m = re.match(r"\s+(\S+)\s+(ok|FAIL|over)\s+stack\s+(\d+)\s+deepest\s+(\d+)\s+free\s+(-?\d+)", line)
        if m:
            tasks[m.group(1)] = {"state": m.group(2), "stack": int(m.group(3)), "deepest": int(m.group(4)),
                                 "free": int(m.group(5))}
    fits = "every task fits" in r.stdout
    least = min(tasks.items(), key=lambda kv: kv[1]["free"]) if tasks else None
    return {"fits": fits, "tasks": tasks, "least": {"task": least[0], "free": least[1]["free"]} if least else None,
            "exit": r.returncode}



def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--build", action="store_true", help="build every profile first (about 6 minutes on 4 cores)")
    ap.add_argument("--profiles", nargs="*", default=PROFILES)
    ap.add_argument("--log", help="build_profiles.sh output to parse (default: the one this run writes)")
    ap.add_argument("--out", required=True, help="JSON output")
    ap.add_argument("--md", help="Markdown table output")
    a = ap.parse_args()

    logp = pathlib.Path(a.log) if a.log else WORK / "profile_matrix_build.log"
    if a.build:
        r = sh([str(SCRIPT), *a.profiles])
        logp.write_text(r.stdout + r.stderr)
        if r.returncode != 0:
            print(r.stdout[-3000:], r.stderr[-3000:], file=sys.stderr)
    log = parse_build_log(logp.read_text()) if logp.exists() else {}
    commit = sh(["git", "-C", str(ROOT), "rev-parse", "HEAD"]).stdout.strip()
    dirty = len([x for x in sh(["git", "-C", str(ROOT), "status", "--porcelain", "--untracked-files=no"]).stdout
                 .splitlines() if x.strip()])
    rf = sh(["git", "-C", str(TREE), "rev-parse", "HEAD"]).stdout.strip()
    cc = sh([f"{TC}csky-elf-gcc", "--version"]).stdout.splitlines()[0]
    rows = []
    for p in a.profiles:
        b = TREE / f"build/m17link-{p}"
        elf, binf = b / "rfoundry_dm32.elf", b / "rfoundry_dm32.bin"
        v = profile_vars(p)
        on, off = switches(v)
        row = {"profile": p, "built": elf.exists() and binf.exists(), "make_vars": v, "switches_on": on,
               "switches_off": off, **log.get(p, {"warnings": None, "errors": None, "checks": []})}
        row["build_ok"] = row["built"] and row.get("errors") == 0
        if row["built"]:
            # the linker's region report (build log); the image size as a cross-check
            flash = row.get("linker_flash", binf.stat().st_size)
            ram = row.get("linker_ram")
            row.update(flash_bytes=flash, flash_pct=round(100 * flash / FLASH_TOTAL, 2), flash_free=FLASH_TOTAL - flash,
                       image_bytes=binf.stat().st_size, sha256=hashlib.sha256(binf.read_bytes()).hexdigest())
            if ram is not None:
                row.update(ram_bytes=ram, ram_pct=round(100 * ram / RAM_TOTAL, 2), ram_free=RAM_TOTAL - ram)
            row["stack"] = stack_check(p, v)
        rows.append(row)
        print(f"{p:28} built={row['built']} warn={row.get('warnings')} flash={row.get('flash_bytes')} "
              f"stack_least={row.get('stack', {}).get('least')}", flush=True)
    res = {"repository_commit": commit, "modified_tracked_files": dirty, "radiofoundry_commit": rf, "compiler": cc,
           "flash_total": FLASH_TOTAL, "ram_total": RAM_TOTAL, "profiles": rows}
    pathlib.Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    pathlib.Path(a.out).write_text(json.dumps(res, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
