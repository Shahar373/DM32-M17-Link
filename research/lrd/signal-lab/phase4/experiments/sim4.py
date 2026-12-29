# SPDX-License-Identifier: MIT
"""Phase 3's simulation, used as it is (phase3/ is not changed); results go to phase4/results. Everything that imports this is SIMULATION unless it says otherwise."""
import sys
from pathlib import Path

P4 = Path(__file__).resolve().parents[1]
P3 = P4.parent / "phase3"
for p in (P3 / "integration", P3 / "experiments"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
import sim  # noqa: E402  (phase 3: puts the paths of phases 1 to 3 in place)
import common  # noqa: E402  (phase 1)

common.RES = P4 / "results"
common.RES.mkdir(exist_ok=True)
from sim import B, E, FORMATS, H, MAIN, R, X, curve, mode, np, point, receive, run, save, show, spread, wave  # noqa: E402,F401

TIGHT = "k9-tight"                                      # the accepted receiver: K = 9, 48 rows, four-bit soft values, own memory
TWO = "k9-tight, two constants"                         # the alternative of phase 3's EARLY_REJECTION.md. Not adopted
B.VARIANTS.setdefault(TWO, {**B.VARIANTS[TIGHT], "DROP": "(64*16)", "CLOSE": "(12*16)"})
