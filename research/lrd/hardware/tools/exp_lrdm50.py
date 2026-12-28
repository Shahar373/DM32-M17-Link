# SPDX-License-Identifier: MIT
"""Does S1's 50-symbol/s modulation fit S2's small C receiver? S2's phase 2 at 8fd1bf7 is taken from git into --work and never changed there;
its lrdm.c is patched in memory: 20 ms tones are whole at 4000 samples/s, not at 2667, and the tones lie at +-100 and +-300 Hz.

    python3 tools/exp_lrdm50.py --work DIR [--csky BIN_DIR] [--runs 80] [--late N,N..]        -> results/lrdm50.json

RESEARCH: simulated radio (S2's), host-compiled C, and the size of the same code from the radio's compiler. Never on a radio."""
import argparse
import ctypes
import json
import re
import subprocess
import sys
from functools import partial
from multiprocessing import Pool
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
S2 = "8fd1bf7fcc7aeb1eb90b01acd77ba989d07135df"
PATCH = [
    ("#define BINS (2 * (SPAN_HZ * 3 * FFT_N / 8000) + 1)", "#define BINS (2 * (SPAN_HZ * 2 * FFT_N / 8000) + 1)"),
    ("#define EDGE (100 * 3 * FFT_N / 8000 + 1)", "#define EDGE (300 * 2 * FFT_N / 8000 + 1)"),
    ("#define HALF ((REACH_HZ * FINE * TONE_N * 3 + 7999) / 8000)", "#define HALF ((REACH_HZ * FINE * TONE_N * 2 + 7999) / 8000)"),
    ("#define LATE 24 ", "#ifndef LATE\n#define LATE 24\n#endif\n// "),
    ("{ -(100 * 3 * FFT_N + 4000) / 8000, -(100 * FFT_N + 4000) / 8000, (100 * FFT_N + 4000) / 8000, (100 * 3 * FFT_N + 4000) / 8000 }",
     "{ -(300 * 2 * FFT_N + 4000) / 8000, -(100 * 2 * FFT_N + 4000) / 8000, (100 * 2 * FFT_N + 4000) / 8000, (300 * 2 * FFT_N + 4000) / 8000 }"),
    ("const uint32_t third = 0xFFFFFFFFu / 80; ", "const uint32_t third = 0xFFFFFFFFu / 40; "),
    ("if (++d->third < 3)", "if (++d->third < 2)"),
]
VARIANTS = {"50": [], "50-lean": ["DEPTH=64", "BLOCK=16"], "50-K7": ["CONS=7", "DEPTH=64", "BLOCK=16"]}


def checkout(work):
    d = Path(work) / "s2"
    if not d.exists():
        subprocess.run(["git", "-C", str(HERE), "worktree", "add", "--detach", str(d), S2], check=True, capture_output=True)
    return d / "research/lrd/signal-lab"


def source(lab, out):
    s = (lab / "phase2/native/lrdm.c").read_text()
    for a, b in PATCH:
        assert s.count(a) == 1, a
        s = s.replace(a, b)
    t = (lab / "phase2/native/lrdm_tables.h").read_text()
    from scipy import signal
    h = signal.firwin(24, 1650, fs=8000, window=("kaiser", 4))
    t = re.sub(r"(FIR\[24\] = \{ )[^}]*", lambda m: m[1] + ", ".join(str(int(round(x))) for x in h / h.sum() * 32768) + " ", t)
    out.mkdir(parents=True, exist_ok=True)
    (out / "lrdm50.c").write_text(s)
    (out / "lrdm_tables.h").write_text(t)
    return out / "lrdm50.c"


def job(so, late, a):
    from lrd import modem as X, radio as R
    import build as B
    import plans
    k7, c, seed = a
    B.lib = lambda v: LIB.setdefault(v, load(v))
    m = plans.s1(448, 50, 1, whole=True).mode
    if k7:
        from lrd import fec
        import dataclasses
        m = dataclasses.replace(m, gens=fec.K7_3)
    r = np.random.default_rng([seed, 50, 448])
    info = r.integers(0, 2, m.k - 24).astype(np.uint8)
    u, tag = X.seal(info, 1), X.tag_of(1, seed % 256)
    y = R.Channel(c, cfo=float(r.uniform(-1000, 1000)), drift=float(r.uniform(-1, 1)), ppm=float(r.uniform(-10, 10))).apply(X.send(X.tones_of(m, u, tag), m), r, 1., .5)
    x = R.dm32(y, phase=float(r.uniform()))
    done = any(e[1].k == 448 and (e[2] == u).all() for e in B.Rx(so, [m]).feed(x) if e[0] == "done")
    py = any(e["info"] is not None and (e["info"] == info).all() for e in X.listen(R.remod(x), [m], [1], bits8=True)) if not k7 else None
    return c, done, py


LIB = {}


def load(so):
    x = ctypes.CDLL(so)
    x.lrd_bytes.restype = ctypes.c_uint32
    return x


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--work", required=True)
    p.add_argument("--csky")
    p.add_argument("--runs", type=int, default=80)
    p.add_argument("--levels", default="20.2,20.9,21.6,22.3")
    p.add_argument("--late", default="24")
    p.add_argument("--variants", default=",".join(VARIANTS))
    a = p.parse_args()
    lab = checkout(a.work)
    sys.path[:0] = [str(lab / "src"), str(lab / "phase2"), str(lab / "phase2/native"), str(lab / "phase2/experiments")]
    c, res = source(lab, Path(a.work) / "lrdm50"), {"s2_commit": S2, "class": "SIMULATION; sizes COMPILED", "variants": {}}
    for v in a.variants.split(","):
        for late in a.late.split(","):
            d = [f"-D{x}" for x in VARIANTS[v]] + [f"-DLATE={late}"]
            so = c.with_name(f"{v}-{late}.so")
            subprocess.run(["cc", "-O2", "-std=gnu11", "-Wall", "-Wextra", "-fno-strict-aliasing", "-shared", "-fPIC", *d, "-o", str(so), str(c)], check=True)
            row = {"late": int(late), "runs": a.runs, "heard_c": {}, "heard_python": {}}
            if a.csky:
                o = so.with_suffix(".o")
                subprocess.run([f"{a.csky}/csky-elf-gcc", "-mcpu=ck803s", "-O2", "-std=gnu11", "-ffunction-sections", "-fno-strict-aliasing", "-fstack-usage", *d, "-c", "-o", str(o), str(c)], check=True)
                g = subprocess.run([f"{a.csky}/csky-elf-gcc", "-mcpu=ck803s", "-O2", "-std=gnu11", "-S", "-o", "-", "-x", "c", "-", *d], input=f'#include "{c}"\nchar probe[sizeof(lrd_t)];', check=True, capture_output=True, text=True).stdout
                su = {m[1]: int(m[2]) for m in re.finditer(r":(\w+)\t(\d+)\t", o.with_suffix(".su").read_text())}
                row.update(ram_bytes=int(re.search(r"\.size\s+probe,\s*(\d+)", g)[1]), flash_bytes=int(subprocess.run([f"{a.csky}/csky-elf-size", str(o)], check=True, capture_output=True, text=True).stdout.split("\n")[1].split()[0]),
                           stack_bytes=su["lrd_push"] + max(su.get("search", 0) + max(su.get("decide", 0), su.get("fft", 0), su.get("evidence", 0)), su.get("track", 0) + su.get("median", 0), su.get("decode", 0)))
            acc = {}
            with Pool() as q:
                for lv, x, y in q.imap_unordered(partial(job, str(so), int(late)), [(v == "50-K7", float(l), s) for l in a.levels.split(",") for s in range(a.runs)], 4):
                    acc.setdefault(lv, []).append((x, y))
            for lv, r in sorted(acc.items()):
                row["heard_c"][str(lv)] = round(float(np.mean([x for x, _ in r])), 3)
                if r[0][1] is not None:
                    row["heard_python"][str(lv)] = round(float(np.mean([y for _, y in r])), 3)
            print(v, json.dumps(row), flush=True)
            res["variants"][v if len(a.late.split(",")) == 1 else f"{v}/{late}"] = row
    if len(a.late.split(",")) == 1:
        (HERE.parent / "results" / "lrdm50.json").write_text(json.dumps(res, indent=1) + "\n")


if __name__ == "__main__":
    main()
