# SPDX-License-Identifier: MIT
"""E5: slow 4-FSK from the transmit chip's own symbols to decided bits, nothing known at the receiver but the sync. SYNTHETIC.

  python tools/exp_link.py [quick]          writes results/link.json
Sent: each symbol repeated 4800/rate times through the chip's fixed pulse. Faults together: carrier off by up to +-900 Hz, clock
10 ppm fast, the copy's gain 2 % off, its measured low-end rise left in; then also a very low high-pass, which turns a
steady carrier offset into a drift. Received: the fixed-point sync
detector, a finer carrier from the sync, then noncoherent tone energies. Also the spectrum of what is sent.
"""
import json, os, sys
from multiprocessing import Pool
import numpy as np
from scipy import signal as ss
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import path_model as pm, detector as D
from exp_threshold import GRAY, LOW_GAIN, needed

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEV, SHARE = 300, 128
LIMIT = {(80, 1700): 231, (50, 1700): 133, (80, 3750): 144, (50, 3750): 93}        # about one false hit a day (detect.json)
PAT = np.array(D.pattern()[1])


def send(sym, rate, dev=DEV):
    return pm.chip_tx(np.array([-3, -1, 1, 3])[sym], dev, 4800 // rate)


def spectrum(rate, dev):
    rng = np.random.default_rng(3)
    x = np.exp(2j * np.pi * np.cumsum(send(rng.integers(0, 4, int(rate * 40)), rate, dev)) / pm.FS)
    f, p = ss.welch(x, pm.FS, nperseg=48000, return_onesided=False)
    o = np.argsort(f)
    c = np.cumsum(p[o]) / p.sum()
    w = f[o]
    return round(float(w[np.searchsorted(c, .995)] - w[np.searchsorted(c, .005)]))


def pulse_loss(rate):
    """Energy the tone filters lose because the chip rounds the steps between symbols, dB."""
    rng = np.random.default_rng(4)
    s, sps = rng.integers(0, 4, 400), pm.FS // rate
    x = np.exp(2j * np.pi * np.cumsum(send(s, rate)) / pm.FS)
    e = pm.tone_energies(x, np.linspace(-DEV, DEV, 4), sps, len(s), pm.FS)
    return round(float(10 * np.log10(np.mean(e[np.arange(len(s)), s]) / sps ** 2)), 2)


def link(a):
    rate, cn0, edge, n, seed, hp, offs, first = a
    rng = np.random.default_rng([seed, rate, int(cn0 * 10), edge])
    m, spt, hit, bad, bits = 120, pm.FT / rate, 0, 0, 0
    fine = 1 + 1e-5
    for _ in range(n):
        s = rng.integers(0, 4, m)
        lead = int(rng.integers(24000, 30000))
        f = np.concatenate([np.zeros(lead), send(np.r_[PAT, s], rate), np.zeros(24000)]) + rng.uniform(-offs, offs)
        x = np.exp(2j * np.pi * np.cumsum(f) / pm.FS)
        x = np.interp(np.arange(0, len(x) - 2, fine), np.arange(len(x)), x)          # the sender's clock is fast
        k = pm.firmware_samples(pm.discriminator(pm.if_filter(pm.add_noise(x, cn0, rng), edge)), .5 * 1.02, highpass_hz=hp)
        b = D.run(k, rate, DEV)
        ok = np.nonzero((b[:, 0] > LIMIT[rate, edge]) & (b[:, 3] >= SHARE) & (b[:, 2] > 17 * spt))[0]
        if not len(ok):
            continue
        if first == "first":                                                        # stay with the first hit's surroundings
            ok = ok[ok <= ok[0] + int(16 * spt / 256)]
            _, off, end, _ = b[ok[np.argmax(b[ok, 0])]]
        else:                                                                       # a clearly better one, later, starts again
            top = 0
            for i in ok:
                if b[i, 0] > 1.25 * top:
                    top, off, end, _ = b[i]
        z = pm.rebuilt_iq(k, .5, pm.COUNTS_PER_HZ * LOW_GAIN)
        best = (-1,)
        for t0 in end - 16 * spt + np.arange(-3, 4) * spt / 12:                      # finer time and carrier, on the sync alone
            i0 = np.round(t0 + np.arange(16) * spt).astype(int)
            if i0[0] < 0:
                continue
            seg = z[i0[:, None] + np.arange(int(spt))]
            for df in np.arange(-10, 11) * 7:                                          # the detector is up to 50 Hz off
                fr = np.linspace(-DEV, DEV, 4)[PAT] + off + df
                e = np.sum(np.abs(np.sum(seg * np.exp(-2j * np.pi * fr[:, None] * np.arange(int(spt)) / pm.FT), 1)) ** 2)
                best = max(best, (e, t0, off + df))
        _, t0, off = best
        if abs(t0 - lead / 6) > spt:
            continue
        hit += 1
        i0 = np.round(t0 + (16 + np.arange(m)) * spt).astype(int)
        if i0[-1] + spt >= len(z):
            continue
        e = np.abs(z[i0[:, None] + np.arange(int(spt))] @ np.exp(-2j * np.pi * np.outer(np.arange(int(spt)), np.linspace(-DEV, DEV, 4) + off) / pm.FT)) ** 2
        w = GRAY[np.argmax(e, 1)] ^ GRAY[s]
        bad += int(np.sum((w & 1) + (w >> 1)))
        bits += 2 * m
    return n, hit, bad, bits


def main():
    quick = "quick" in sys.argv
    q = np.arange(23, 40, 1.0)
    cases = [(r, e, 0, 900, "best") for r in (80, 50) for e in (1700, 3750)] + [(50, 1700, .03, 900, "best"), (50, 1700, .03, 100, "best"), (50, 1700, 0, 900, "first")]
    jobs = [(r, c, e, 10, i, h, o, w) for r, e, h, o, w in cases for c in q for i in range(2 if quick else 5)]
    with Pool() as pool:
        res = pool.map(link, jobs, 1)
    out = {"label": "SYNTHETIC", "signal": "4-FSK, D 300 Hz, sync of 16 symbols then 120", "rows": []}
    for case in cases:
        t = np.array([np.sum([v for j, v in zip(jobs, res) if j[1] == c and (j[0], j[2], *j[5:]) == case], 0) for c in q])
        b = np.where(t[:, 3] > 0, t[:, 2] / np.maximum(t[:, 3], 1), .5)
        out["rows"].append(dict(rate=case[0], if_edge=case[1], high_pass_hz=case[2], offset_up_to_hz=case[3], receiver_keeps=case[4], ber5=needed(q, b, .05), ber1=needed(q, b, .01),
                                missed10=needed(q, 1 - t[:, 1] / t[:, 0] + 1e-4, .1), by_cn0={str(c): [int(x) for x in v] for c, v in zip(q, t)}))
    out["occupied_99_percent_hz"] = {f"{r}/s D {d}": spectrum(r, d) for r, d in ((600, 900), (300, 450), (80, 300), (50, 300), (50, 100), (50, 2400))}
    out["pulse_loss_db"] = {str(r): pulse_loss(r) for r in (1200, 600, 300, 80, 50)}
    json.dump(out, open(os.path.join(HERE, "results", "link.json"), "w"), indent=1)
    for r in out["rows"]:
        print({k: v for k, v in r.items() if k != "by_cn0"})
    print(out["occupied_99_percent_hz"], out["pulse_loss_db"])


if __name__ == "__main__":
    main()
