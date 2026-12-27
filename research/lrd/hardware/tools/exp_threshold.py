# SPDX-License-Identifier: MIT
"""E1: what a slow symbol gains in each kind of receiver behind the DM-32UV's discriminator. SYNTHETIC.

  python tools/exp_threshold.py [quick]     writes results/threshold.json
"""
import json, os, sys
from multiprocessing import Pool
import numpy as np
from scipy import signal as ss
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import path_model as pm

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RX = ("discriminator", "rebuilt_raw", "rebuilt_scaled", "rebuilt_level", "iq")
LOW_GAIN = 10 ** (.8 / 20)      # response at 10 Hz against 1 kHz
RATES = [4800, 2400, 1200, 600, 300, 150, 75, 50, 25, 12.5]
GRAY = np.array([0, 1, 3, 2])


def ber(args):
    """Bit error rates of all receivers for one signal and one C/N0."""
    c = dict(rate=50, m=4, dev=300, cn0=30, edge=3750, nsym=600, seed=1, offset=0.0, gain=.5, scale_err=0.0,
             hp=0.0, undo=0.0, clip=True, flat=False, skirt=1.5, adc=0.0)
    c.update(args)
    rng = np.random.default_rng([c["seed"], int(c["rate"] * 10), int(c["cn0"] * 10), c["m"], int(c["dev"])])
    m, n = c["m"], c["nsym"]
    tones = np.linspace(-c["dev"], c["dev"], m)
    s = rng.integers(0, m, n + 4)
    sps = round(pm.FS / c["rate"]); fr = pm.FT if pm.FT % c["rate"] == 0 else 3 * pm.FT; spt = round(fr / c["rate"]); pad = 2 * spt
    x = pm.cpfsk(tones[s] + c["offset"], sps)
    x = pm.if_filter(pm.add_noise(x, c["cn0"], rng), c["edge"], c["skirt"])
    k = pm.firmware_samples(pm.discriminator(x), c["gain"], c["clip"], c["flat"], c["hp"], c["adc"], rng)
    if c["undo"]:                        # put back what a first-order high-pass took, its corner taken as undo
        b, a = ss.butter(1, c["undo"], "high", fs=pm.FT)
        k = ss.lfilter(a, b, k)
    if fr != pm.FT:                     # a rate that does not divide 8 kHz: resample, as the firmware does
        k = ss.resample_poly(k, 3, 1)
    ref = s[2:-2]
    out = {}
    def score(name, dec):
        e = GRAY[dec] ^ GRAY[ref] if m == 4 else dec ^ ref
        out[name] = float(np.sum((e & 1) + (e >> 1)) / (n * (2 if m == 4 else 1)))
    mean = pm.symbol_means(k, spt, n, c["gain"], pad) - c["offset"]
    score("discriminator", np.argmin(np.abs(mean[:, None] - tones), 1))
    t = tones + c["offset"]
    scale = pm.COUNTS_PER_HZ * (1 + c["scale_err"])
    def rebuilt(name, k, scale):
        score(name, np.argmax(pm.tone_energies(pm.rebuilt_iq(k, c["gain"], scale, fr), t, spt, n, fr, pad), 1))
    rebuilt("rebuilt_raw", k, scale)
    rebuilt("rebuilt_scaled", k, scale * (1 if c["flat"] else LOW_GAIN))
    rebuilt("rebuilt_level", k if c["flat"] else pm.level_audio(k, fs=fr), scale)
    iq = x[::pm.FS // fr]
    score("iq", np.argmax(pm.tone_energies(iq, t, spt, n, fr, pad), 1))
    return c, out


def curve(pool, cfgs, cn0s, seeds):
    """Mean BER by receiver for each configuration: arrays over cn0s."""
    jobs = [dict(c, cn0=float(q), seed=s) for c in cfgs for q in cn0s for s in range(seeds)]
    res = pool.map(ber, jobs, chunksize=2)
    out = []
    for i, c in enumerate(cfgs):
        d = {}
        for r in RX:
            v = [x[1][r] for x in res[i * len(cn0s) * seeds:(i + 1) * len(cn0s) * seeds]]
            d[r] = np.array(v).reshape(len(cn0s), seeds).mean(1)
        out.append(d)
    return out


def needed(cn0s, b, target):
    """C/N0 where the error rate falls under the target for good (log interpolation); None if it never does."""
    b = np.maximum(b, 1e-5)
    above = np.nonzero(b > target)[0]
    if len(above) == 0:
        return None
    i = above[-1]
    if i + 1 >= len(b):
        return None
    a, z = np.log(b[i]), np.log(b[i + 1])
    return round(float(cn0s[i] + (a - np.log(target)) / (a - z) * (cn0s[i + 1] - cn0s[i])), 1)


def main():
    quick = "quick" in sys.argv
    cn0s = np.arange(14, 55, 2.0)
    ns = lambda r: max(150, min(3000, int(r * 6)))
    seeds = 1 if quick else 4
    cfg = []
    for m in (2, 4):
        for r in RATES:
            for dev in sorted({max(100, round(r * (m - 1) / 2 / 25) * 25), 300, 1000, 2400}):
                if 2 * dev / (m - 1) < r * .99:
                    continue
                for edge in (3750, 1700):
                    if dev + r / 2 > edge * 1.1:
                        continue
                    cfg.append(dict(rate=r, m=m, dev=dev, edge=edge, nsym=ns(r)))
    with Pool() as pool:
        cur = curve(pool, cfg, cn0s, seeds)
    rows = []
    for c, d in zip(cfg, cur):
        row = {k: c[k] for k in ("rate", "m", "dev", "edge")}
        row["bits_per_s"] = c["rate"] * (2 if c["m"] == 4 else 1)
        for r, b in d.items():
            row[r] = {"ber5": needed(cn0s, b, .05), "ber1": needed(cn0s, b, .01)}
        rows.append(row)
    json.dump({"label": "SYNTHETIC", "unit": "C/N0 in dB-Hz for a raw bit error rate of 5 % / 1 %", "rows": rows},
              open(os.path.join(HERE, "results", "threshold.json"), "w"), indent=1)
    for r in rows:
        print(f'{r["m"]}FSK {r["rate"]:7} dev {r["dev"]:5} IF {r["edge"]:5} | ' +
              " | ".join(f'{k[-6:]} {r[k]["ber5"]} {r[k]["ber1"]}' for k in RX))


if __name__ == "__main__":
    main()
