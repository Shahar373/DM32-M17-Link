#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Refined static stack analysis (Phase 16.1B). STATIC ANALYSIS only: informational, never a gate.

RadioFoundry's `make stack-check` (tools/stack_check.py) is the official, conservative check and stays the CI gate
(with firmware/stack_floors.json). It follows every edge of GCC's call graph, including
`xTaskResumeAll > xTaskIncrementTick > vApplicationTickHook`. In the pinned FreeRTOS kernel (V11.3.1, tasks.c) that
edge cannot run on a task stack: xTaskResumeAll calls xTaskIncrementTick only to unwind pended ticks, while
xPendedTicks is still non-zero, and xTaskIncrementTick calls the tick hook only when xPendedTicks == 0. The hook runs
from the tick interrupt, on the interrupt stack, which the official `irq` line already covers.

This tool runs the same checker, on the same build, with the same arguments, twice:
  official   unchanged;
  refined    the edge xTaskIncrementTick -> vApplicationTickHook removed for TASK roots (the `irq` root keeps
             the official figure, because the tick interrupt does call the hook).
It prints both per task, so a reader sees how much of a task's static worst case is that one infeasible path.
The tool checks that the kernel source still has the guard; if not, it refuses to refine.

  stack_refine.py --profile m17link-integration [--json out.json]

Needs firmware/_work (toolchain + pr tree) and a built profile (firmware/scripts/build_profiles.sh <profile>).
It BUILDS nothing, flashes nothing and opens no device.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import pathlib
import re
import shlex
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
WORK = ROOT / "firmware" / "_work"
TREE = WORK / "pr"
TC = str(WORK / "toolchain/opt/csky-elf/bin") + "/"
LINE = re.compile(r"^\s+(\S+)\s+(ok|OVER|\?)\s+stack\s+(\d+)\s+deepest\s+(\d+)\s+free\s+(-?\d+)\s+\((.*)\)")
GUARD = re.compile(r"if\(\s*xPendedTicks\s*==\s*\(\s*TickType_t\s*\)\s*0\s*\)\s*\{\s*vApplicationTickHook\(\)")
CUT = ("xTaskIncrementTick", "vApplicationTickHook")


def kernel_guard_present(tree: pathlib.Path) -> bool:
    src = (tree / "third_party/FreeRTOS-Kernel/tasks.c").read_text(errors="replace")
    return bool(GUARD.search(re.sub(r"\s+", " ", src).replace("( ", "(").replace(" )", ")")))


def checker_args(tree: pathlib.Path, profile: str) -> list[str]:
    v = subprocess.run([str(ROOT / "firmware/scripts/build_profiles.sh"), "--vars", profile], capture_output=True,
                       text=True, check=True).stdout.split()
    out = subprocess.run(["make", "-n", "-s", "BOARD=dm32", f"BUILD=build/m17link-{profile}", f"CSKY_GCC_DIR={TC}",
                          *v, "stack-check"], cwd=tree, capture_output=True, text=True).stdout
    for line in out.replace("\\\n", " ").splitlines():
        if "tools/stack_check.py" in line:
            words = shlex.split(line)
            return words[words.index("tools/stack_check.py") + 1:]
    raise SystemExit(f"stack_refine: no stack_check command for {profile} (is the profile built?)")


def run_checker(tree: pathlib.Path, argv: list[str], refine: bool) -> str:
    sys.path.insert(0, str(tree / "tools"))
    import importlib
    sc = importlib.import_module("stack_check")
    orig = sc.Analysis.calls

    def calls(self, title):
        for dst, loc in orig(self, title):
            if refine and sc.base_name(self.g.display(title)) == CUT[0] and sc.base_name(self.g.display(dst)) == CUT[1]:
                continue
            yield dst, loc
    sc.Analysis.calls = calls
    buf = io.StringIO()
    old = sys.argv
    sys.argv = ["stack_check.py", *argv, "--report-only"]
    import os
    cwd = os.getcwd()
    try:
        os.chdir(tree)
        with contextlib.redirect_stdout(buf):
            try:
                sc.main()
            except SystemExit:
                pass
    finally:
        os.chdir(cwd)
        sys.argv = old
        sc.Analysis.calls = orig
    return buf.getvalue()


def parse(text: str) -> dict:
    tasks, path, last = {}, {}, None
    for line in text.splitlines():
        m = LINE.match(line)
        if m:
            last = m.group(1)
            tasks[last] = {"stack": int(m.group(3)), "deepest": int(m.group(4)), "free": int(m.group(5))}
        elif last and line.startswith("      ") and " > " in line:
            path[last] = line.strip()
            last = None
    for t, p in path.items():
        tasks[t]["path"] = p
    return tasks


def analyse(profile: str, tree: pathlib.Path = TREE) -> dict:
    if not kernel_guard_present(tree):
        raise SystemExit("stack_refine: the kernel's tick hook guard is not where expected; refinement not valid")
    argv = checker_args(tree, profile)
    official = parse(run_checker(tree, argv, False))
    refined = parse(run_checker(tree, argv, True))
    rows = {}
    for t, o in official.items():
        r = refined.get(t, o) if t != "irq" else o
        rows[t] = {"stack": o["stack"], "official_free": o["free"], "refined_free": r["free"],
                   "official_path": o.get("path", ""), "refined_path": r.get("path", "")}
    return {"profile": profile, "kind": "STATIC ANALYSIS", "cut_edge": " -> ".join(CUT),
            "kernel": "FreeRTOS V11.3.1 (tick hook guarded by xPendedTicks == 0)", "tasks": rows}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--profile", action="append", required=True)
    ap.add_argument("--tree", default=str(TREE))
    ap.add_argument("--json")
    a = ap.parse_args()
    res = [analyse(p, pathlib.Path(a.tree)) for p in a.profile]
    for r in res:
        print(f"{r['profile']}: official / refined free bytes (refined = without {r['cut_edge']} on task stacks)")
        for t, v in r["tasks"].items():
            print(f"  {t:13} stack {v['stack']:5}  official {v['official_free']:5}  refined {v['refined_free']:5}")
    if a.json:
        pathlib.Path(a.json).write_text(json.dumps(res, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
