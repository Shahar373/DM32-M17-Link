# SPDX-License-Identifier: MIT
"""Phase 3's stack paths and memory comparison for candidate 4. BUILD evidence, static; nothing ran.
  python3 stack4.py <out of phase 3's trial.py on candidate 4>        (the prototype's builds are those of `trial4.py receive`)
-> results/stack_paths.csv, results/stack/*.paths.txt, results/trial_compare.csv, results/alignment.csv"""
import csv
import json
import os
import shutil
import sys
from pathlib import Path

import trial4 as T

P4 = Path(__file__).resolve().parents[1]
P3, RES = P4.parent / "phase3", P4 / "results"
sys.path.insert(0, str(P3 / "integration"))
import stack_paths as S  # noqa: E402

LINES = dict(flash=765952, ram=179737)                  # the project's 85 % of 901,120 and of 211,456


def write(name, rows):
    with open(RES / name, "w", newline="") as f:
        w = csv.DictWriter(f, rows[0])
        w.writeheader()
        w.writerows(rows)


def alignment(elf, where):
    nm = [x.split() for x in T.sh(T.CROSS + "nm", "-S", str(elf)).split("\n")]
    out = []
    for p in nm:
        if len(p) == 4 and p[2] in "bBdD" and 3000 < int(p[1], 16) < 9000 and int(p[0], 16):
            a, z = int(p[0], 16), int(p[1], 16)
            out.append(dict(build=where, symbol=p[3], address=hex(a), bytes=z, aligned_to=a & -a, multiple_of_4=z % 4 == 0))
    return out


def main(trial):
    trial = Path(trial).resolve()
    view = T.WORK / "views"
    shutil.rmtree(view, ignore_errors=True)
    view.mkdir()
    V = {"phase3-none": (trial / "none", trial / "none.log"), "phase3-k9-tight-static": (trial / "k9-tight-static", trial / "k9-tight-static.log"), "receive": (T.TREE, T.WORK / "lrd-receive.log"), "receive-with-timing": (T.TREE, T.WORK / "lrd-receive-with-timing.log")}
    for n, (d, log) in V.items():
        os.symlink(d, view / n)
        shutil.copy(log, view / f"{n}.log")
    T.apply()                                           # make -n must see the switch
    try:
        S.P3 = P4
        sys.argv = ["stack_paths", "--trial", str(view), *V]
        S.main()
    finally:
        T.remove()
    new, old = json.loads((trial / "trial.json").read_text()), json.loads(next(p for p in (P3 / "results").glob("trial*.json") if "k9-tight-static" in p.read_text()).read_text())
    (RES / "trial_phase3_on_candidate4.json").write_text(json.dumps(new, indent=1) + "\n")
    n, o = ({r["variant"]: r for r in j} for j in (new, old))
    rows = []
    for what in ("flash", "ram"):
        g = lambda j, v: j[v][what.upper()]                                                                       # noqa: E731
        rows.append(dict(region=what, phase3_none=g(o, "none"), phase3_k9_tight_static=g(o, "k9-tight-static"), phase3_added=g(o, "k9-tight-static") - g(o, "none"), candidate4_none=g(n, "none"), candidate4_k9_tight_static=g(n, "k9-tight-static"), candidate4_added=g(n, "k9-tight-static") - g(n, "none"),
                         baseline_moved=g(n, "none") - g(o, "none"), line_85=LINES[what], left_to_the_line=LINES[what] - g(n, "k9-tight-static")))
        print(rows[-1])
    write("trial_compare.csv", rows)
    al = []
    for v, (d, log) in V.items():
        e = next((T.TREE / "build/lrd-receive").glob("*.elf")) if v == "receive" else next((T.TREE / "build/lrd-receive-with-timing").glob("*.elf")) if v == "receive-with-timing" else next(d.glob("build/**/*.elf"))
        al += alignment(e, v)
    write("alignment.csv", al)
    for r in al:
        print(r)


if __name__ == "__main__":
    main(sys.argv[1])
