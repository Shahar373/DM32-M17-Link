#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""The HD DATA repeat scheme inside standard M17 data-stream frames (type 1): index 8 + 13 bytes + CRC-16 in each 16-byte payload. No new
waveform, sync word or modem code; only the application layer changes (SIMULATION). Output: results/standard_m17_arq.json"""
import json, random, statistics as st, sys
from pathlib import Path
import numpy as np
HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE), str(HERE / "bench")]
from hdlab import arq  # noqa: E402
import airtime as T  # noqa: E402

arq.MCS[0] = 13
V = {r["cn0"]: r["fer_protected"] for r in json.loads((HERE / "results/voice_fer.json").read_text())["rows"]
     if r["scheme"] == "m17_3200" and r["rx"] == "dm32" and not r["doppler"]}
rows = []
for what, n in (("text 200 B", 200), ("file 1 kB", 1000), ("IMBE 4400 10 s", 5508), ("Opus 12 10 s", 15008)):
    for cn0 in (None, 50, 48, 47, 46):
        fl = 0. if cn0 is None else float(np.interp(cn0, sorted(V), [V[k] for k in sorted(V)]))
        hl = 0. if cn0 is None else T.fer("m17_lsf", cn0)
        t, ok, N = [], 0, 30 if cn0 else 1
        for s in range(N):
            g = random.Random(s)
            d = g.randbytes(n)
            tx, rx = arq.Sender("A", d, s, 0), arq.Receiver("B", max_bytes=1 << 20)
            a, _ = arq.transfer(tx, rx, hl, fl, turn=T.TURN, rng=g)
            if tx.state == arq.DELIVERED:
                ok += 1
                t.append(a)
        b = T.base(n, cn0)
        rows.append({"what": what, "cn0": cn0, "frame_loss": round(fl, 4), "delivered": ok / N, "time_s": round(st.fmean(t), 2) if t else None, "m17_packet_apl_s": b and b["time_s"]})
        print(rows[-1])
(HERE / "results/standard_m17_arq.json").write_text(json.dumps({"label": "SIMULATION", "rows": rows}, indent=1))
