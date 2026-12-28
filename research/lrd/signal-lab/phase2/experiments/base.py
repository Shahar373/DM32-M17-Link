# SPDX-License-Identifier: MIT
"""Phase 1's experiment helpers with phase 2's own results directory."""
import sys
from pathlib import Path

P2 = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(P2), str(P2.parent / "experiments")]
import lrdlab  # noqa: E402,F401
import common  # noqa: E402

common.RES = P2 / "results"
from common import CPUS, load, run, save  # noqa: E402,F401


def merge(rows, key):
    """Add up integer counters of rows that share key."""
    acc = {}
    for k, v in rows:
        a = acc.setdefault(k, [0] * len(v))
        for i, x in enumerate(v):
            a[i] += x
    return acc


def show(rows):
    for r in rows:
        print(*(f"{v:.3g}" if isinstance(v, float) else v for v in r.values()), sep=" | ", flush=True)
