#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""HD DATA through the FP3 laboratory firmware's own receive chain (libhdlab.so) against carrier-to-noise and carrier offset. SIMULATION: samples, no
radio. One burst of 88 frames per point and seed; counted are bursts with a readable header and frames whose own CRC is right, as the computer on the
serial port gets them. The model column is the HD DATA study's receiver (hddata/bench/iqmodel.py), which knows timing and frame borders.

  python tools/fp3/hd_data_sweep.py [--seeds 12] --out docs/fp3/data/hd_data_firmware.json"""
import argparse
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tests/fp3"), str(ROOT / "hddata/bench")]
import conftest  # noqa: E402,F401
import numpy as np  # noqa: E402

CN0 = (45, 46, 47, 48, 49, 50, 52, 55, 60)
CFO = (-1200, -1000, -800, -600, 0, 600, 800, 1000, 1200)


def one(job):
    from iqmodel import quantise, soft
    from m17link_hd import rawif
    from m17link_hd import wire as W
    from radio import Radio, signal
    from test_firmware_hd import attach, bursts, feed
    mcs, cn0, cfo, seed = job
    n, g = W.MCS[mcs], np.random.default_rng([seed, mcs])
    m = W.Data(9, 5, seed, mcs, 0, 88, 88 * n, 7, {i: g.bytes(n) for i in range(88)})
    r = Radio(5)
    _, s, got, _ = attach(r)
    feed(r, s, signal(m, cn0=cn0, cfo=cfo, seed=seed))
    b = max((len(d.frames) for d in bursts(got, 5)), default=None)
    r.done()
    k = None
    if cfo == 0:
        d = W.decode_burst([(k, quantise(x, 4)) for k, x in soft(W.encode(m), cn0, np.random.default_rng(seed))], 5)
        k = len(d.frames) if d else 0
    assert rawif.HOST_RADIO_TX_ENABLED is False
    return b, k


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--seeds", type=int, default=12)
    a.add_argument("--out", required=True)
    a = a.parse_args()
    points = [(m, c, 0) for m in (1, 2, 3) for c in CN0] + [(2, 55, f) for f in CFO if f]
    jobs = [(*p, s) for p in points for s in range(a.seeds)]
    with ProcessPoolExecutor(3) as ex:
        res = list(ex.map(one, jobs, chunksize=4))
    rows = []
    for i, (m, c, f) in enumerate(points):
        x = res[i * a.seeds:(i + 1) * a.seeds]
        heard = [b for b, _ in x if b is not None]
        rows.append({"rate": m, "cn0_dbhz": c, "offset_hz": f, "bursts": a.seeds, "header_read": len(heard),
                     "frames_right_of_all": round(sum(heard) / 88 / a.seeds, 4), "frames_right_when_header_read": round(sum(heard) / 88 / len(heard), 4) if heard else None,
                     "model_frames_right": round(sum(k for _, k in x) / 88 / a.seeds, 4) if f == 0 else None})
        print(rows[-1])
    Path(a.out).write_text(json.dumps({"label": "SIMULATION", "what": __doc__.split("\n\n")[0], "rows": rows}, indent=1) + "\n")


if __name__ == "__main__":
    main()
