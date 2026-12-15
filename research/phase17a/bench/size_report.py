#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Phase 17A research: size and static-stack evidence for the ck803s partial links made by `build.sh csky`.

BUILD-SIZE EVIDENCE ONLY (cross-compiled, never run on the radio). For each variant:
- text / rodata / data / bss of the --gc-sections partial link (only what p17a_init/p17a_ctr/p17a_wipe reach);
- the undefined symbols left (libc memcpy/memset/memmove, which every firmware image already links);
- the static context object size (`ctx`, holding the expanded key);
- static stack from GCC -fstack-usage: the largest single frame and the sum over every retained function
  (a conservative upper bound for the deepest call chain, not a measured high-water mark).
"""
import csv
import re
import subprocess
import sys
from pathlib import Path

bin_dir = Path(sys.argv[1])
work = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).with_name("_work") / "csky"
out_csv = Path(sys.argv[3]) if len(sys.argv) > 3 else Path(__file__).with_name("results") / "csky_size.csv"


def tool(name, *args):
    return subprocess.run([str(bin_dir / f"csky-elf-{name}"), *args], capture_output=True, text=True, check=True).stdout


rows = []
for obj in sorted(work.glob("*.o")):
    v = obj.stem
    sec = {"text": 0, "rodata": 0, "data": 0, "bss": 0}
    for line in tool("size", "-A", str(obj)).splitlines():
        m = re.match(r"^(\.\S+)\s+(\d+)\s+\d+", line)
        if not m:
            continue
        name, size = m.group(1), int(m.group(2))
        for k in sec:
            if name == f".{k}" or name.startswith(f".{k}."):
                sec[k] += size
    undef = sorted({l.split()[-1] for l in tool("nm", "-u", str(obj)).splitlines() if l.strip()})
    ctx = 0
    funcs = set()
    for l in tool("nm", "-S", "--size-sort", str(obj)).splitlines():
        p = l.split()
        if len(p) == 4:
            if p[3] == "ctx":
                ctx = int(p[1], 16)
            if p[2] in "tT":
                funcs.add(p[3])
    su = {}
    for f in (work / f"{v}.d").glob("*.su"):
        for l in f.read_text().splitlines():
            p = l.split("\t")
            fn = p[0].rsplit(":", 1)[-1]
            su[fn] = max(su.get(fn, 0), int(p[1]))
    kept = {f: su[f] for f in funcs if f in su}
    rows.append({
        "variant": v, "text": sec["text"], "rodata": sec["rodata"], "data": sec["data"], "bss": sec["bss"],
        "flash_total": sec["text"] + sec["rodata"] + sec["data"], "ram_static": sec["data"] + sec["bss"],
        "ctx_bytes": ctx, "functions": len(funcs), "stack_max_frame": max(kept.values(), default=0),
        "stack_sum_upper_bound": sum(kept.values()), "undefined": " ".join(undef),
    })

out_csv.parent.mkdir(parents=True, exist_ok=True)
with out_csv.open("w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)
for r in rows:
    print(f"{r['variant']:18s} text={r['text']:6d} rodata={r['rodata']:6d} data={r['data']:4d} bss={r['bss']:6d} "
          f"flash={r['flash_total']:6d} ram={r['ram_static']:6d} ctx={r['ctx_bytes']:6d} "
          f"stack_max={r['stack_max_frame']:4d} stack_sum={r['stack_sum_upper_bound']:5d} undef={r['undefined']}")
print(f"csky-elf-gcc: {tool('gcc', '--version').splitlines()[0]}")
