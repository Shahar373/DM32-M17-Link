#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Voice messages of 5/10/30/60 s and text/files as HD DATA transfers: airtime and time to confirmed delivery (SIMULATION).

Frame loss comes from results/data_fer.json at each C/N0 (static channel) or from a 4 Hz Rayleigh channel (errors in runs). The baseline is
M17 packets + APL by the repository's own model (host/sdk/python/m17link/transport_model.py) with M17's packet frame loss at the same C/N0.
Output: results/airtime.json"""
import json, random, statistics as st, sys
from multiprocessing import Pool
from pathlib import Path
import numpy as np
HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "host/sdk/python")]
from hdlab import arq  # noqa: E402
from m17link import transport_model as TM  # noqa: E402

CODEC = {"MBE 2400": 2400, "Codec2 3200": 3200, "IMBE 4400": 4400, "AMR 4.75": 4750, "Opus 6": 6000, "Opus 8": 8000, "Opus 12": 12000, "Opus 16": 16000, "Opus 24": 24000}
DUR = [5, 10, 30, 60]
TURN = 0.15
FER = {}
for r in json.loads((HERE / "results/data_fer.json").read_text())["rows"]:
    FER.setdefault((r["frame"], r["doppler"]), {})[r["cn0"]] = r["fer"]


def fer(name, cn0, dop=0):
    t = FER[name, dop]
    x = sorted(t)
    return float(np.interp(cn0, x, [t[k] for k in x]))


def size(codec, s):
    return -(-CODEC[codec] * s // 8) + 8            # 8 bytes: codec number, frame count, flags


def job(a):
    label, n, mcs, cn0, dop = a
    fl, hl = (fer(f"mcs{mcs}", cn0, dop), fer("header_x2", cn0, dop)) if cn0 else (0., 0.)
    t, air, sent, states = [], [], [], []
    for s in range((40 if n < 9000 else 12) if cn0 else 1):
        g = random.Random(1000 * s + mcs)
        d = g.randbytes(n)
        tx, rx = arq.Sender("A", d, g.randrange(65536), mcs), arq.Receiver("B", max_bytes=1 << 20)
        a, b = arq.transfer(tx, rx, hl, fl, turn=TURN, rng=g, burst_len=4 if dop else 1)
        assert len(rx.delivered) <= 1 and (tx.state != arq.DELIVERED or rx.delivered == [d])
        states.append(tx.state)
        if tx.state == arq.DELIVERED:
            t.append(a), air.append(b), sent.append(tx.stats["data_frames"])
    ok = len(t) / len(states)
    r = {"what": label, "bytes": n, "mcs": mcs, "cn0": cn0, "doppler": dop, "frame_loss": round(fl, 4), "header_loss": round(hl, 4), "delivered": round(ok, 3),
         "states": {k: states.count(k) for k in set(states)}}
    if t:
        r |= {"time_s": round(st.fmean(t), 2), "p90_s": round(sorted(t)[int(.9 * (len(t) - 1))], 2), "air_s": round(st.fmean(air), 2), "goodput_bps": round(8 * n / st.fmean(t))}
    return r


def base(n, cn0):
    p = fer("m17_packet", cn0) if cn0 else 0.
    if p > .7:
        return None
    b = min((TM.expected_time(n, "packet", m, p, TURN), m) for m in TM.PACKET_MTUS)
    return {"time_s": round(b[0], 2), "fragment": b[1], "goodput_bps": round(8 * n / b[0]) if b[0] < 1e6 else 0, "frame_loss": round(p, 4)}


if __name__ == "__main__":
    items = [(f"{c} {s} s", size(c, s)) for c in CODEC for s in DUR]
    items += [("text 40 B", 40), ("position 25 B", 25), ("text 200 B", 200), ("file 1 kB", 1000), ("file 10 kB", 10000), ("photo 30 kB", 30000)]
    pts = [(None, 0), (45, 0), (46, 0), (47, 0), (48, 0), (50, 0), (54, 4), (62, 4)]
    with Pool(3) as p:
        rows = p.map(job, [(w, n, m, c, d) for w, n in items for m in (1, 2, 3) for c, d in pts], chunksize=8)
    bl = {w: {str(c): base(n, c) for c, d in pts if not d} for w, n in items}
    (HERE / "results/airtime.json").write_text(json.dumps({"label": "SIMULATION", "turnaround_s": TURN, "rows": rows, "m17_packet_apl": bl}))
    get = {(r["what"], r["mcs"], r["cn0"], r["doppler"]): r for r in rows}
    print("time to confirmed delivery, s: no loss mcs1/2/3, M17 packet | C/N0 47: mcs1/2/3, M17 | 45: mcs1, M17")
    for w, n in items:
        g = lambda m, c, d=0: get[w, m, c, d].get("time_s")  # noqa: E731
        q = lambda c: (bl[w][str(c)] or {}).get("time_s")  # noqa: E731
        print(f"{w:18}{n:7}", g(1, None), g(2, None), g(3, None), q(None), "|", g(1, 47), g(2, 47), g(3, 47), q(47), "|", g(1, 45), get[w, 1, 45, 0]["delivered"], q(45),
              "| fade54", g(1, 54, 4), get[w, 1, 54, 4]["delivered"])
