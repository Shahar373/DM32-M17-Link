#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Build and run the messenger persistence simulator (Phase 18B.4) with whatever C compiler is installed.

SIMULATION ONLY. The simulator runs on synthetic flash in RAM. It opens no serial port, touches no radio and transmits
nothing. It compiles the Phase 19A messenger sources from firmware/apps read-only (nothing there is changed).

    python run_messenger_demo.py [--out FOLDER] [--kib N] [--seed S] [--quick] [--cc COMPILER] [--build-only]

Compilers tried in order: $CC, gcc, clang, cc, x86_64-w64-mingw32-gcc, cl (MSVC, untested). On Windows the easiest is
w64devkit or MSYS2 (gcc); see docs/phase18b/MESSENGER_INTEGRATION.md.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
LIB = ROOT / "research" / "storage" / "lib"
INTEG = ROOT / "research" / "storage" / "integration"
APPS = ROOT / "firmware" / "apps"

STORE_SRC = [LIB / "m17s.c", LIB / "m17s_model.c", LIB / "m17s_sim.c", INTEG / "m17a.c", INTEG / "m17p_conv_store.c",
             INTEG / "msgr_sim.c"]
FW_SRC = [APPS / n for n in ("m17l_conv.c", "m17l_vd.c", "m17l_msgr.c", "m17l_quick.c", "m17l_qsync.c", "m17l_lq.c",
                             "m17l_store.c", "m17l_log.c", "m17l_lt.c", "m17l_scope.c", "m17l_apps.c")]


def find_cc(requested: str | None) -> str | None:
    cands = [requested] if requested else [os.environ.get("CC"), "gcc", "clang", "cc", "x86_64-w64-mingw32-gcc", "cl"]
    for c in cands:
        if c and shutil.which(c):
            return c
    return None


def build(cc: str, exe: Path) -> subprocess.CompletedProcess:
    missing = [str(p) for p in STORE_SRC + FW_SRC if not p.is_file()]
    if missing:
        raise SystemExit("missing source files (is this a full checkout?):\n  " + "\n  ".join(missing))
    srcs = [str(p) for p in STORE_SRC + FW_SRC]
    if Path(cc).stem.lower() == "cl":
        cmd = [cc, "/nologo", "/std:c11", "/O2", f"/I{LIB}", f"/I{INTEG}", f"/I{APPS}", "/DM17S_MAX_SECTORS=1024",
               *srcs, f"/Fe:{exe}"]
    else:
        cmd = [cc, "-std=c11", "-O2", f"-I{LIB}", f"-I{INTEG}", f"-I{APPS}", "-DM17S_MAX_SECTORS=1024", *srcs,
               "-o", str(exe)]
    return subprocess.run(cmd, capture_output=True, text=True, cwd=str(exe.parent))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=str(ROOT / "build" / "storage-demo"), help="output folder (default build/storage-demo)")
    ap.add_argument("--kib", type=int, default=128, help="synthetic area size in KiB (32..4096)")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--quick", action="store_true", help="cut at every 7th flash operation instead of every one")
    ap.add_argument("--cc", help="C compiler to use")
    ap.add_argument("--build-only", action="store_true")
    a = ap.parse_args(argv)

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    cc = find_cc(a.cc)
    if not cc:
        print("No C compiler found. Install one of: gcc (w64devkit or MSYS2 on Windows), clang, or Visual Studio "
              "Build Tools, then run again.\nלא נמצא מהדר C. התקינו gcc (למשל w64devkit) והריצו שוב.", file=sys.stderr)
        return 3
    exe = out / ("msgr_sim.exe" if os.name == "nt" or "mingw" in cc else "msgr_sim")
    print(f"[build] {cc} -> {exe}")
    b = build(cc, exe)
    if b.returncode != 0:
        print(b.stdout + b.stderr, file=sys.stderr)
        print("[build] failed", file=sys.stderr)
        return 4
    if a.build_only:
        return 0
    if not os.access(exe, os.X_OK) and os.name != "nt":
        print(f"[run] {exe} cannot run on this system (cross-compiled?)", file=sys.stderr)
        return 5
    js = out / "msgr_sim.json"
    cmd = [str(exe), "--kib", str(a.kib), "--seed", str(a.seed), "--json", str(js)] + (["--quick"] if a.quick else [])
    print("[run] " + " ".join(cmd))
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    (out / "msgr_sim.txt").write_text(r.stdout + r.stderr, encoding="utf-8")
    sys.stdout.write(r.stdout)
    sys.stderr.write(r.stderr)
    try:
        d = json.loads(js.read_text(encoding="utf-8"))
        print(f"\n[summary] {'PASS' if d['pass'] else 'FAIL'}: {d['checks_passed']} checks passed, "
              f"{d['checks_failed']} failed; results in {out}")
    except (OSError, ValueError, KeyError):
        print("[summary] no JSON result", file=sys.stderr)
    return r.returncode


if __name__ == "__main__":
    sys.exit(main())
