# SPDX-License-Identifier: MIT
"""What the phase 3 experiments share: the candidate's formats, one received burst, results into phase3/results. Everything here is SIMULATION."""
import os
import sys
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
P3 = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(P3 / "native"), str(P3.parent / "phase2"), str(P3.parent / "phase2" / "experiments"), str(P3.parent / "src")]
import numpy as np  # noqa: E402

import plans as PL  # noqa: E402  (phase 2)
import common  # noqa: E402  (phase 1)

common.RES = P3 / "results"
common.RES.mkdir(exist_ok=True)
from common import CPUS, run, save  # noqa: E402,F401
from base import show  # noqa: E402,F401
from plans import bracket, curve  # noqa: E402,F401
import build as B  # noqa: E402
from lrd import exchange as E, fec, modem as X, radio as R  # noqa: E402,F401
from lrdlab import path as H  # noqa: E402

DECODE_S, TURN_S, NOTICE_S = E.DECODE_S, E.TURN_S, E.NOTICE_S
OVER = 96 + 32 + 144                                    # tones that are not data: front, tags, answer


def nsym(seconds):
    """Data tones of a burst that ends, with its answer, 0.1 s before `seconds` are over (phase 2's rule: 1190 for 30 s)"""
    return int((seconds - .1 - DECODE_S - TURN_S - NOTICE_S) / .02 + 1e-9) // 2 * 2 - OVER


# rows of the table are phase 1's closing words for 96, 176, 288, 448, 576 bits. Three are used: they differ in 8, 7 and 5 of 8 tones
SHORT, MIDDLE, MAIN = (nsym(15.), 96), (nsym(20.), 176), (nsym(30.), 448)
FORMATS = [SHORT, MIDDLE, (0, 0), MAIN]


def mode(n, k, gens=fec.K9_3):
    """Phase 1's description of the same burst, for its Python receiver. The closing word there names k"""
    return X.Mode(f"{k}s1w50", k, n, reps=96, dev=300., front=96, word=8, gens=gens)


def wave(tones):
    return R.chip_tx(np.repeat(tones * 2. - 3, 96), 300.)


def spread(r, cfo=1000., drift=1., ppm=10.):
    return dict(cfo=float(r.uniform(-cfo, cfo)), drift=float(r.uniform(-drift, drift)), ppm=float(r.uniform(-ppm, ppm)))


def receive(z, hw=None, r=None):
    """Baseband with noise -> the radio's int16 samples. hw None: phase 1's radio; else a H.Hw with its faults"""
    if hw is None:
        return R.dm32(z, phase=float(r.uniform()) if r is not None else 0.)
    return H.receive(z, hw, r)
