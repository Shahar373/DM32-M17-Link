#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Fail if two tracked paths differ only in letter case (Phase 25.1).

Windows and macOS file systems are case-insensitive by default: a checkout of a tree that holds, for example, both
``ANALYZE_BACKUP.bat`` and ``analyze_backup.bat`` keeps only one of them, silently. Every tracked file and every
directory on its path is compared after Unicode case folding.

    python tools/repo/check_case_collisions.py            # the git index of this repository
    python tools/repo/check_case_collisions.py --paths a B A   # explicit list (tests)
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import unicodedata
from collections import defaultdict


def collisions(paths: list[str]) -> list[list[str]]:
    seen: dict[str, set[str]] = defaultdict(set)
    for p in paths:
        parts = p.split("/")
        for i in range(1, len(parts) + 1):
            sub = "/".join(parts[:i])
            seen[unicodedata.normalize("NFC", sub).casefold()].add(sub)
    return sorted(sorted(v) for v in seen.values() if len(v) > 1)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--paths", nargs="*")
    a = ap.parse_args()
    paths = a.paths if a.paths is not None else subprocess.run(
        ["git", "ls-files", "-z"], capture_output=True, check=True).stdout.decode("utf-8").split("\0")
    paths = [p for p in paths if p]
    bad = collisions(paths)
    for group in bad:
        print("case collision: " + "  <->  ".join(group))
    print(f"{len(paths)} paths checked, {len(bad)} case-insensitive collision(s)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
