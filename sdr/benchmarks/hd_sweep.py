#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""SYNTHETIC: the SDR package's HD receiver (m17link_sdr/hd_rx.py) against white noise and carrier offset, and what it reports for M17 and noise alone.

    python sdr/benchmarks/hd_sweep.py [--quick] [--out FILE]        needs numpy and scipy; two processes

48 kHz IQ, acquisition included: a burst whose header is not found counts with all its frames as lost. Seeded: the same numbers every time.
C/N0 is carrier power over noise density in dB-Hz. FM signals of unit power, no fading, ideal transmitter: a real radio will be worse."""
import argparse
import json
import os
import sys
from multiprocessing import Pool
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
import numpy as np  # noqa: E402

import hd_air as A  # noqa: E402
from m17link_hd import wire as W  # noqa: E402
from m17link_sdr.hd_rx import HdReceiver  # noqa: E402

FRAMES = 25


def listen(z):
    rx, ev = HdReceiver(48000, data=True), []
    for i in range(0, z.size, 4800):
        ev += rx.feed(z[i:i + 4800])
    return ev + rx.close()


def one(a):
    """-> (kind, cn0, cfo), found, frames right, frames wrong but accepted, voice bits wrong"""
    kind, cn0, cfo, s = a
    seed = 1000 * s + cn0 * 10 + kind
    if kind == 0:
        sym, sent = A.voice(FRAMES, seed)
        ev = listen(A.air([sym], cn0=cn0, cfo=cfo, seed=seed))
        got, late = [e["frames"] for e in ev if e["event"] == "voice"], any(e["event"] == "start" and e["late"] for e in ev)
        if late or len(got) != FRAMES:                       # joined or lost on the way: how many frames came, not which
            return a[:3], bool(got), sum(g is not None for g in got), 0, 0
        bad = [sum(bin(x ^ y).count("1") for p, q in zip(g, t) for x, y in zip(p, q)) for g, t in zip(got, sent) if g is not None]
        return a[:3], True, len(bad), 0, sum(bad)
    k, g = W.MCS[kind], np.random.default_rng(seed)
    m = W.Data(0x112233, 0xAABBCC, s, kind, 0, FRAMES, FRAMES * k, 7, {i: g.bytes(k) for i in range(FRAMES)})
    ev = [e for e in listen(A.air([A.data(m)], cn0=cn0, cfo=cfo, seed=seed)) if e["event"] == "data"]
    f = [m.frames[i] == p for e in ev for i, p in e["frames"].items()]
    return a[:3], bool(ev), sum(f), len(f) - sum(f), 0


def nothing(a):
    """Seconds without any HD signal -> events."""
    kind, s = a
    if kind == "noise":
        g = np.random.default_rng(s)
        z = (g.normal(0, 1, 48000 * 30) + 1j * g.normal(0, 1, 48000 * 30)).astype(np.complex64)
    else:
        z = A.air([{"kind": k, "text": f"M17 {s} " * 6} for k in ("sms", "vd_packet", "vd_stream") * 5], cn0=(None, 52, 48)[s % 3], seed=s)
    return kind, z.size / 48000, len(listen(z))


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--quick", action="store_true", help="about a minute")
    p.add_argument("--out", type=Path, default=A.ROOT / "docs/fp3/data/sdr_hd_sweep.json")
    a = p.parse_args()
    cn0s, cfos, n, m = ((45, 47, 49, 52), (0, 600), 6, 3) if a.quick else ((44, 45, 46, 47, 48, 49, 50, 52), (-600, 0, 600), 24, 12)
    with Pool(2) as pool:
        res = pool.map(one, [(k, c, f, s) for k in range(4) for c in cn0s for f in cfos for s in range(n)], chunksize=4)
        none = pool.map(nothing, [(k, s) for k in ("noise", "m17") for s in range(m)], chunksize=1)
    out = []
    for key in sorted({r[0] for r in res}):
        q = [r[1:] for r in res if r[0] == key]
        x = {"signal": "voice" if not key[0] else f"data rate {key[0]}", "cn0_dbhz": key[1], "cfo_hz": key[2], "found": round(sum(r[0] for r in q) / n, 3),
             "frames": round(sum(r[1] for r in q) / n / FRAMES, 3)}
        out.append(x | ({"wrong_accepted": sum(r[2] for r in q)} if key[0] else {"wrong_codec_bits_a_frame": round(sum(r[3] for r in q) / max(sum(r[1] for r in q), 1), 2)}))
    quiet = {k: {"seconds": round(sum(r[1] for r in none if r[0] == k), 1), "hd_events": sum(r[2] for r in none if r[0] == k)} for k in ("noise", "m17")}
    a.out.parent.mkdir(parents=True, exist_ok=True)
    head = {"label": "SYNTHETIC", "what": "sdr/benchmarks/hd_sweep.py" + (" --quick" if a.quick else ""), "receiver": "sdr/m17link_sdr/hd_rx.py", "rate_hz": 48000, "bursts_a_point": n,
            "frames_a_burst": FRAMES, "without_hd_signal": quiet}
    a.out.write_text(json.dumps(head, indent=1)[:-2] + ',\n "points": [\n  ' + ",\n  ".join(map(json.dumps, out)) + "\n ]\n}\n")
    print(json.dumps(quiet))
    for k in ("voice", "data rate 1", "data rate 2", "data rate 3"):
        for f in cfos:
            print(f"{k:12} CFO {f:+5d}  " + "  ".join(f"{x['cn0_dbhz']}: {x['found']:.2f}/{x['frames']:.2f}" for x in out if (x["signal"], x["cfo_hz"]) == (k, f)))
    return 1 if any(q["hd_events"] for q in quiet.values()) or any(x.get("wrong_accepted") for x in out) else 0


if __name__ == "__main__":
    sys.exit(main())
