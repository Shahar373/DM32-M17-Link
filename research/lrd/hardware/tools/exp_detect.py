# SPDX-License-Identifier: MIT
"""E4: finding a slow-FSK transmission by its 16-symbol sync, carrier within +-900 Hz, time unknown. SYNTHETIC.

  python tools/exp_detect.py [quick]        writes results/detect.json
The detector is the fixed-point prototype. The limit is set on noise; other signals are then tried against it.
"""
import json, os, sys
from multiprocessing import Pool
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import path_model as pm, detector as D

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RATES, DEV, EDGE = (80, 50), 300, 1700
SHARES = (128, 160, 176) # of 255: the pattern's least part of the energy in the four tones; the first is used for the limits
SHARE = SHARES[0]
KEYED = 1.5              # s: a keyed signal is on for the second half of each such period


def counts(x, cn0, rng, edge=EDGE):
    return pm.firmware_samples(pm.discriminator(pm.if_filter(pm.add_noise(x, cn0, rng), edge)), .5)


def other(kind, n, rng):
    """n samples of what else may be on the channel; None is noise alone."""
    if kind == "noise":
        return np.zeros(n)
    if kind.endswith(" keyed"):
        return other(kind[:-6], n, rng) * (np.arange(n) % int(KEYED * pm.FS) >= KEYED * pm.FS / 2)
    if kind == "carrier":
        return np.exp(2j * np.pi * 137.0 * np.arange(n) / pm.FS)
    if kind == "M17 4FSK":
        f = pm.chip_tx(np.array([-3, -1, 1, 3])[rng.integers(0, 4, n // 10 + 1)], 2400)[:n]
    if kind == "slow 4-FSK data":
        f = np.repeat(np.linspace(-DEV, DEV, 4)[rng.integers(0, 4, n // 600 + 1)], 600)[:n]
    if kind == "FM speech-like":          # noise under 300-3000 Hz with syllables, 2.5 kHz deviation
        from scipy import signal as ss
        v = ss.sosfilt(ss.butter(2, [300, 2500], "band", fs=pm.FS, output="sos"), rng.standard_normal(n))
        f = v / v.std() * 900 * (1 + np.sin(2 * np.pi * 3 * np.arange(n) / pm.FS)) / 1.5
    return np.exp(2j * np.pi * np.cumsum(f) / pm.FS)


def quiet(a):
    kind, cn0, minutes, sub, edge, seed = a
    rng = np.random.default_rng([seed, len(kind), edge])
    out = {r: [] for r in RATES}
    for _ in range(minutes):
        k = counts(other(kind, 60 * pm.FS, rng), cn0, rng, edge)
        for r in RATES:
            out[r].append(D.run(k, r, DEV, sub=sub)[int(20 * 8000 / r / 256):][:, [0, 3]])
    return {r: np.concatenate(v) for r, v in out.items()}


def tries(a):
    """Best score within half a symbol of the true end and 50 Hz of the true carrier, for n syncs."""
    rate, cn0, sub, edge, n, seed = a
    rng = np.random.default_rng([seed, rate, int(cn0 * 10), edge])
    sps, pat, res = pm.FS // rate, np.linspace(-DEV, DEV, 4)[list(D.pattern()[1])], []
    for _ in range(n):
        off, lead = rng.uniform(-900, 900), int(rng.integers(8000, 12000))
        x = np.concatenate([np.zeros(lead), pm.cpfsk(pat + off, sps), np.zeros(6000)])
        b = D.run(counts(x, cn0, rng, edge), rate, DEV, sub=sub, block=16)
        end = (lead + 16 * sps) / 6
        ok = (abs(b[:, 2] - end) < 4000 / rate + 16) & (abs(b[:, 1] - off) < 50)
        res.append([int(np.max(b[:, 0] * (ok & (b[:, 3] >= s)))) for s in SHARES])
    return res


def limit(v, per_hour):
    """Score passed per_hour times an hour: read off the noise, or its exponential tail carried on."""
    h, top = len(v) * .032 / 3600, np.sort(v)[::-1]
    n = max(20, len(v) // 2000)
    slope = np.mean(top[:n] - top[n])
    return float(top[n] + slope * np.log(n / h / per_hour))


def main():
    quick = "quick" in sys.argv
    minutes = 4 if quick else 15
    out = {"label": "SYNTHETIC signal, fixed-point prototype", "pattern_worst_self_hits_of_16": int(D.pattern()[0]), "pattern": D.pattern()[1],
           "tone_spacing_hz": 2 * DEV / 3, "rows": []}
    kinds = ["carrier keyed", "M17 4FSK keyed", "carrier", "M17 4FSK", "slow 4-FSK data", "FM speech-like"]
    setups = [(4, 1700), (2, 1700), (4, 3750)]
    q = np.arange(20, 33, 1.0)
    with Pool() as pool:
        nz = [("noise", 0, minutes, s, e, i) for s, e in setups for i in range(8)]
        nr = pool.map(quiet, nz, 1)
        tj = [(r, c, s, e, 25, i) for r in RATES for s, e in setups for c in q for i in range(1 if quick else 8)]
        tr = pool.map(tries, tj, 1)
        oj = [(k, c, max(1, minutes // 2), 4, 1700, 5) for k in kinds for c in (35, 60)]
        oth = pool.map(quiet, oj, 1)
    for r in RATES:
        for s, e in setups:
            v = np.concatenate([x[r] for j, x in zip(nz, nr) if j[3:5] == (s, e)])
            v = np.where(v[:, 1] >= SHARE, v[:, 0], 0)
            lim = {n: limit(v, p) for n, p in (("1 an hour", 1), ("1 a day", 1 / 24), ("1 a month", 1 / 720))}
            row = dict(rate=r, spectra_a_symbol=s, if_edge=e, noise_hours=round(len(v) * .032 / 3600, 2), noise_top=int(v.max()), full=D.FULL,
                       limits={k: round(x) for k, x in lim.items()}, found={})
            for name, l in lim.items():
                p = [np.mean(np.concatenate([x for j, x in zip(tj, tr) if j[:4] == (r, c, s, e)])[:, 0] > l) for c in q]
                i = np.nonzero(np.array(p) < .9)[0]
                row["found"][name] = {"cn0_for_90": None if len(i) and i[-1] + 1 >= len(q) else
                                      round(float(q[i[-1]] + (.9 - p[i[-1]]) / (p[i[-1] + 1] - p[i[-1]])), 1) if len(i) else float(q[0]),
                                      "by_cn0": {str(c): round(float(x), 2) for c, x in zip(q, p)}}
            if (s, e) == (4, 1700):
                row["others_top_score"] = {f"{j[0]} at {j[1]} dB-Hz": int(np.max(x[r][:, 0] * (x[r][:, 1] >= SHARE))) for j, x in zip(oj, oth)}
                row["others_top_score_without_the_share_check"] = {f"{j[0]} at {j[1]} dB-Hz": int(x[r][:, 0].max()) for j, x in zip(oj, oth)}
                row["others_minutes"] = oj[0][2]
                day, blocks = lim["1 a day"], int(KEYED / .032)
                row["at_1_a_day"] = {}
                for i, sh in enumerate(SHARES):
                    p = [round(float(np.mean(np.concatenate([x for j, x in zip(tj, tr) if j[:4] == (r, c, s, e)])[:, i] > day)), 2) for c in q]
                    hits = {}
                    for j, x in zip(oj, oth):
                        if j[0].endswith("keyed"):
                            h = np.nonzero((x[r][:, 0] > day) & (x[r][:, 1] >= sh))[0]
                            hits[f"{j[0]} at {j[1]} dB-Hz"] = round(len(np.unique(h // blocks)) / (len(x[r]) / blocks), 3)
                    row["at_1_a_day"][f"share {sh}"] = {"found_by_cn0": dict(zip(map(str, q), p)), "part_of_key_ups_that_hit": hits}
            out["rows"].append(row)
    json.dump(out, open(os.path.join(HERE, "results", "detect.json"), "w"), indent=1)
    for r in out["rows"]:
        print({k: v for k, v in r.items() if k != "found"}, {k: v["cn0_for_90"] for k, v in r["found"].items()})


if __name__ == "__main__":
    main()
