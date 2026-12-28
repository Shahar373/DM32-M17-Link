# SPDX-License-Identifier: MIT
"""What HD DATA keeps in the shared block and for how long: sizes from the compiler, with the flags of a tree that trial.py built. BUILD.
python3 hd_memory.py --trial <out of trial.py> -> results/hd_memory.csv"""
import argparse
import csv
import re
import shlex
import subprocess
from pathlib import Path

P3 = Path(__file__).resolve().parents[1]
PARTS = (("rx", "receiver of one object at a time", "HD DATA is on"), ("s", "scratch of its decoder", "a frame is decoded"), ("work", "its Viterbi decoder", "a frame is decoded"), ("ring", "frames on their way to a computer", "a program on the computer listens"),
         ("burst", "a burst that a computer prepares", "a program on the computer sends"))
SRC = """#include "core/m17hd/m17hd_data.h"
#include "core/m17hd/m17hd_air.h"
const unsigned o[] = { sizeof(m17hd_data_t), %s, sizeof(m17hd_session_t), M17L_SHARED_POOL, 99999 };
"""

a = argparse.ArgumentParser()
a.add_argument("--trial", required=True)
a = Path(a.parse_args().trial).resolve()
make = shlex.split((a / "none.log").read_text().split("\n")[0])
r = subprocess.run([*make, "-n", "stack-check"], cwd=a / "none", capture_output=True, text=True, check=True).stdout.replace("\\\n", " ")
line = shlex.split(next(x for x in r.split("\n") if "stack_check.py --build" in x).strip().lstrip("@"))
cc, flags = (shlex.split(line[line.index(k) + 1]) for k in ("--cc", "--cflags"))
s = subprocess.run([*cc, *flags, "-I.", "-g0", "-x", "c", "-S", "-o", "-", "-"], cwd=a / "none", input=SRC % ", ".join(f"sizeof(((m17hd_data_t *)0)->{p})" for p, _, _ in PARTS), capture_output=True, text=True, check=True).stdout
v = [int(x) for x in re.findall(r"\.long\s+(\d+)", s[s.index("\no:"):])]
v = v[:v.index(99999)]
rows = [dict(part=p, what=w, used_while=u, bytes=n) for (p, w, u), n in zip(PARTS, v[1:])]
rows.append(dict(part="rest", what="flags, counters, alignment", used_while="HD DATA is on", bytes=v[0] - sum(q["bytes"] for q in rows)))
rows += [dict(part="whole", what="m17hd_data_t in m17l_pool", used_while="from the opening of an M17 session with HD DATA wanted until it is not wanted any more", bytes=v[0]), dict(part="pool", what="m17l_pool", used_while="always there, one owner", bytes=v[-1]),
         dict(part="session", what="m17hd_session_t in the vocoder's block", used_while="an M17 channel is open with HD on", bytes=v[-2])]
with open(P3 / "results/hd_memory.csv", "w", newline="") as f:
    w = csv.DictWriter(f, rows[0])
    w.writeheader()
    w.writerows(rows)
print(*(tuple(q.values()) for q in rows), sep="\n")
