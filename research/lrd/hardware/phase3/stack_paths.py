# SPDX-License-Identifier: MIT
"""BUILD. How deep the LRD calls stand in the two tasks that make them, next to each task's own deepest path. Uses the prepared tree's tools/stack_check.py on a finished build.

  python stack_paths.py <tree of S2's trial> <variant> <csky-elf-objdump> [--json]"""
import argparse
import json
import sys
from pathlib import Path


def main():
    a = argparse.ArgumentParser()
    a.add_argument("tree")
    a.add_argument("variant")
    a.add_argument("objdump")
    a.add_argument("--json", action="store_true")
    a = a.parse_args()
    tree = Path(a.tree).resolve()
    sys.path.insert(0, str(tree / "tools"))
    sys.argv = sys.argv[:1]
    import os
    os.chdir(tree)
    import stack_check as sc
    build = f"build/{a.variant}"
    g = sc.Graph()
    assert g.load_dir(build), "no .ci files"
    t = sc.Table()
    t.load("tools/stack_check_edges.txt")
    files, headers = sc.compiled_sources(build, str(tree))
    m = sc.CModel(g, str(tree), files, headers)
    d = sc.Disasm.from_elf(a.objdump, str(next(Path(build).glob("*.elf"))), t.lib)
    an = sc.Analysis(g, m, t, sc.DEFAULT_LIB_BYTES, d)

    def titles(name):
        return [x for x in g.lookup(name) if g.defined(x)]

    def to(root, goal):
        """Deepest way from root to goal, goal's own depth included; no function twice"""
        best = {}

        def go(x, seen):
            if x == goal:
                return an.depth(goal)[0]
            if x in best:
                return best[x]
            v = max((go(y, seen | {x}) for y, _ in list(an.calls(x)) if y not in seen and goal in reach(y)), default=-10 ** 9)
            best[x] = v + an.frame(x)
            return best[x]
        memo = {}

        def reach(y):
            if y not in memo:
                memo[y] = an.reachable(y)
            return memo[y]
        return go(root, frozenset())

    out = {}
    for task, hooks in (("dmr_task", ("lrd_samples", "lrd_svc_samples", "lrd_block")), ("radio_task", ("lrd_trial_poll", "lrd_svc_poll", "lrd_svc_tx"))):
        root = titles(task)[0]
        out[task] = {"deepest": an.depth(root)[0], "lrd": {}}
        for h in hooks:
            for x in titles(h):
                if x in an.reachable(root):
                    out[task]["lrd"][h] = {"below": an.depth(x)[0], "whole_path": to(root, x), "path": [g.display(p) for p, _ in an.depth(x)[1]]}
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
