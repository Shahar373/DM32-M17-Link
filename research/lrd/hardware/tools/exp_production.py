# SPDX-License-Identifier: MIT
"""E3: the firmware's own receiver, unchanged, on the modeled path. HOST code, SYNTHETIC signal.

  python tools/exp_production.py [quick]    writes results/production.json
a  which symbol rates it takes                          b  M17 packet frames: sliced bits against the soft values it drops
c  slow 2-FSK through it, and long runs of one symbol    d  false M17 calls from noise and from slow tones
"""
import json, os, sys
from multiprocessing import Pool
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import path_model as pm, prodmodem as P

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SYNC = np.array([1, 1, 1, 1, 3, 3, 1, 3])       # M17's stream word: all outer, used as the sync of the slow test profile


def receive(freq_hz, cn0, rng, edge=3750, gain=.5):
    x = np.exp(2j * np.pi * np.cumsum(freq_hz) / pm.FS)
    return pm.firmware_samples(pm.discriminator(pm.if_filter(pm.add_noise(x, cn0, rng), edge)), gain)


def frames(a):
    cn0, edge, seed = a
    rng = np.random.default_rng([seed, int(cn0 * 10), edge])
    data = rng.integers(0, 256, 25)
    pre = np.tile([1, 3], 96)
    one = np.r_[[1, 3, 1, 1, 3, 3, 3, 3], P.packet_payload(data)]
    n = 100
    k = receive(pm.chip_tx(P.LEVEL[np.r_[pre, np.tile(one, n), pre]], 2400), cn0, rng, edge)
    a = P.frames(k, data)
    return [n] + a + P.frames(k, data, limit=32)[2:]


def slow(a):
    rate, dev, cn0, seed = a
    rng = np.random.default_rng([seed, rate, int(cn0 * 10), int(dev)])
    d = np.where(rng.random(1200) < .5, 1, 3)
    lead = np.tile([1, 3], 40)
    s = np.r_[lead, SYNC, d, lead, lead]
    rep = 4800 // rate
    k = receive(pm.chip_tx(P.LEVEL[s], dev, rep), cn0, rng)
    v, syncs, at = P.soft(rate, 2, SYNC, k)
    if at < 0 or at + 8 + len(d) > len(v):
        return .5
    return float(np.mean((v[at + 8:at + 8 + len(d)] >= 0) != (d == 1)))


def runs(a):
    rate, n = a
    rng = np.random.default_rng(5)
    s = np.r_[np.tile([1, 3], 40), SYNC, np.full(n, 1), np.tile([1, 3], 80)]
    v, _, at = P.soft(rate, 2, SYNC, receive(pm.chip_tx(P.LEVEL[s], 2400, 4800 // rate), 80, rng))
    part = v[at + 8:at + 8 + n]
    return [int(np.median(part[:4])), int(np.median(part[-4:]))]


def false_calls(a):
    kind, rate, dev, cn0, minutes, seed = a
    rng = np.random.default_rng([seed, rate, dev, int(cn0) + 200])
    tot = dict.fromkeys(("locks", "rejects", "calls", "packets", "voice"), 0)
    for _ in range(minutes):
        n = 60 * pm.FS
        lv = np.array([-3, -1, 1, 3])[rng.integers(0, 4, 60 * rate + 1)] if rate else np.zeros(60 * 4800)
        f = pm.chip_tx(lv, dev, 4800 // rate if rate else 1)[:n]
        c = P.m17(receive(f, cn0 if rate else -100, rng))
        for k in tot:
            tot[k] += c[k]
    return tot


def main():
    quick = "quick" in sys.argv
    out = {"label": "HOST code, SYNTHETIC signal"}
    out["rates_taken"] = {str(r): [bool(P.fit(r, 2)), bool(P.fit(r, 4))] for r in (4800, 2400, 1600, 1200, 960, 800, 600, 480, 300, 150, 75, 50)}
    out["low_edge_hz_allowed"] = {f"{r}/{l}": max([lo for lo in range(0, 400) if P.fit(r, l, lo)]) for r in (4800, 1200) for l in (2, 4)}
    out["state_bytes_host_build"] = P.lib().h_state_bytes()
    seeds = 2 if quick else 10
    q = [42, 43, 44, 45, 46, 47, 48, 49, 50, 52]
    fj = [(c, e, s) for e in (3750, 3000) for c in q for s in range(seeds)]
    sq = [36, 38, 40, 42, 44, 46, 48]
    sj = [(r, d, c, s) for r in (2400, 1200, 800) for d in (1200, 2400) for c in sq for s in range(2 if quick else 6)]
    mins = 1 if quick else 6
    cj = [("noise", 0, 0, -100, mins, s) for s in range(4)] + \
         [("slow", r, d, c, mins, 9) for r in (1200, 600, 300, 150, 50) for d in (300, 1000, 2400) for c in (35, 60)]
    rj = [(r, n) for r in (2400, 1200, 800) for n in (16, 192, 960)]
    with Pool() as pool:
        fr, sr = pool.map(frames, fj, 1), pool.map(slow, sj, 1)
        out["constant_run_soft_first_last"] = {f"{r}x{n}": v for (r, n), v in
                                               zip(rj, pool.map(runs, rj))}
        cr = pool.map(false_calls, cj, 1)
    rows = {}
    for e in (3750, 3000):
        t = [np.sum([v for j, v in zip(fj, fr) if j[:2] == (c, e)], 0) for c in q]
        rows[str(e)] = [dict(cn0=c, sent=int(a[0]), sync_found=int(a[1]), hard=int(a[2]), soft=int(a[3]), soft_limited=int(a[4])) for c, a in zip(q, t)]
    out["packet_frames"] = rows
    out["slow_2fsk_ber"] = {f"{r}/s D {d}": {str(c): round(float(np.mean([v for j, v in zip(sj, sr) if j[:3] == (r, d, c)])), 4) for c in sq}
                            for r in (2400, 1200, 800) for d in (1200, 2400)}
    noise = [v for j, v in zip(cj, cr) if j[0] == "noise"]
    out["false_calls"] = [dict(signal="noise", minutes=4 * mins, **{k: sum(v[k] for v in noise) for k in noise[0]})] + \
        [dict(signal=f"4-FSK {j[1]}/s D {j[2]} Hz at {j[3]} dB-Hz", minutes=mins, **v) for j, v in zip(cj, cr) if j[0] == "slow"]
    json.dump(out, open(os.path.join(HERE, "results", "production.json"), "w"), indent=1)
    print(json.dumps(out, indent=None).replace("}, {", "},\n {").replace('], "', '],\n "').replace('}, "', '},\n "'))


if __name__ == "__main__":
    main()
