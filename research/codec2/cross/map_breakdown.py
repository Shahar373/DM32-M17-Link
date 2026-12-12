#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Phase 5A research: per-object / per-library .text+.rodata+.data+.bss from a GNU ld map (after --gc-sections).
import re, sys, collections
def parse(path):
    sizes = collections.Counter()
    sec = None
    lines = open(path, errors="replace").read().split("Linker script and memory map", 1)[1].splitlines()
    pend = None
    for ln in lines:
        m = re.match(r'^ (\.(?:text|rodata|data|bss|sdata|sbss)[^\s]*)\s*$', ln)
        if m: pend = m.group(1); continue
        m = re.match(r'^ (\.(?:text|rodata|data|bss|sdata|sbss)[^\s]*)?\s+0x[0-9a-f]+\s+0x([0-9a-f]+)\s+(\S+)', ln)
        if m:
            name = m.group(1) or pend; pend = None
            if not name: continue
            n = int(m.group(2), 16); src = m.group(3)
            kind = "bss" if "bss" in name else ("text" if name.startswith(".text") or name.startswith(".rodata") else "data")
            lib = re.search(r'lib(\w+)\.a\(', src)
            key = ("lib" + lib.group(1)) if lib else src.rsplit("/", 1)[-1]
            sizes[(key, kind)] += n
        else:
            pend = None if not ln.startswith(" .") else pend
    return sizes
def table(path):
    s = parse(path); keys = sorted({k for k, _ in s}, key=lambda k: -(s[(k, "text")] + s[(k, "data")]))
    print(f"{'object':28} {'text+ro':>8} {'data':>6} {'bss':>6}")
    for k in keys:
        print(f"{k:28} {s[(k,'text')]:8} {s[(k,'data')]:6} {s[(k,'bss')]:6}")
if __name__ == "__main__":
    for p in sys.argv[1:]: print("==", p); table(p)
