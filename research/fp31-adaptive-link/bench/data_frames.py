#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Robust data (alink.frames.DataFrame: 7 bytes in 40 ms, outer symbols only) through the radio's own modem, copies added softly. SIMULATION.
A call opens on any sync at the right place (a genie, as in alink/diag.py). -> results/data_frames.csv"""
import csv, sys
from multiprocessing import Pool
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from alink import HERE, phy as P  # noqa: E402
from alink.diag import soft_frames  # noqa: E402
from alink.frames import DataFrame, bits_to_levels  # noqa: E402
from hdlab import hdproto as H  # noqa: E402

D, FRAMES_N, COPIES, SESSION = DataFrame(), 12, 8, 0x5A3C


def job(a):
    c, seed = a
    d, ch = np.random.default_rng([seed, 31]), np.random.default_rng([seed, int(c * 10), 32])
    pay = [d.bytes(D.payload) for _ in range(FRAMES_N)]
    lv = np.stack([bits_to_levels(D.bits(i, p, SESSION), True) for i, p in enumerate(pay)] * COPIES)
    s = np.concatenate([np.tile([3., -3.], 96), H.header_symbols(H.Header(5, 6, H.KIND_VOICE, 1, 7)), np.concatenate([np.tile(P.sync("hd"), (len(lv), 1)), lv], 1).ravel()])
    start = (192 + 384) / 4800
    old = P.fmt("c16x2")
    keep = old.limit, old.crc
    old.limit, old.crc = 10 ** 6, 0
    try:
        rec, _ = P.run(P.signal(s, c, ch), ["c16x2"], 25, 25, int(1e6 * (1 + P.LEAD_S + start + P.delay())))
    finally:
        old.limit, old.crc = keep
    L = soft_frames(rec, True, len(lv), start).reshape(COPIES, FRAMES_N, -1)
    out = []
    for n in (1, 2, 4, 8):
        got = [D.decode_llr(x, SESSION) for x in L[:n].sum(0)]
        out.append([sum(g is not None and g == (i, p) for i, (g, p) in enumerate(zip(got, pay))), sum(g is not None and g != (i, p) for i, (g, p) in enumerate(zip(got, pay))),
                    all(g == (i, p) for i, (g, p) in enumerate(zip(got, pay))), all(g == (i, p) for i, (g, p) in list(enumerate(zip(got, pay)))[:4])])
    return c, np.array(out, float)


if __name__ == "__main__":
    seeds, acc = 60, {}
    with Pool(4) as p:
        for c, v in p.imap_unordered(job, [(c, s) for c in (38, 39, 40, 41, 42, 43, 44, 45, 46, 48) for s in range(seeds)], chunksize=4):
            acc[c] = acc.get(c, 0) + v
    with open(HERE / "results" / "data_frames.csv", "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["cn0_dbhz", "copies", "airtime_12_frames_s", "frame_right", "frame_wrong_accepted", "text_12_frames", "position_4_frames", "messages"])
        for c in sorted(acc):
            for n, v in zip((1, 2, 4, 8), acc[c]):
                w.writerow([c, n, round(.12 + n * 12 * .04, 2), round(v[0] / seeds / 12, 4), int(v[1]), round(v[2] / seeds, 3), round(v[3] / seeds, 3), seeds])
