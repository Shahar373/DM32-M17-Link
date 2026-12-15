#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Fail when a folder that CI is about to upload holds a firmware image or any other binary (Phase 16.2, K7).

The repository is public, so a workflow artifact is distribution. Folders uploaded from the firmware and release
jobs must carry text evidence only: reports, JSON, link maps, checksums. Refused: firmware and archive extensions,
and any file with a NUL byte in its first 64 KiB (the usual test for "not text").

  python tools/repo/check_no_binaries.py DIR [DIR ...]
"""
from __future__ import annotations

import os
import sys

REFUSED_EXT = {".bin", ".elf", ".hex", ".img", ".dfu", ".uf2", ".axf", ".srec", ".zip", ".7z", ".gz", ".tar", ".xz",
               ".o", ".a", ".so", ".dll", ".exe"}


def problems(root: str) -> list[str]:
    out = []
    for d, _, names in os.walk(root):
        for n in names:
            p = os.path.join(d, n)
            rel = os.path.relpath(p, root)
            if os.path.splitext(n)[1].lower() in REFUSED_EXT:
                out.append(f"{rel}: binary or archive extension")
                continue
            with open(p, "rb") as f:
                if b"\0" in f.read(65536):
                    out.append(f"{rel}: binary content (NUL byte)")
    return out


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    bad = [f"{r}/{x}" for r in argv for x in problems(r)]
    for b in bad:
        print(f"REFUSED {b}")
    if not bad:
        print(f"ok: no binaries in {', '.join(argv)}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
