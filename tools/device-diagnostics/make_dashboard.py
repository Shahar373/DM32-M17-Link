#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Writes the SYNTHETIC examples into dashboard.html (between EXAMPLES:BEGIN and EXAMPLES:END), from the fixtures.
--check: exit 1 if the dashboard's examples are not what the fixtures give (the host tests run this)."""
from __future__ import annotations

import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import devdiag  # noqa: E402

BLOCK = re.compile(r'(<script type="application/json" id="examples">)(.*?)(</script>)', re.S)


def examples() -> dict:
    ex = {}
    for n in devdiag.scenarios():
        ex[n] = devdiag.parse_text((devdiag.FIXTURES / f"{n}.txt").read_text(encoding="utf-8"), kind="SYNTHETIC",
                                   source=f"demo:{n}", label=n, collected="2026-01-01T00:00:00Z")
    if "healthy_before" in ex and "healthy_after" in ex:
        c = devdiag.compare(ex["healthy_before"], ex["healthy_after"])
        c["compared_utc"] = "2026-01-01T00:00:00Z"
        ex["compare_healthy"] = c
    return ex


def render(page: str) -> str:
    blob = json.dumps(examples(), ensure_ascii=False, separators=(",", ":"), sort_keys=True).replace("<", "\\u003c")
    if not BLOCK.search(page):
        raise SystemExit("dashboard.html has no examples block")
    return BLOCK.sub(lambda m: m.group(1) + blob + m.group(3), page, count=1)


def main() -> int:
    page = devdiag.DASHBOARD.read_text(encoding="utf-8")
    new = render(page)
    if "--check" in sys.argv:
        ok = new == page
        print("dashboard examples " + ("up to date" if ok else "OUT OF DATE: run make_dashboard.py"))
        return 0 if ok else 1
    devdiag.DASHBOARD.write_text(new, encoding="utf-8")
    print(f"wrote {devdiag.DASHBOARD}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
