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


def measure(max_msg: int, frags: int, arch: str) -> dict:
    cc = shutil.which("gcc")
    d = pathlib.Path(tempfile.mkdtemp())
    o = d / "a.o"
    flags = ["-Os", "-ffunction-sections", "-fdata-sections", "-fstack-usage", "-std=c99", f"-DAPLM_MAX_MSG={max_msg}u",
             f"-DAPLM_MAX_FRAGS={frags}u", "-I", str(C)]
    if arch == "m32":
        flags.append("-m32")
    r = sh(cc, "-c", *flags, str(C / "m17l_aplmin.c"), "-o", str(o))
    if r.returncode:
        return {"error": r.stderr[-200:]}
    sz = sh("size", "-A", str(o)).stdout
    text = sum(int(m.group(1)) for m in re.finditer(r"^\.(?:text|rodata)[^\s]*\s+(\d+)", sz, re.M))
    su = (d / "a.su").read_text() if (d / "a.su").exists() else ""
    stack = {}
    for line in su.splitlines():
        p = line.split("\t")
        if len(p) >= 2:
            stack[p[0].split(":")[-1].split()[0]] = int(p[1])
    out = {"arch": arch, "max_msg": max_msg, "max_frags": frags, "code_bytes": text, "worst_stack_bytes": max(stack.values() or [0]),
           "stack_by_function": stack}
    if arch == "x86_64":
        t = d / "t.c"
        t.write_text('#include <stdio.h>\n#include "m17l_aplmin.h"\nint main(){printf("%zu %zu %zu",sizeof(aplm_rx_t),sizeof(aplm_tx_t),sizeof(aplm_do_rx_t));return 0;}')
        b = d / "t"
        sh(cc, *flags[4:], str(t), str(C / "m17l_aplmin.c"), "-o", str(b))
        rx, tx, do = map(int, sh(str(b)).stdout.split())
        out |= {"rx_struct_bytes": rx, "tx_struct_bytes": tx, "do_rx_struct_bytes": do, "ram_total_bytes": rx + tx + do}
    return out


def main() -> int:
    rows = []
    for mm, fr in ((256, 32), (512, 64), (1024, 64), (2048, 64)):
        rows.append(measure(mm, fr, "x86_64"))      # -m32 needs multilib headers, absent on the CI box
    print(json.dumps({"label": "HOST_ESTIMATE (gcc -Os; not C-SKY, not on the radio)", "rows": rows}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
