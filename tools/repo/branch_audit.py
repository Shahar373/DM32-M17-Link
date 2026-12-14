#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Read-only branch audit (Phase 16.0).

Computes, for every remote branch, its head, merge base with a reference branch, ahead/behind counts, unique
commits (commits not reachable from any other audited branch), whether it is fully contained in the reference,
and an associated pull request (from a JSON file produced by `gh api .../pulls`, optional).

It never changes a ref. Usage:
    python tools/repo/branch_audit.py --reference origin/integration/phase-16 \
        --pulls pulls.json --json docs/development/repository/branch_audit.json
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys


def git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout.strip()


def git_ok(*args: str) -> bool:
    return subprocess.run(["git", *args], capture_output=True).returncode == 0


def remote_branches(remote: str) -> list[str]:
    out = git("for-each-ref", "--format=%(refname:short)", f"refs/remotes/{remote}/")
    return [b for b in out.splitlines() if b != f"{remote}/HEAD" and b != remote]


def audit(reference: str, remote: str, pulls: list[dict]) -> dict:
    branches = remote_branches(remote)
    rows = []
    for b in branches:
        head = git("rev-parse", b)
        mb = subprocess.run(["git", "merge-base", b, reference], capture_output=True, text=True).stdout.strip()
        behind, ahead = git("rev-list", "--left-right", "--count", f"{reference}...{b}").split()
        others = [o for o in branches if o != b and git("rev-parse", o) != head]
        uniq = git("rev-list", b, *[f"^{o}" for o in others]).splitlines() if others else []
        name = b[len(remote) + 1:]
        prs = [f"#{p['number']} ({p['state']}, base {p['base']['ref']})" for p in pulls if p["head"]["ref"] == name]
        rows.append({
            "branch": name,
            "head": head,
            "head_subject": git("log", "-1", "--format=%s", head),
            "head_date": git("log", "-1", "--format=%cI", head),
            "merge_base_with_reference": mb or None,
            "ahead_of_reference": int(ahead),
            "behind_reference": int(behind),
            "unique_commits": len(uniq),
            "contained_in_reference": git_ok("merge-base", "--is-ancestor", head, reference),
            "pull_requests": prs,
        })
    return {"reference": reference, "reference_head": git("rev-parse", reference), "branches": rows}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--reference", required=True)
    ap.add_argument("--remote", default="origin")
    ap.add_argument("--pulls", help="JSON list from the GitHub pulls API (optional)")
    ap.add_argument("--json", help="write the result here")
    a = ap.parse_args()
    pulls = json.load(open(a.pulls)) if a.pulls else []
    res = audit(a.reference, a.remote, pulls)
    text = json.dumps(res, indent=2)
    if a.json:
        with open(a.json, "w") as f:
            f.write(text + "\n")
    for r in res["branches"]:
        print(f"{r['branch']:42} {r['head'][:7]} mb={str(r['merge_base_with_reference'])[:7]:7} "
              f"+{r['ahead_of_reference']}/-{r['behind_reference']} uniq={r['unique_commits']} "
              f"contained={r['contained_in_reference']} {' '.join(r['pull_requests'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
