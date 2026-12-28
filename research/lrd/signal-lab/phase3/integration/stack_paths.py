# SPDX-License-Identifier: MIT
"""Where on the stacks the prototype stands: the firmware tree's own tools/stack_check.py, asked for more than its one line a task. BUILD evidence, static; nothing ran.

  python3 stack_paths.py --trial <out of trial.py> [variant ...]        -> results/stack_paths.csv and results/stack/<variant>.paths.txt
For each variant (its image must have been built by trial.py): the deepest chain of the modem's and of the radio's task, frame by frame; what each function called by
hrc7000_air_poll needs below it; and the deepest chain that passes through the prototype."""
import argparse
import contextlib
import csv
import importlib.util
import io
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

P3 = Path(__file__).resolve().parents[1]
FLOOR = 676                                             # the project's own line for the modem's task, bytes that must stay free beside the 128 of the tool


def analysis(tree, log):
    """The tool's own objects for one built tree, with the arguments the tree's Makefile gives it"""
    make = []
    for w in log.read_text().split("\n")[0].split(" "):                    # as trial.py wrote it: the macros of LRD_DEFS are one word for make
        if w[:3] == "'-D":
            make[-1] += " " + w
        else:
            make.append(w)
    r = subprocess.run([*make, "-n", "stack-check"], cwd=tree, capture_output=True, text=True).stdout.replace("\\\n", " ")
    line = next(x for x in r.split("\n") if "stack_check.py --build" in x)
    spec = importlib.util.spec_from_file_location("stack_check", tree / "tools/stack_check.py")
    k = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(k)
    keep, A = {}, k.Analysis

    class Analysis(A):
        def __init__(self, *a):
            A.__init__(self, *a)
            keep["an"] = self
    k.Analysis = Analysis
    tasks = k.find_tasks
    k.find_tasks = lambda *a: keep.setdefault("tasks", tasks(*a))
    argv, here = sys.argv, os.getcwd()
    sys.argv, text = shlex.split(line.strip().lstrip("@"))[1:], io.StringIO()
    os.chdir(tree)
    try:
        with contextlib.redirect_stdout(text):
            k.main()
    finally:
        sys.argv = argv
        os.chdir(here)
    keep["over"] = int(re.search(r"port overhead (\d+)", text.getvalue())[1])
    keep["margin"] = int(re.search(r"margin (\d+)", text.getvalue())[1])
    return keep


def through(an, root, want):
    """Deepest chain from root that passes a function whose name `want` accepts: (bytes, path)"""
    memo, on = {}, set()

    def go(t):
        if t in memo:
            return memo[t]
        if want(an.g.display(t)):
            d, p = an.depth(t)
            memo[t] = d, [x for x, _ in p]
            return memo[t]
        on.add(t)
        best = None
        for c, _ in list(an.calls(t)):
            if c in on:
                continue
            q = go(c)
            if q and (best is None or q[0] > best[0]):
                best = q
        on.discard(t)
        memo[t] = best and (best[0] + an.frame(t), [t] + best[1])
        return memo[t]
    return go(root)


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--trial", required=True)
    a.add_argument("variants", nargs="*")
    a = a.parse_args()
    sys.setrecursionlimit(20000)
    rows = []
    (P3 / "results/stack").mkdir(exist_ok=True, parents=True)
    for v in a.variants or ["none", "k9-shared"]:
        k = analysis(Path(a.trial).resolve() / v, Path(a.trial).resolve() / f"{v}.log")
        an, out = k["an"], []
        name, frame = an.g.display, an.frame

        def chain(title, path, limit):
            total = 0
            out.append(title)
            for t in path:
                total += frame(t)
                out.append(f"  {frame(t):5d} {total:6d}  {name(t)}")
            free = limit - total - k["over"] - k["margin"]
            out.append(f"  deepest {total}, port {k['over']}, margin {k['margin']}, stack {limit}: free {free}\n")
            return total, free
        for title, task, limit, _, _ in k["tasks"]:
            if task not in ("dmr", "radio"):
                continue
            d, p = an.depth(title)
            deep, free = chain(f"{task}: the deepest chain (bytes of the frame, sum, function)", [t for t, _ in p], limit)
            rows.append(dict(variant=v, task=task, chain="deepest of the task", bytes=deep, free=free, above_floor=free - FLOOR if task == "dmr" else "", path=" > ".join(name(t) for t, _ in p)))
            q = through(an, title, lambda n: n.startswith("lrd_"))
            if q:
                deep2, free2 = chain(f"{task}: the deepest chain through the prototype", q[1], limit)
                assert deep2 == q[0]
                rows.append(dict(variant=v, task=task, chain="deepest through LRD", bytes=deep2, free=free2, above_floor=free2 - FLOOR if task == "dmr" else "", path=" > ".join(map(name, q[1]))))
            if task == "dmr":
                poll = next(t for t in an.reachable(title) if name(t) == "hrc7000_air_poll")
                out.append("called by hrc7000_air_poll: bytes needed below it")
                for c in sorted({c for c, _ in an.calls(poll)}, key=lambda c: (-an.depth(c)[0], name(c))):
                    out.append(f"  {an.depth(c)[0]:5d}  {name(c)}")
                out.append("")
        (P3 / f"results/stack/{v}.paths.txt").write_text("\n".join(out))
        print(v, *(f"{r['task']} {r['chain']}: {r['bytes']} (free {r['free']})" for r in rows if r["variant"] == v), sep="\n  ")
    with open(P3 / "results/stack_paths.csv", "w", newline="") as f:
        w = csv.DictWriter(f, rows[0])
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    main()
