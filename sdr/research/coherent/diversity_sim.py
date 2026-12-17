"""Receive-diversity feasibility (SYNTHETIC). Two independent receive branches (own noise, own Rayleigh fading, own
carrier offset and sample-clock error, as with a Pluto + an SDRplay on separate clocks) see the same transmission.
Packet-level selection diversity needs no clock synchronisation: each branch decodes alone and the CRC decides.
Reported: single-branch success, selection (either branch), and the independent-branch prediction 1-(1-p)^2."""
from __future__ import annotations

import argparse
import json
import pathlib

import numpy as np

from m17link_sdr import channel, sweep, testsig


def run(cnrs, trials, fd_hz, receiver, ppm_pair=(0.0, 20.0), cfo_pair=(0.0, 1800.0)):
    rows = []
    for cnr in cnrs:
        a_ok = b_ok = either = 0
        for k in range(trials):
            seed = 1000 + k
            tr = testsig.build([testsig.CORPUS["mixed"]], rate=250000.0, offset_hz=50000.0, seed=seed, jitter_s=0.05)
            res = []
            for j, (ppm, cfo) in enumerate(zip(ppm_pair, cfo_pair)):
                imp = channel.Impairments(cnr_db=cnr, fading_hz=fd_hz, sro_ppm=ppm, cfo_hz=cfo)
                r, _ = sweep.run_trial(receiver, tr, imp, seed * 2 + j, "variable")   # distinct fading/noise per branch
                res.append(r["decoded_ok"] > 0)
            a_ok += res[0]
            b_ok += res[1]
            either += res[0] or res[1]
        p = (a_ok + b_ok) / (2 * trials)
        rows.append({"cnr_db": cnr, "fading_hz": fd_hz, "receiver": receiver, "trials": trials,
                     "branch_a": a_ok / trials, "branch_b": b_ok / trials, "selection": either / trials,
                     "independent_prediction": round(1 - (1 - p) ** 2, 3)})
        print(json.dumps(rows[-1]), flush=True)
    return rows


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--cnr", default="8,10,14,18")
    ap.add_argument("--fd", type=float, default=5.0)
    ap.add_argument("--trials", type=int, default=60)
    ap.add_argument("--receiver", default="modem")
    ap.add_argument("--out")
    a = ap.parse_args()
    rows = run([float(v) for v in a.cnr.split(",")], a.trials, a.fd, a.receiver)
    if a.out:
        pathlib.Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        pathlib.Path(a.out).write_text(json.dumps({"label": "SYNTHETIC", "rows": rows}, indent=1))
