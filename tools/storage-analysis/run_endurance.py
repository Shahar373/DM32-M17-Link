#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Phase 25.1: standalone launcher for the FULL Phase 18B storage endurance campaign (SIMULATION).

The campaign runs the application contract m17a on a SYNTHETIC NOR flash held in RAM (research/storage/lib/m17s_sim.c).
It never opens a device, never touches a radio's flash, needs no network after the build, and writes only into the
output folder. It is ONE continuous, deterministic run (seed fixed): several shorter runs are NOT equivalent to it and
this launcher never combines them.

    python tools/storage-analysis/run_endurance.py                     # the documented 500k campaign (ENDURANCE.md §4)
    python tools/storage-analysis/run_endurance.py --ops 20000         # a shorter run (reported as such, not the campaign)
    Linux/macOS: tools/storage-analysis/run_endurance.sh   Windows: tools\\storage-analysis\\RUN_ENDURANCE.bat

Prerequisites: Python 3.9+, CMake 3.16+, and a C compiler: GCC or Clang (Linux, macOS, WSL) or MinGW-w64 GCC on
Windows (in PATH; MSVC is NOT VERIFIED). About 100 MB of RAM.

Output (default build/storage-endurance/<timestamp>/): endurance.log (all output, timestamped), progress lines with an
estimated finish time on the console, endurance.json (the campaign's own result, schema m17b-endurance/1) and
summary.json (command, build, host, duration, PASS/FAIL/INCOMPLETE).

PASS criteria are the campaign's own (docs/phase18b/ENDURANCE.md §1): no lost, phantom or mismatched record, no
favorite lost, no retention out of order, no error other than not-found/quota, no simulator rule violation, and the
process ends with "endurance: PASS". An interrupted run (Ctrl+C, time limit, crash) is reported INCOMPLETE, never PASS.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import pathlib
import platform
import re
import shutil
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
CAMPAIGN = dict(ops=500_000, restarts=2_000, cuts=2_000, kib=64, seed=1)   # ENDURANCE.md §4


def build(bdir: pathlib.Path) -> pathlib.Path:
    gen = []
    if os.name == "nt" and shutil.which("gcc") and not shutil.which("cl"):
        gen = ["-G", "MinGW Makefiles"]
    subprocess.run(["cmake", "-S", str(ROOT / "research/storage"), "-B", str(bdir), "-DCMAKE_BUILD_TYPE=Release", *gen],
                   check=True)
    subprocess.run(["cmake", "--build", str(bdir), "--target", "m17b_campaign", "-j"], check=True)
    for cand in (bdir / "m17b_campaign", bdir / "m17b_campaign.exe", bdir / "Release" / "m17b_campaign.exe"):
        if cand.exists():
            return cand
    sys.exit("m17b_campaign was not built")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for k, v in CAMPAIGN.items():
        ap.add_argument(f"--{k}", type=int, default=v)
    ap.add_argument("--progress", type=int, default=10_000, help="a progress line every N operations")
    ap.add_argument("--out", help="output folder")
    ap.add_argument("--build-dir", default=str(ROOT / "build" / "storage-endurance-release"))
    a = ap.parse_args()
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    out = pathlib.Path(a.out or ROOT / "build" / "storage-endurance" / stamp)
    out.mkdir(parents=True, exist_ok=True)
    exe = build(pathlib.Path(a.build_dir))
    full = all(getattr(a, k) == v for k, v in CAMPAIGN.items())
    cmd = [str(exe), "endurance", "--ops", str(a.ops), "--restarts", str(a.restarts), "--cuts", str(a.cuts),
           "--kib", str(a.kib), "--seed", str(a.seed), "--progress", str(a.progress), "--json", str(out / "endurance.json")]
    print("command:", " ".join(cmd))
    print("this is", "THE FULL CAMPAIGN (500k)" if full else "a SHORTER run: it does not replace the full campaign")
    print("expected runtime: roughly 3-4 ms per operation on a current PC with the Phase 25.1 harness "
          f"(~{a.ops * 3.5 / 60_000:.0f} min for {a.ops} ops); the first progress line refines it")
    t0 = time.time()
    result, rc, last = "INCOMPLETE", None, ""
    prog = re.compile(r"\.\.\. (\d+) ops")
    try:
        with open(out / "endurance.log", "w", encoding="utf-8") as log:
            p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
            for line in p.stdout:
                now = time.time() - t0
                log.write(f"[{now:9.1f}s] {line}")
                log.flush()
                m = prog.search(line)
                if m and int(m.group(1)) > 0:
                    done = int(m.group(1))
                    eta = now / done * (a.ops - done)
                    print(f"[{now / 60:6.1f} min] {done}/{a.ops} ops ({100 * done / a.ops:.1f} %), "
                          f"about {eta / 60:.0f} min left", flush=True)
                elif "FAIL" in line or line.startswith("endurance"):
                    print(line.rstrip(), flush=True)
                last = line.strip() or last
            rc = p.wait()
        if rc == 0 and "endurance: PASS" in (out / "endurance.log").read_text(encoding="utf-8"):
            result = "PASS"
        elif rc is not None and "endurance: FAIL" in (out / "endurance.log").read_text(encoding="utf-8"):
            result = "FAIL"
    except KeyboardInterrupt:
        print("interrupted: the run is INCOMPLETE (neither passed nor failed)")
    summary = {"schema": "m17link-endurance-summary/1", "label": "SIMULATION (synthetic NOR flash in RAM)",
               "result": result, "full_campaign": full, "params": {k: getattr(a, k) for k in CAMPAIGN},
               "command": cmd, "exit_code": rc, "seconds": round(time.time() - t0, 1), "last_line": last,
               "host": {"system": platform.system(), "machine": platform.machine(), "python": platform.python_version()},
               "commit": subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True,
                                        text=True).stdout.strip() or "unknown"}
    (out / "summary.json").write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
    print(f"result: {result} ({'full campaign' if full else 'shorter run'}); output in {out}")
    return {"PASS": 0, "FAIL": 1}.get(result, 3)


if __name__ == "__main__":
    sys.exit(main())
