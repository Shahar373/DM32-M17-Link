"""Reduced-state sequence estimation study (SYNTHETIC, HOST). Genie timing and carrier (isolates the trellis).
Frame error = the core's own FEC/CRC chain rejects the SMS packet. Variants: full-state L=4 (384 states, BCJR soft,
Viterbi hard), M-algorithm hard Viterbi (M survivors), L=2 (24 states) BCJR/Viterbi."""
from __future__ import annotations

import argparse
import json
import time

import numpy as np

from . import frames as F
from . import rx as R
from .floor_study import hard_llr, noisy
from .trellis import Trellis

SPS = F.SPS


def run(es_list, trials, seed=3):
    rng = np.random.default_rng(seed)
    b = F.burst("TEST 008 hello")
    z0, c0 = F.tx_baseband(b.sym)
    nfr = b.nframes
    head = F.known_head()
    trs = {4: Trellis(4), 2: Trellis(2)}
    variants = [("L4_bcjr_soft", 4, None, "bcjr"), ("L4_viterbi_hard", 4, None, "vit"), ("L4_M64_hard", 4, 64, "vit"),
                ("L4_M32_hard", 4, 32, "vit"), ("L4_M16_hard", 4, 16, "vit"), ("L4_M8_hard", 4, 8, "vit"),
                ("L2_bcjr_soft", 2, None, "bcjr"), ("L2_viterbi_hard", 2, None, "vit")]
    rows = []
    for es in es_list:
        ok = {v[0]: 0 for v in variants}
        tm = {v[0]: 0.0 for v in variants}
        for t in range(trials):
            r = noisy(z0, es, rng)
            nv = SPS / 10 ** (es / 10)
            for name, L, M, kind in variants:
                tr = trs[L]
                k0 = R.HEAD - L // 2
                st = tr.start_state(head[k0 - 1:k0 + L - 2], R.head_phase_index(head, k0 - 1))
                ns = nfr * R.FRAME - 8
                t0 = time.perf_counter()
                if kind == "bcjr":
                    llr = tr.bcjr(r, c0 + k0 * SPS, ns, st, 2.0 / nv)
                    kap = 0.3
                else:
                    dec, _ = tr.viterbi(r, c0 + k0 * SPS, ns, st, M=M)
                    llr = hard_llr(dec)
                    kap = 3.0
                tm[name] += time.perf_counter() - t0
                body, _ = R.frames_to_text(llr, nfr, kap)
                ok[name] += body == b.payload
        row = {"esn0_db": es, "trials": trials, "fer": {k: round(1 - v / trials, 4) for k, v in ok.items()},
               "ms_per_burst_host_numpy": {k: round(1000 * v / trials, 1) for k, v in tm.items()}}
        rows.append(row)
        print(json.dumps(row), flush=True)
    costs = {f"L{L}": trs[L].costs() for L in trs}
    costs.update({f"L4_M{M}": trs[4].costs(M) for M in (8, 16, 32, 64)})
    return rows, costs


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--es", default="5,6,7,8,10")
    ap.add_argument("--trials", type=int, default=100)
    ap.add_argument("--out")
    a = ap.parse_args()
    rows, costs = run([float(v) for v in a.es.split(",")], a.trials)
    print(json.dumps(costs))
    if a.out:
        import pathlib
        p = pathlib.Path(a.out)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"label": "SYNTHETIC/HOST", "rows": rows, "op_counts": costs}, indent=1))
