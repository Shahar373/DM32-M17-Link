# SPDX-License-Identifier: MIT
"""The SYNTHETIC receiver campaign behind sdr/results/sweeps: baseline (Decoder) vs modem (ModemReceiver).

    PYTHONPATH=sdr:host/sdk/python python sdr/benchmarks/run_sweeps.py [--trials 100] [--only cnr,cfo_cnr8] [--out DIR]

Every trial has a recorded seed (trials.csv); the same command reproduces the same numbers on the same build. Nothing
here touches hardware or transmits. Success = the exact UTF-8 payload decoded; a wrong payload is counted separately.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
import time

from m17link_sdr import sweep
from m17link_sdr.sweep import ModemRx, Sweep


def _variant(bw):
    class V(ModemRx):
        name = f"modem-bw{bw // 1000}k"

        def __init__(self, rate, offset_hz, **kw):
            super().__init__(rate, offset_hz, channel_bw_hz=float(bw), **kw)
    return V


sweep.RECEIVERS["modem-bw8k"] = _variant(8000)
sweep.RECEIVERS["modem-bw5k"] = _variant(5000)
BOTH = ["baseline", "modem"]


def campaign(n: int) -> list[tuple[Sweep, list[str]]]:
    m = "mixed"
    he = "he_telegram"
    return [
        (Sweep("cnr", "cnr_db", [3, 4, 5, 6, 7, 8, 9, 10, 12, 15, 20], trials=n, texts=[m]), BOTH),
        (Sweep("cnr_hebrew_long", "cnr_db", [5, 6, 7, 8, 10, 12], trials=n, texts=["multi_frame_he"]), BOTH),
        (Sweep("cnr_1MSps", "cnr_db", [4, 5, 6, 7, 8, 10, 12], trials=max(30, n // 2), texts=[m], rate=1e6,
               offset_hz=100e3), BOTH),
        (Sweep("channel_bw", "cnr_db", [4, 5, 6, 7, 8, 10, 15], trials=n, texts=[m]),
         ["modem-bw8k", "modem", "modem-bw5k"]),
        (Sweep("cfo_cnr8", "cfo_hz", [-7000, -5000, -3600, -2000, 0, 2000, 3600, 5000, 7000], trials=n,
               base={"cnr_db": 8}, texts=[he]), BOTH),
        (Sweep("cfo_cnr12", "cfo_hz", [0, 2000, 3600, 5000, 6000, 7000, 7500, 8000], trials=n,
               base={"cnr_db": 12}, texts=[he]), BOTH),
        (Sweep("sro_ppm", "sro_ppm", [-2000, -1000, -200, 0, 200, 1000, 2000], trials=n // 2, base={"cnr_db": 10},
               texts=[m]), BOTH),
        (Sweep("fading_hz", "fading_hz", [0.5, 1, 5, 10, 20, 50], trials=n, base={"cnr_db": 15}, texts=[m]), BOTH),
        (Sweep("rician_k10_fading_hz", "fading_hz", [1, 10, 50], trials=n // 2, base={"cnr_db": 12, "rician_k_db": 10},
               texts=[m]), BOTH),
        (Sweep("multipath", "multipath", [[], [(10e-6, 0.5)], [(50e-6, 0.5j)], [(100e-6, 0.7)], [(200e-6, 0.7)]],
               trials=n // 2, base={"cnr_db": 15}, texts=[m]), BOTH),
        (Sweep("adjacent_fm_12k5_rel_db", "interferers",
               [[{"kind": "noise_fm", "offset_hz": 12_500, "rel_db": r}] for r in (0, 10, 20, 30, 40)],
               trials=n // 2, base={"cnr_db": 15}, texts=[m]), BOTH),
        (Sweep("adjacent_m17_12k5_rel_db", "interferers",
               [[{"kind": "m17", "offset_hz": 12_500, "rel_db": r}] for r in (0, 10, 20, 30)],
               trials=n // 2, base={"cnr_db": 15}, texts=[m]), BOTH),
        (Sweep("cochannel_tone_rel_db", "interferers",
               [[{"kind": "tone", "offset_hz": 300, "rel_db": r}] for r in (-20, -10, -6, -3, 0)],
               trials=n // 2, base={"cnr_db": 20}, texts=[m]), BOTH),
        (Sweep("dropout_in_payload", "dropouts", [[], [(0.32, 0.001)], [(0.32, 0.002)], [(0.32, 0.005)],
                                                  [(0.32, 0.010)], [(0.32, 0.020)]],
               trials=n // 2, base={"cnr_db": 20}, texts=["long_mixed"]), BOTH),
        (Sweep("dc_offset", "dc", [0j, 0.05 + 0.05j, 0.3 + 0j, 0.5 + 0j], trials=n // 3, base={"cnr_db": 10},
               texts=[m]), BOTH),
        (Sweep("iq_imbalance_db", "iq_amp_db", [0, 1, 3], trials=n // 3, base={"cnr_db": 10, "iq_phase_deg": 5},
               texts=[m]), BOTH),
        (Sweep("clipping", "clip", [1.0, 0.1, 0.03], trials=n // 3, base={"cnr_db": 20, "gain_db": 10}, texts=[m]),
         BOTH),
        (Sweep("phase_noise_deg_rms", "phase_noise_deg_rms", [0, 2, 5, 10], trials=n // 3, base={"cnr_db": 15},
               texts=[m]), BOTH),
        (Sweep("chunking", "chunking", [7, 64, 4096, 65536, "variable"], trials=max(10, n // 5),
               base={"cnr_db": 15, "cfo_hz": 2000}, texts=[m]), BOTH),
        (Sweep("corpus", "texts", [[k] for k in ("en_short", "he_short", "he_telegram", "mixed", "numbers", "punct",
                                                 "one_char", "he_one_char", "frame_boundary_23", "frame_boundary_24",
                                                 "multi_frame_he", "long_mixed", "max_ascii", "max_hebrew",
                                                 "emoji_utf8_4byte")],
               trials=max(10, n // 5), base={"cnr_db": 15}), BOTH),
    ]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--trials", type=int, default=100)
    ap.add_argument("--only", default="")
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--out", default="sdr/results/sweeps")
    a = ap.parse_args()
    only = set(filter(None, a.only.split(",")))
    out = pathlib.Path(a.out)
    index = []
    for sw, rx in campaign(a.trials):
        if only and sw.name not in only:
            continue
        t0 = time.time()
        rows, summary = sweep.run([sw], rx, base_seed=a.seed)
        d = out / sw.name
        sweep.write(d, rows, summary, {"sweep": sw.name, "param": sw.param, "trials": sw.trials, "seed": a.seed,
                                       "rate": sw.rate, "offset_hz": sw.offset_hz, "receivers": rx,
                                       "base": {k: str(v) for k, v in sw.base.items()},
                                       "command": " ".join(sys.argv)})
        sweep.plot(d, summary)
        wrong = sum(s["wrong_payload"] for s in summary)
        index.append({"sweep": sw.name, "points": len(summary), "trials": sw.trials, "wrong_payloads": wrong,
                      "wall_s": round(time.time() - t0, 1)})
        print(json.dumps(index[-1]), flush=True)
    (out / "index.json").write_text(json.dumps({"label": "SYNTHETIC", "seed": a.seed, "sweeps": index}, indent=1))
    return 1 if any(i["wrong_payloads"] for i in index) else 0


if __name__ == "__main__":
    sys.exit(main())
