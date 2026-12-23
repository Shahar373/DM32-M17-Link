#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""How many soft bits the raw interface needs, and how they must be limited, and what decoding costs on this computer. SYNTHETIC. -> hddata/results/soft_bits.json"""
import json
import time
from multiprocessing import Pool

import numpy as np
from iqmodel import ROOT, W, quantise, soft

# name -> (bits, limit as a multiple of the frame's mean soft value)
KINDS = {"unlimited": (0, 0), "4 bit, limit 1.5": (4, 1.5), "4 bit, limit 0.5": (4, .5), "4 bit, limit 0.3": (4, .3), "3 bit, limit 0.5": (3, .5), "2 bit, limit 0.5": (2, .5), "hard": (1, 0)}
POINTS = [(m, c, d) for m in (1, 3) for c, d in ((44, 0), (45, 0), (46, 0), (47, 0), (48, 0), (54, 4))]
BURSTS = 12


def job(a):
    mcs, cn0, dop, seed = a
    rng = np.random.default_rng(seed * 100 + mcs)
    m = W.Data(1, 2, 9, mcs, 0, 88, 88 * W.MCS[mcs], 7, {i: rng.bytes(W.MCS[mcs]) for i in range(88)})
    s = soft(W.encode(m), cn0, rng, dop)
    out = {}
    for name, b in KINDS.items():
        q = [(1, 5 * W.hard_llr(f.coded)) for f in W.encode(m)[:2]] + [(k, quantise(x, *b)) for k, x in s[2:]]     # header given: data frames only
        g = W.decode_burst(q, 2).frames
        wrong = sum(m.frames[i] != p for i, p in g.items())                 # CRC-16 passed by chance; the object's CRC-32 is there for this
        head = W.decode_burst([(k, quantise(x, *b)) for k, x in s[:2]], 2) is not None
        out[name] = (88 - len(g), head, wrong)
    return (mcs, cn0, dop), out


def main():
    with Pool() as p:
        res = p.map(job, [(*x, s) for x in POINTS for s in range(BURSTS)])
    rows = []
    for x in POINTS:
        r = [o for k, o in res if k == x]
        rows.append({"mcs": x[0], "cn0": x[1], "doppler": x[2], "frames": 88 * BURSTS} | {f"fer {n}": round(sum(o[n][0] for o in r) / 88 / BURSTS, 4) for n in KINDS}
                    | {"headers read": sum(o["4 bit, limit 0.5"][1] for o in r) / BURSTS})
        print(rows[-1])
    bad, wrong = sum(o[n][0] for _, o in res for n in KINDS), sum(o[n][2] for _, o in res for n in KINDS)
    print("frames that failed:", bad, " wrong ones that passed the CRC-16:", wrong, " expected:", round(bad / 65536, 1))
    L = np.random.default_rng(1).normal(0, 3, (880, 368))
    t = time.perf_counter()
    W.decode(L, W.data_bits(3))
    speed = 880 / (time.perf_counter() - t)
    print("decoder:", round(speed), "frames/s")
    (ROOT / "hddata/results/soft_bits.json").write_text(json.dumps({"label": "SYNTHETIC", "rows": rows, "failed_frames": bad, "wrong_frames_accepted": wrong, "python_decoder_frames_per_s": round(speed), "needed_frames_per_s": 25}, indent=1) + "\n")


if __name__ == "__main__":
    main()
