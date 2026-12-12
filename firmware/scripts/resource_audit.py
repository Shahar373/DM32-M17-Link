#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Flash and RAM per module from GNU ld map files of the DM32 RadioFoundry image.

    firmware/scripts/resource_audit.py MAP [MAP ...] [--top N] [--markdown]

Each input section in the map is counted once, under the output section that holds it:
  flash: .text .rodata, and the load images of .ramfunc and .data
  RAM:   .vectors .ramfunc .ram_lo .data .bss .rtos_heap   (MODEM_BSS, the modem's own RAM, is listed apart)
A module is the object's directory below the build directory (core/dmr, core/net, platform/hrc7000, ...); archive
members (libgcc, libc) are grouped by archive. With several maps the table compares them column by column, the first
map being the reference."""
import argparse
import collections
import pathlib
import re

FLASH_ONLY = {".text", ".rodata"}
FLASH_AND_RAM = {".ramfunc", ".data"}          # executed or used in RAM, copied from flash at start-up
RAM_ONLY = {".vectors", ".ram_lo", ".bss", ".rtos_heap"}
MODEM = {".modem_bss"}

OUT_RE = re.compile(r"^(\.[A-Za-z0-9_.]+)\s+0x[0-9a-f]+\s+0x([0-9a-f]+)")
OUT_NAME_ONLY = re.compile(r"^(\.[A-Za-z0-9_.]+)\s*$")
IN_RE = re.compile(r"^ (\S+)\s+0x([0-9a-f]+)\s+0x([0-9a-f]+)\s+(\S+)")
IN_NAME_ONLY = re.compile(r"^ (\.\S+)\s*$")
IN_CONT = re.compile(r"^\s+0x([0-9a-f]+)\s+0x([0-9a-f]+)\s+(\S+)")


def module_of(obj: str) -> str:
    m = re.match(r".*/lib([A-Za-z0-9_]+)\.a\(", obj)
    if m:
        return "lib" + m.group(1)
    p = obj.split("(")[0]
    m = re.search(r"build/[^/]+/(.+)/[^/]+\.o$", p)
    if not m:
        return "(linker)" if not p.endswith(".o") else pathlib.Path(p).parent.name
    parts = m.group(1).split("/")
    if parts[0] == "third_party":
        return "/".join(parts[:2])
    return "/".join(parts[:2]) if len(parts) >= 2 else parts[0]


def parse(path: str):
    flash = collections.Counter()
    ram = collections.Counter()
    modem = collections.Counter()
    syms = []
    totals = {}
    out = None
    pending = None
    started = False
    raw = []
    for line in open(path, encoding="utf-8", errors="replace"):
        line = line.rstrip("\n")
        if not started:
            started = line.startswith("Linker script and memory map")
            continue
        m = OUT_RE.match(line)
        if m:
            out = m.group(1)
            totals[out] = int(m.group(2), 16)
            pending = None
            continue
        m = OUT_NAME_ONLY.match(line)
        if m and not line.startswith(" "):
            out = m.group(1)
            continue
        if out is None:
            continue
        m = IN_RE.match(line)
        if m:
            name, addr, size, obj = m.group(1), int(m.group(2), 16), int(m.group(3), 16), m.group(4)
        else:
            m = IN_NAME_ONLY.match(line)
            if m:
                pending = m.group(1)
                continue
            m = IN_CONT.match(line)
            if not (m and pending):
                continue
            name, addr, size, obj = pending, int(m.group(1), 16), int(m.group(2), 16), m.group(3)
            pending = None
        if size == 0 or name.startswith("*") or out not in FLASH_ONLY | FLASH_AND_RAM | RAM_ONLY | MODEM:
            continue
        mod = module_of(obj)
        # The linker merges string literals (.str1.*) of every object into the first one's section and lists the
        # others at overlapping addresses: the pool has no single owner
        if ".str1." in name:
            mod = "(merged string literals)"
        raw.append([addr, size, out, name, mod])
    # Overlapping entries (merged sections): each byte counted once, by address
    raw.sort(key=lambda e: (e[2], e[0], -e[1]))
    end = {}
    for e in raw:
        lo = max(e[0], end.get(e[2], 0))
        hi = e[0] + e[1]
        if hi <= lo:
            continue
        end[e[2]] = hi
        size, out, name, mod = hi - lo, e[2], e[3], e[4]
        if out in FLASH_ONLY:
            flash[mod] += size
        elif out in FLASH_AND_RAM:
            flash[mod] += size
            ram[mod] += size
        elif out in RAM_ONLY:
            ram[mod] += size
        elif out in MODEM:
            modem[mod] += size
        else:
            continue
        syms.append((size, out, name, mod))
    return flash, ram, modem, syms, totals


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("maps", nargs="+")
    ap.add_argument("--labels", help="comma-separated column names (default: the build directory names)")
    ap.add_argument("--top", type=int, default=25, help="largest input sections of the first map")
    ap.add_argument("--min", type=int, default=512, help="hide modules below this many bytes in every column")
    args = ap.parse_args()
    labels = args.labels.split(",") if args.labels else [pathlib.Path(m).parent.name.replace("m17link-", "")
                                                          for m in args.maps]
    data = [parse(m) for m in args.maps]

    for title, idx in (("Flash (bytes)", 0), ("RAM (bytes, MODEM_BSS apart)", 1)):
        mods = set()
        for d in data:
            mods |= set(d[idx])
        rows = sorted(mods, key=lambda k: -max(d[idx].get(k, 0) for d in data))
        print(f"\n### {title}\n")
        hdr = "| module | " + " | ".join(labels) + (" | change vs " + labels[0] if len(data) > 1 else "") + " |"
        print(hdr)
        print("|" + "---|" * (hdr.count("|") - 1))
        other = [0] * len(data)
        for k in rows:
            vals = [d[idx].get(k, 0) for d in data]
            if max(vals) < args.min:
                for i, v in enumerate(vals):
                    other[i] += v
                continue
            delta = f" | {vals[-1] - vals[0]:+,}" if len(data) > 1 else ""
            print(f"| {k} | " + " | ".join(f"{v:,}" for v in vals) + delta + " |")
        if any(other):
            delta = f" | {other[-1] - other[0]:+,}" if len(data) > 1 else ""
            print(f"| (modules under {args.min} B) | " + " | ".join(f"{v:,}" for v in other) + delta + " |")
        tot = [sum(d[idx].values()) for d in data]
        delta = f" | {tot[-1] - tot[0]:+,}" if len(data) > 1 else ""
        print("| **total** | " + " | ".join(f"**{v:,}**" for v in tot) + delta + " |")

    print("\n### Output sections (bytes)\n")
    secs = [s for s in [".text", ".rodata", ".vectors", ".ramfunc", ".ram_lo", ".data", ".bss", ".rtos_heap",
                        ".modem_bss"]]
    print("Linker total, then in brackets the bytes the module tables leave out (alignment fill).\n")
    print("| section | " + " | ".join(labels) + " |")
    print("|" + "---|" * (len(labels) + 1))
    for s in secs:
        cells = []
        for d in data:
            counted = sum(x[0] for x in d[3] if x[1] == s)
            cells.append(f"{d[4].get(s, 0):,} ({d[4].get(s, 0) - counted:,})")
        print(f"| {s} | " + " | ".join(cells) + " |")

    print(f"\n### Largest input sections, {labels[0]}\n")
    print("| bytes | section | symbol | module |")
    print("|---|---|---|---|")
    for size, out, name, mod in sorted(data[0][3], reverse=True)[:args.top]:
        sym = re.sub(r"^\.(text|rodata|bss|data|ram_lo|ramfunc)\.", "", name)
        print(f"| {size:,} | {out} | `{sym}` | {mod} |")


if __name__ == "__main__":
    main()
