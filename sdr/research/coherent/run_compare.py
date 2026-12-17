"""Baseline vs modem vs coherent on identical synthetic IQ (SYNTHETIC; no hardware). Usage:
   python -m coherent.run_compare --sweep cnr --trials 40 --out sdr/results/coherent/cnr"""
from __future__ import annotations

import argparse
import pathlib

from m17link_sdr import sweep

from . import adapter

SWEEPS = {
    "cnr": sweep.Sweep("cnr", "cnr_db", [2, 3, 4, 5, 6, 8, 12], trials=40, note="AWGN; Es/N0 = CNR + 4.16 dB"),
    "cfo": sweep.Sweep("cfo", "cfo_hz", [-3000, -1000, 0, 1000, 3000], base={"cnr_db": 7.0}, trials=40),
    "sro": sweep.Sweep("sro", "sro_ppm", [-50, -10, 0, 10, 50], base={"cnr_db": 7.0}, trials=40),
}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--sweep", action="append", choices=list(SWEEPS), required=True)
    ap.add_argument("--trials", type=int)
    ap.add_argument("--receivers", default="baseline,modem,coherent")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    adapter.register()
    sws = []
    for n in a.sweep:
        s = SWEEPS[n]
        if a.trials:
            s.trials = a.trials
        sws.append(s)
    rows, summ = sweep.run(sws, a.receivers.split(","), progress=lambda s: print(
        s["sweep"], s["value"], s["receiver"], s["success_rate"], flush=True))
    sweep.write(pathlib.Path(a.out), rows, summ, {"study": "coherent-research", "label": "SYNTHETIC"})


if __name__ == "__main__":
    main()
