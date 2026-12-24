#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Flash, RAM and stack of the firmware profiles against a recorded baseline (FP3.1, owner: S7).

It REPORTS. The gates that fail a build stay where they are: the image size in tools/preflight, "every task fits" in RadioFoundry's stack-check,
the per-task floors in tools/fwmatrix/stack_gate.py. The 85 % lines are policy without a gate, so passing one is a warning here.

Everything read from a build is a STATIC ESTIMATE. A reading from a radio is RUNTIME evidence: it comes only from a file given with --runtime,
names its evidence category, source and image, and is printed in a table of its own. Neither ever fills a gap in the other.

  resource_report.py --evidence DIR --baseline tools/fp31/resource_baseline.json [--runtime FILE] [--md OUT.md] [--json OUT.json]
  resource_report.py --evidence DIR --commit SHA --make tools/fp31/resource_baseline.json

DIR has the firmware job's build-checks*.txt and stack-<profile>.txt (its artifact "firmware-evidence").
Exit: 0 reported (with or without warnings), 2 evidence missing or unreadable: a report without data must not look like a good one.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/fwmatrix"))
import stack_gate  # noqa: E402

LIMIT = 0.85
FLASH_REGION, RAM_REGION = 901_120, 211_456
WATCHED = ("m17link-fp3-base", "m17link-fp3-hd-lab", "m17link-fp3-full")          # a missing one is an error; others are reported if built
RUNTIME = ("OWNER-REPORTED HARDWARE", "INDEPENDENTLY HARDWARE VERIFIED")
HEAD = re.compile(r"^=== (\S+): make ")
SIZE = re.compile(r"^\s+(FLASH|RAM):\s+(\d+) B\s+(\d+) (KB|B)\s")


class Bad(Exception):
    pass


def sizes(text: str) -> dict:
    out, prof = {}, None
    for line in text.splitlines():
        if m := HEAD.match(line):
            prof = m.group(1)
        elif (m := SIZE.match(line)) and prof:
            used, region = int(m.group(2)), int(m.group(3)) * (1024 if m.group(4) == "KB" else 1)
            if region != {"FLASH": FLASH_REGION, "RAM": RAM_REGION}[m.group(1)]:
                raise Bad(f"{prof}: the {m.group(1)} region is {region} B, not the known one: the shares would be wrong")
            out.setdefault(prof, {})[m.group(1).lower()] = used
    return out


def collect(d: pathlib.Path) -> dict:
    prof = {}
    for f in sorted(d.glob("build-checks*.txt")):
        prof.update(sizes(f.read_text(encoding="utf-8", errors="replace")))
    for name, p in prof.items():
        f = d / f"stack-{name}.txt"
        if f.is_file():
            p["stack"] = stack_gate.parse(f.read_text(encoding="utf-8", errors="replace"))
    for name in WATCHED:
        p = prof.get(name, {})
        if gone := [k for k in ("flash", "ram", "stack") if not p.get(k)]:
            raise Bad(f"{name}: no {', '.join(gone)} in {d}")
    return prof


def compare(now: dict, base: dict, floors: dict) -> tuple[list[dict], list[str]]:
    rows, warn = [], []

    def add(p, what, value, was, limit, room):
        rows.append({"profile": p, "item": what, "now": value, "baseline": was, "change": None if was is None else value - was, "limit": limit, "room": room})
    for p in sorted(now):
        old = base.get(p, {})
        for what, region in (("flash", FLASH_REGION), ("ram", RAM_REGION)):
            v, line = now[p].get(what), int(region * LIMIT)
            if v is None:
                continue
            add(p, what, v, old.get(what), line, line - v)
            if v > line and (old.get(what) is None or v > old[what]):          # an old profile over the line that did not grow is no news
                warn.append(f"{p}: {what} {v:,} B is {v - line:,} B over the 85 % line (policy)")
        stack, was = now[p].get("stack", {}), old.get("stack", {})
        for t in sorted(stack):
            f = floors.get(p, {}).get(t)
            add(p, f"stack {t}", stack[t], was.get(t), f, None if f is None else stack[t] - f)
            if t in was and stack[t] < was[t]:
                warn.append(f"{p}: task {t} has {was[t] - stack[t]} B less free stack than the baseline ({stack[t]} B, floor {f} B)")
        warn += [f"{p}: task {t} is in the baseline and not in this build" for t in sorted(set(was) - set(stack)) if stack]
    warn += [f"{p}: in the baseline and not built here" for p in sorted(set(base) - set(now))]
    return rows, warn


def runtime(path: pathlib.Path) -> dict:
    r = json.loads(path.read_text(encoding="utf-8"))
    if r.get("category") not in RUNTIME:
        raise Bad(f"{path.name}: category must be one of {', '.join(RUNTIME)}")
    if gone := [k for k in ("source", "date", "image_sha256", "stack_free") if not r.get(k)]:
        raise Bad(f"{path.name}: no {', '.join(gone)}")
    return r


def markdown(rows: list[dict], warn: list[str], commit: str, run: dict | None, everything: bool) -> str:
    def n(v, sign=False):
        return "–" if v is None else f"{v:+,}" if sign else f"{v:,}"
    out = ["## Firmware resources", "", f"Baseline: `{commit}`. Report only; the gates are separate.", "",
           "### Static estimates (BUILD VERIFIED: linker output and static stack analysis, no radio)", "",
           "Flash and RAM: bytes used, limit is the 85 % line. Stack: bytes free, limit is the floor.", "",
           "| Profile | Item | Now | Change | Limit | Room |", "|---|---|---:|---:|---:|---:|"]
    out += [f"| {r['profile']} | {r['item']} | {n(r['now'])} | {n(r['change'], True)} | {n(r['limit'])} | {n(r['room'])} |"
            for r in rows if everything or r["profile"] in WATCHED or r["change"]]
    out += ["", "### Runtime evidence", ""]
    if run is None:
        out += ["**None in this run.** CI has no radio: stack high-water marks, heap and timing are NOT TESTED here."]
    else:
        out += [f"{run['category']}, {run['date']}, image `{run['image_sha256'][:12]}`: {run['source']}", "", "| Task | Free (measured) |", "|---|---:|"]
        out += [f"| {t} | {v:,} |" for t, v in sorted(run["stack_free"].items())]
    out += ["", "### Warnings", ""] + ([f"- {w}" for w in warn] or ["None."])
    return "\n".join(out) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--evidence", type=pathlib.Path, required=True)
    ap.add_argument("--baseline", type=pathlib.Path)
    ap.add_argument("--make", type=pathlib.Path)
    ap.add_argument("--commit")
    ap.add_argument("--floors", type=pathlib.Path, default=ROOT / "firmware/stack_floors.json")
    ap.add_argument("--runtime", type=pathlib.Path)
    ap.add_argument("--md", type=pathlib.Path)
    ap.add_argument("--json", type=pathlib.Path)
    ap.add_argument("--all", action="store_true", help="also the profiles that did not change")
    a = ap.parse_args(argv)
    if bool(a.make) == bool(a.baseline) or a.make and not re.fullmatch(r"[0-9a-f]{40}", a.commit or ""):
        ap.error("either --baseline, or --make with --commit and a full SHA")
    try:
        now = collect(a.evidence)
        if a.make:
            a.make.write_text(json.dumps({"commit": a.commit, "kind": "static", "profiles": now}, indent=1, sort_keys=True) + "\n", encoding="utf-8")
            print(f"{len(now)} profiles written to {a.make}")
            return 0
        base = json.loads(a.baseline.read_text(encoding="utf-8"))
        run = runtime(a.runtime) if a.runtime else None
        rows, warn = compare(now, base["profiles"], json.loads(a.floors.read_text(encoding="utf-8"))["floors"])
    except (Bad, OSError, KeyError, json.JSONDecodeError) as e:
        print(f"::error::resource report: {e}")
        return 2
    text = markdown(rows, warn, base["commit"], run, a.all)
    if a.md:
        with a.md.open("a", encoding="utf-8") as f:
            f.write(text)
    if a.json:
        a.json.write_text(json.dumps({"baseline": base["commit"], "static": rows, "runtime": run, "warnings": warn}, indent=1) + "\n", encoding="utf-8")
    print(text)
    for w in warn:
        print(f"::warning::{w}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
