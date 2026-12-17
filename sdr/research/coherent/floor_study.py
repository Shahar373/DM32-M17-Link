"""FER-floor investigation (SYNTHETIC). Why does a per-survivor-phase-tracking MLSE show a 3-5 % frame error floor?
Hypothesis: the trellis starts with an unknown carrier phase and only a few known symbols, so a frame whose initial
phase error is large never locks. Test: identical bursts, identical noise, five receivers.
  genie_fixed   known timing + phase + CFO, fixed-phase BCJR (soft)            upper bound
  acq_bcjr      acquisition from preamble+sync (full chain), BCJR (soft)
  psp_blind     PSP Viterbi (hard), timing known, phase unknown (uniform), 3 known symbols (the earlier study)
  psp_preamble  PSP Viterbi (hard), phase/frequency initialised from the 200-symbol known head
  disc          core discriminator receiver is covered by the sweep (baseline)
"""
from __future__ import annotations

import argparse
import json

import numpy as np

from . import acquire as A
from . import frames as F
from . import rx as R
from .trellis import Trellis

SPS, FS = F.SPS, F.FS


def noisy(z, es, rng):
    var = SPS / 10 ** (es / 10)
    return z + rng.normal(0, np.sqrt(var / 2), (len(z), 2)).view(complex).ravel()


def hard_llr(sym):
    llr = np.zeros((len(sym), 2))
    for i, s in enumerate(sym):
        b = F.GRAY[int(s)]
        llr[i] = [1.0 - 2.0 * b[0], 1.0 - 2.0 * b[1]]
    return llr


def run(es_list, trials, seed=1):
    rng = np.random.default_rng(seed)
    b = F.burst("TEST 008 hello")
    z0, c0 = F.tx_baseband(b.sym)
    tr = Trellis(4)
    nfr = b.nframes
    head = F.known_head()
    k0 = R.HEAD - 2
    known = head[k0 - 1:k0 + 2]
    p0 = R.head_phase_index(head, k0 - 1)
    st = tr.start_state(known, p0)
    nsteps = nfr * R.FRAME - 8
    rows = []
    for es in es_list:
        ok = {k: 0 for k in ("genie_fixed", "acq_bcjr", "psp_blind", "psp_preamble")}
        for t in range(trials):
            ph = rng.uniform(0, 2 * np.pi)
            lead = int(rng.integers(3000, 9000))
            zz = np.concatenate([np.zeros(lead, complex), z0, np.zeros(9000, complex)])
            zc = zz * np.exp(1j * ph)
            r = noisy(zc, es, rng)
            nv = SPS / 10 ** (es / 10)
            # genie: phase known exactly, timing known
            rg = r[lead:lead + len(z0)] * np.exp(-1j * ph)
            llr = tr.bcjr(rg, c0 + k0 * SPS, nsteps, st, 2.0 / nv)
            body, info = R.frames_to_text(llr, nfr, 0.3)
            ok["genie_fixed"] += body == b.payload
            # full chain with acquisition
            res = R.receive(r)
            ok["acq_bcjr"] += any(q["body"] == b.payload for q in res)
            # PSP blind: unknown phase (phi0 = 0), starts at the last 3 known symbols only -> same start state
            rb = r[lead:lead + len(z0)]
            dec, _ = tr.viterbi(rb, c0 + k0 * SPS, nsteps, st, psp=True, phi0=0.0)
            body, _ = R.frames_to_text(hard_llr(dec), nfr, 3.0)
            ok["psp_blind"] += body == b.payload
            # PSP with phase from the 200-symbol head (genie-free estimate: angle of the correlation with the head)
            ref = z0[:c0 + k0 * SPS]
            phe = np.angle(np.vdot(ref, rb[:len(ref)]))
            dec, _ = tr.viterbi(rb, c0 + k0 * SPS, nsteps, st, psp=True, phi0=phe)
            body, _ = R.frames_to_text(hard_llr(dec), nfr, 3.0)
            ok["psp_preamble"] += body == b.payload
        row = {"esn0_db": es, "trials": trials, **{k: 1 - v / trials for k, v in ok.items()}}
        rows.append(row)
        print(json.dumps(row), flush=True)
    return rows


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--trials", type=int, default=100)
    ap.add_argument("--es", default="6,8,9,10,12")
    ap.add_argument("--out")
    a = ap.parse_args()
    rows = run([float(v) for v in a.es.split(",")], a.trials)
    if a.out:
        import pathlib
        pathlib.Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        pathlib.Path(a.out).write_text(json.dumps({"label": "SYNTHETIC", "rows": rows}, indent=1))
