#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Flash / RAM / stack of the bounded C layer (HOST ESTIMATE, not a C-SKY measurement) and its feature switches.

Compiles `datavoice/c/m17l_aplmin.c` with gcc -Os (x86-64, and -m32 when available) for several APLM_MAX_MSG values,
reads `size`, `-fstack-usage` and sizeof of the RAM structures. The DM32 uses a C-SKY core: its code size differs
(typically a little smaller for -Os thumb-like code, but this has NOT been measured); only the RAM numbers (the
structures) carry over exactly. A real flash/stack figure needs the pinned firmware tree and toolchain
(docs/development/BUILD_MATRIX.md), which an automated session does not flash or run on the radio.
"""
import json
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

C = pathlib.Path(__file__).resolve().parents[1] / "c"


def sh(*a, **k):
    return subprocess.run(a, capture_output=True, text=True, **k)


def _csky(tool: str) -> str:
    """The pinned C-SKY toolchain (firmware/scripts/fetch_toolchain.sh; sha256-checked against firmware/upstream.lock):
    on PATH, or under $M17LINK_FW_WORK/toolchain/opt/csky-elf/bin, or firmware/_work of the repository."""
    import os
    for d in (os.environ.get("M17LINK_FW_WORK"), str(pathlib.Path(__file__).resolve().parents[2] / "firmware/_work")):
        if d and (pathlib.Path(d) / "toolchain/opt/csky-elf/bin" / tool).exists():
            return str(pathlib.Path(d) / "toolchain/opt/csky-elf/bin" / tool)
    return tool


TARGETS = {
    # name: (compiler, extra flags, size tool, nm tool, what it stands for)
    "x86_64": ("gcc", [], "size", "nm", "host"),
    "arm-cortexm4-thumb2": ("arm-none-eabi-gcc", ["-mcpu=cortex-m4", "-mthumb", "-ffreestanding"], "arm-none-eabi-size",
                            "arm-none-eabi-nm", "32-bit ARM Thumb-2 (nearest installable proxy for a 32-bit embedded core)"),
    "arm-armv5-eabi": ("arm-linux-gnueabi-gcc", ["-march=armv5te"], "arm-linux-gnueabi-size", "arm-linux-gnueabi-nm",
                       "32-bit ARM A32 (the CI cross toolchain)"),
    "csky-ck803s": (_csky("csky-elf-gcc"), ["-mcpu=ck803s", "-ffreestanding"], _csky("csky-elf-size"), _csky("csky-elf-nm"),
                    "the DM32 firmware's CPU and toolchain (csky-elf-gcc 14.2.0, -Os): compiled object, NOT linked into the firmware"),
    "aarch64": ("aarch64-linux-gnu-gcc", [], "aarch64-linux-gnu-size", "aarch64-linux-gnu-nm", "Raspberry Pi 5 class"),
}


def measure(max_msg: int, frags: int, arch: str) -> dict:
    cc, extra, size, nm, _ = TARGETS[arch]
    if not (shutil.which(cc) or pathlib.Path(cc).exists()):
        return {"arch": arch, "skipped": f"{cc} not installed"}
    d = pathlib.Path(tempfile.mkdtemp())
    o = d / "a.o"
    flags = ["-Os", "-ffunction-sections", "-fdata-sections", "-fstack-usage", "-std=c99", f"-DAPLM_MAX_MSG={max_msg}u",
             f"-DAPLM_MAX_FRAGS={frags}u", "-I", str(C), *extra]
    r = sh(cc, "-c", *flags, str(C / "m17l_aplmin.c"), "-o", str(o))
    if r.returncode:
        return {"arch": arch, "error": r.stderr[-200:]}
    sz = sh(size, "-A", str(o)).stdout
    text = sum(int(m.group(1)) for m in re.finditer(r"^\.(?:text|rodata)[^\s]*\s+(\d+)", sz, re.M))
    su = (d / "a.su").read_text() if (d / "a.su").exists() else ""
    stack = {}
    for line in su.splitlines():
        p = line.split("\t")
        if len(p) >= 2:
            stack[p[0].split(":")[-1].split()[0]] = int(p[1])
    out = {"arch": arch, "max_msg": max_msg, "max_frags": frags, "code_bytes": text,
           "worst_stack_bytes": max(stack.values() or [0]), "stack_by_function": stack}
    t = d / "t.c"
    t.write_text('#include "m17l_aplmin.h"\nchar sz_rx[sizeof(aplm_rx_t)];char sz_tx[sizeof(aplm_tx_t)];'
                 'char sz_do[sizeof(aplm_do_rx_t)];\n')
    to = d / "t.o"
    if sh(cc, "-c", *flags[4:], str(t), "-o", str(to)).returncode == 0:
        sizes = {}
        for line in sh(nm, "-S", str(to)).stdout.splitlines():
            q = line.split()
            if len(q) == 4 and q[3].startswith("sz_"):
                sizes[q[3]] = int(q[1], 16)
        if len(sizes) == 3:
            out |= {"rx_struct_bytes": sizes["sz_rx"], "tx_struct_bytes": sizes["sz_tx"],
                    "do_rx_struct_bytes": sizes["sz_do"], "ram_total_bytes": sum(sizes.values())}
    return out


def main() -> int:
    rows = []
    for arch in TARGETS:
        for mm, fr in ((256, 32), (512, 64), (1024, 64), (2048, 64)):
            rows.append(measure(mm, fr, arch))
    print(json.dumps({"label": "CROSS_COMPILED (gcc -Os). csky-ck803s is the firmware toolchain and CPU but the object is NOT linked into "
                               "the firmware and nothing ran on a radio; the ARM rows are proxies",
                      "targets": {k: v[4] for k, v in TARGETS.items()}, "rows": rows}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
