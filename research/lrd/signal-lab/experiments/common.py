# SPDX-License-Identifier: MIT
"""Shared by the experiments: paths, a process pool, CSV with a provenance header file."""
import csv
import json
import os
import subprocess
import sys
import time
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
RES = ROOT / "results"
CPUS = int(os.environ.get("LRD_CPUS", os.cpu_count() or 1))


def save(name, rows, t0=None, **meta):
    """rows: list of dicts -> results/name.csv; results/runs.json remembers seeds, contract and run time."""
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with open(RES / f"{name}.csv", "w", newline="") as f:
        w = csv.DictWriter(f, keys, lineterminator="\n")
        w.writeheader()
        w.writerows({k: (f"{v:.5g}" if isinstance(v, float) else v) for k, v in r.items()} for r in rows)
    p = RES / "runs.json"
    a = json.loads(p.read_text()) if p.exists() else {}
    a[name] = dict(meta, command=" ".join(["python", f"experiments/{Path(sys.argv[0]).name}", *sys.argv[1:]]), rows=len(rows), seconds=round(time.time() - t0) if t0 else None,
                   contract=json.loads((ROOT / "configs" / "dm32.json").read_text())["contract"]["commit"])
    p.write_text(json.dumps(a, indent=1, sort_keys=True) + "\n")
    print(f"results/{name}.csv: {len(rows)} rows" + (f", {time.time() - t0:.0f} s" if t0 else ""), flush=True)


def load(name):
    def num(v):
        try:
            return float(v)
        except ValueError:
            return v
    with open(RES / f"{name}.csv") as f:
        return [{k: num(v) for k, v in r.items()} for r in csv.DictReader(f)]


def run(fn, jobs, chunk=1):
    jobs = list(jobs)
    if CPUS == 1:
        return [fn(j) for j in jobs]
    with Pool(CPUS) as p:
        return p.map(fn, jobs, chunksize=chunk)
