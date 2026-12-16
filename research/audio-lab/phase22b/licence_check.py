#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Phase 22B.8 (IR-22A-6): primary-source facts about c2fx's 3200 quantiser table. HOST, read-only.

Reads the pinned sources fetched by research/codec2/fetch.sh (git-ignored; nothing is copied into this repository):
  research/codec2/_work/c2fx    (c2fx 1.0.0, d0b42dc): src/tables/c2_3200_tab.c, NOTICE, LICENSE
  research/codec2/_work/codec2  (Codec 2, c7d739e):    src/codebook/dlsp1..10.txt, COPYING
and writes results/licence_check.json. This is an engineering record, not legal advice.
"""
import hashlib
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
W = ROOT / "research" / "codec2" / "_work"


def grid(j: int, i: int) -> int:
    """The whole table as a formula: 32 levels per LSP, 25 Hz apart, except LSPs 4-6 (j = 3..5) which go 25 Hz apart
    up to 200 Hz and 50 Hz apart above it."""
    if j in (3, 4, 5) and i >= 8:
        return 200 + 50 * (i - 7)
    return 25 * (i + 1)


def head(p: Path) -> str:
    try:
        return subprocess.run(["git", "-C", str(p), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    except OSError:
        return ""


def main() -> int:
    tab = W / "c2fx" / "src" / "tables" / "c2_3200_tab.c"
    src = tab.read_text()
    rows = [list(map(int, r.split(","))) for r in re.findall(r"\{\s*([\d,\s]+)\}", src)]
    cb = {}
    for k in range(1, 11):
        p = W / "codec2" / "src" / "codebook" / f"dlsp{k}.txt"
        v = list(map(int, p.read_text().split()))
        cb[k] = {"sha256": hashlib.sha256(p.read_bytes()).hexdigest(), "dims": v[:2], "values_equal_c2fx_row": v[2:] == rows[k - 1],
                 "has_copyright_text": "opyright" in p.read_text()}
    notice = (W / "c2fx" / "NOTICE").read_text()
    out = {
        "label": "HOST, read-only, primary sources at the pinned commits; not legal advice",
        "c2fx_commit": head(W / "c2fx"), "codec2_commit": head(W / "codec2"),
        "table_rows": len(rows), "table_values": sum(len(r) for r in rows),
        "table_equals_two_uniform_grids": all(rows[j][i] == grid(j, i) for j in range(10) for i in range(32)),
        "distinct_rows": len({tuple(r) for r in rows}),
        "codebook_files": cb,
        "c2fx_header_upstream_commit": (re.search(r"Commit:\s+([0-9a-f]{40})", src) or [None, None])[1],
        "c2fx_header_grant_line": (re.search(r"MIT grant[^\n]*", src) or [""])[0],
        "c2fx_notice_says_requested": "issues/81" in notice and "no answer yet" in notice,
        "codec2_copying_is_lgpl21": "LESSER GENERAL PUBLIC LICENSE" in (W / "codec2" / "COPYING").read_text()[:400],
    }
    res = Path(__file__).resolve().parent / "results" / "licence_check.json"
    res.write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps({k: v for k, v in out.items() if k != "codebook_files"}, indent=1))
    return 0 if out["table_equals_two_uniform_grids"] and all(c["values_equal_c2fx_row"] for c in cb.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
