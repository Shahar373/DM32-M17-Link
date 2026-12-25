#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""A tree of several FP3.1 commits together, for a test before any of them is merged (docs/fp31/VALIDATION.md).

    composite.py make REQUEST.json DIR       a detached worktree: `base`, then each of `merge` with --no-ff; S7's tests on top
    composite.py request BASE SHA [SHA…]     the push command for a temporary branch that runs it in CI

Every commit is named by its full SHA and must be on an FP3.1 branch. A conflict ends it: nothing is resolved here. Nothing is pushed."""
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BRANCH = re.compile(r"\s*origin/(integration/field-preview-3\.1|(feature|research)/fp31-[\w-]+)")
WHO = {"GIT_AUTHOR_NAME": "composite", "GIT_AUTHOR_EMAIL": "composite@invalid", "GIT_COMMITTER_NAME": "composite", "GIT_COMMITTER_EMAIL": "composite@invalid"}


def git(*a, cwd=ROOT, data=None, env=None):
    r = subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True, input=data, env=dict(os.environ, **WHO, **(env or {})))
    if r.returncode:
        sys.exit(f"git {' '.join(a)}: {r.stdout}{r.stderr}")
    return r.stdout.strip()


def load(path):
    q = json.loads(Path(path).read_text(encoding="utf-8"))
    if set(q) != {"schema", "base", "merge"} or q["schema"] != "fp31.composite":
        sys.exit("not an fp31.composite request")
    for sha in [q["base"], *q["merge"]]:
        if not re.fullmatch(r"[0-9a-f]{40}", sha):
            sys.exit(f"not a full SHA: {sha}")
        if not any(BRANCH.fullmatch(x) for x in git("branch", "-r", "--contains", sha).splitlines()):
            sys.exit(f"{sha} is on no FP3.1 branch")
    return q


def make(path, folder):
    q = load(path)
    git("worktree", "add", "--detach", folder, q["base"])
    for sha in q["merge"]:
        git("merge", "--no-ff", "--no-edit", sha, cwd=folder)
        git("merge-base", "--is-ancestor", sha, "HEAD", cwd=folder)
    # S7's own tests and contracts from this checkout: they may be newer than the base
    git("checkout", git("rev-parse", "HEAD"), "--", "tests/fp31_integration", "docs/fp31/examples", "docs/fp31/UPDATE_ARCHITECTURE.md", cwd=folder)
    print(json.dumps({"base": q["base"], "merged": q["merge"], "tree": git("rev-parse", "HEAD^{tree}", cwd=folder)}, indent=1))


def request(base, *merge):
    if git("status", "--porcelain", "--", ".github", "tools", "tests"):
        sys.exit("commit the tests first")
    body = json.dumps({"schema": "fp31.composite", "base": base, "merge": list(merge)}, indent=1)
    blob = git("hash-object", "-w", "--stdin", data=body)
    tree = git("ls-tree", "HEAD") + f"\n100644 blob {blob}\t.fp31-composite.json"
    c = git("commit-tree", git("mktree", data=tree + "\n"), "-p", "HEAD", "-m", f"Composite test: {base[:8]} with {', '.join(m[:8] for m in merge)} (temporary, never merged)")
    print(f"git push origin {c}:refs/heads/validation/composite-{time.strftime('%m%d%H%M%S', time.gmtime())}")


if __name__ == "__main__":
    cmds = {"make": make, "request": request}
    if len(sys.argv) < 4 or sys.argv[1] not in cmds:
        sys.exit(__doc__)
    cmds[sys.argv[1]](*sys.argv[2:])
