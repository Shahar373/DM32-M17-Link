#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Golden vectors of the proposed long-range frame, the robust data frame and the controller, from the Python reference. The tests hold the C to them.
A proposal's vectors: no radio uses this format. usage: make.py [--check]"""
import json, sys
from pathlib import Path
import numpy as np
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import alink  # noqa: E402,F401
from alink.frames import FRAMES, DataFrame  # noqa: E402
from alink import policy as X  # noqa: E402


def dibits(b):
    return "".join(str(int(x)) for x in b[0::2] * 2 + b[1::2])


def build():
    r, F = np.random.default_rng(2401), FRAMES["mbe24r3"]
    lr = []
    for i in range(8):
        v = bytes(12) if i == 0 else b"\xff" * 12 if i == 1 else r.bytes(12)
        s = [0, 0xFFFF][i] if i < 2 else int(r.integers(1 << 16))
        b = F.bits(np.unpackbits(np.frombuffer(v, np.uint8)), np.unpackbits(np.array([s >> 8, s & 255], np.uint8)))[0]
        lr.append({"sig": f"{s:04x}", "voice": v.hex(), "dibits": dibits(b)})
    D, data = DataFrame(), []
    for i in range(4):
        p = r.bytes(7)
        data.append({"index": i, "session": "5a3c", "payload": p.hex(), "bits": "".join(map(str, D.bits(i, p, 0x5A3C).astype(int)))})
    # a conversation as the controller of architecture B sees it; times are multiples of 15 s, the step of the report's age
    P, ctl, t = X.Directional(X.Params()), [], 0
    for i in range(60):
        t += 15 * int(r.choice([1, 1, 1, 2, 4]))
        lost, holes = float(r.choice([0, 0, 0, .02, .06, .2])), bool(r.uniform() < .1)
        P.heard(X.Heard("LR", not holes, True, {"HD": lost, "LR": 0.}, 0, t))
        q = P.report(t + 15)
        ask = r.choice(["LR", "HD", ""])
        if ask:
            P.take(X.Report(str(ask), t), t)
        ctl.append({"t_s": t, "frames": 200, "hd_lost_256": round(lost * 200 * 256), "holes": holes, "want": q.want, "seq": q.seq, "peer_asks": str(ask), "send_20s_later": P.choose(t + 20)})
    return {"note": "proposal of session S5, SIMULATION only; dibits 0 1 2 3 = +1 +3 -1 -3", "lr_mbe2400": lr, "robust_data": data, "controller_b": ctl}


if __name__ == "__main__":
    f, x = HERE / "alink.json", json.dumps(build(), indent=1) + "\n"
    if "--check" in sys.argv:
        sys.exit(f.read_text() != x and "vectors differ")
    f.write_text(x)
