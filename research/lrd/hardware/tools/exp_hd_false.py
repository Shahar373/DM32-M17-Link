# SPDX-License-Identifier: MIT
"""E7: does a slow signal open an HD call? The firmware's own HD receiver, unmodified. HOST code, SYNTHETIC signal.

  python tools/exp_hd_false.py [quick]          writes results/hd_false.json
"""
import ctypes as C, functools, json, os, subprocess, sys
from multiprocessing import Pool
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import path_model as pm, prodmodem as P
from exp_production import receive

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAMES = ("hd_calls", "m17_calls", "voice_frames_refused", "silent_openings", "headers_failed", "halves_held")
SRC = P.SRC + ["m17hd/m17hd_air.c", "m17hd/m17hd_rx.c", "m17hd/m17hd_code.c", "m17hd/m17hd_frame.c"]


@functools.cache
def lib():
    so, core = os.path.join(HERE, "build", f"hd{os.getpid()}.so"), os.path.join(P.TREE, "core")
    os.makedirs(os.path.dirname(so), exist_ok=True)
    subprocess.run(["cc", "-shared", "-fPIC", "-O2", "-std=gnu11", "-w", "-DCONFIG_M17=1", "-DCONFIG_M17_PACKET=1", "-DCONFIG_M17LINK_HD_RX=1", "-DCONFIG_M17LINK_HD_SELF=1",
                    "-I" + core, "-I" + os.path.join(core, "m17"), "-I" + os.path.join(P.TREE, "hal"), "-I" + os.path.join(P.TREE, "drivers"),
                    "-o", so, os.path.join(HERE, "native", "hdharness.c")] + [os.path.join(core, s) for s in SRC], check=True)
    x = C.CDLL(so)
    os.unlink(so)
    return x


def run(counts):
    k, o = P.i16(counts), (C.c_int32 * 6)()
    lib().h_hd(k.ctypes.data_as(C.c_void_p), len(k), o)
    return dict(zip(NAMES, o))


def header():
    o = np.zeros(192, np.int8)
    lib().h_hd_header(o.ctypes.data_as(C.c_void_p))
    return np.sign(o) * np.where(np.abs(o.astype(int)) > np.abs(o.astype(int)).max() * 2 / 3, 3, 1)


def job(a):
    levels, rate, dev, cn0, minutes, seed = a
    rng, tot = np.random.default_rng([seed, levels, rate, dev, cn0 + 200]), dict.fromkeys(NAMES, 0)
    for _ in range(minutes):
        lv = np.array([-3, -1, 1, 3] if levels == 4 else [-3, 3])[rng.integers(0, levels, 60 * rate + 1)] if rate else np.zeros(60 * 4800)
        f = pm.chip_tx(lv, dev, 4800 // rate if rate else 1)[:60 * pm.FS]
        for k, v in run(receive(f, cn0, rng)).items():
            tot[k] += v
    return tot


def main():
    minutes = 1 if "quick" in sys.argv else 15
    control = run(receive(np.r_[np.zeros(9600), pm.chip_tx(np.tile(header(), 2), 2400), np.zeros(9600)], 60, np.random.default_rng(1)))
    out = {"label": "HOST code, SYNTHETIC signal", "control_true_header_twice": control, "rows": []}
    jobs = [(4, 0, 2400, -100, minutes, i) for i in range(8)]
    jobs += [(m, r, d, c, minutes, 0) for m in (4, 2) for r in (1200, 300, 160, 80, 50) for d in (300, 1000, 2400) for c in (35, 60) if d >= 450 or r < 300]
    with Pool() as pool:
        res = pool.map(job, jobs, 1)
    keys = {}
    for j, v in zip(jobs, res):
        k = "noise" if not j[1] else f"{j[0]}-FSK, D {j[2]} Hz"
        t = keys.setdefault(k, dict.fromkeys(("minutes",) + NAMES, 0))
        t["minutes"] += minutes
        for n in NAMES:
            t[n] += v[n]
    out["rows"] = [dict(signal=k, **v) for k, v in keys.items()]
    json.dump(out, open(os.path.join(HERE, "results", "hd_false.json"), "w"), indent=1)
    print(control, *out["rows"], sep="\n")


if __name__ == "__main__":
    main()
