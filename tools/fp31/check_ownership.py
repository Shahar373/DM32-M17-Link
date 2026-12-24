#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Who owns a path in FP3.1 (docs/fp31/ownership.json), and does a session branch stay inside its own paths.

    python tools/fp31/check_ownership.py --session S2 --base <coordination commit>
    python tools/fp31/check_ownership.py --who firmware/profiles.md
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RULES = ROOT / "docs" / "fp31" / "ownership.json"


def pattern(glob):
    """``**/`` any directories (also none), ``**`` anything, ``*`` anything but a slash."""
    parts = re.split(r"(\*\*/|\*\*|\*)", glob)
    rx = {"**/": "(?:.*/)?", "**": ".*", "*": "[^/]*"}
    return re.compile("".join(rx.get(p, re.escape(p)) for p in parts) + r"\Z")


def load(path=RULES):
    data = json.loads(path.read_text(encoding="utf-8"))
    return data, [(r["owner"], pattern(r["glob"])) for r in data["rules"]]


def owner(path, rules):
    return next((who for who, rx in rules if rx.match(path)), None)


def git(*args):
    return subprocess.run(["git", "-C", str(ROOT), *args], check=True, capture_output=True, text=True).stdout.splitlines()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--session", help="S1..S7")
    ap.add_argument("--base", help="the coordination commit the branch started from")
    ap.add_argument("--who", nargs="+", help="print the owner of these paths")
    a = ap.parse_args(argv)
    data, rules = load()
    if a.who:
        for p in a.who:
            print(f"{owner(p, rules)}  {p}")
        return 0
    if a.session not in data["sessions"] or not a.base:
        ap.error("--session and --base, or --who")
    # --no-renames: a moved file counts at its old path too
    changed = git("diff", "--name-only", "--no-renames", f"{a.base}...HEAD")
    outside = [(owner(p, rules), p) for p in changed if owner(p, rules) != a.session]
    for who, p in outside:
        print(f"not owned by {a.session}: {p} (owner {who})")
    print(f"{len(changed)} changed, {len(outside)} outside {a.session}")
    return 1 if outside else 0


if __name__ == "__main__":
    sys.exit(main())
