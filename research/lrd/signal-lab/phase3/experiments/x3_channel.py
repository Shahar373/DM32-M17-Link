# SPDX-License-Identifier: MIT
"""The compact C receiver on faulty hardware and on moving stations. One burst of 448 bits, blind, K = 9 with 64 rows. SIMULATION: every fault is an assumption.
x3_channel.py hardware [n] [pattern]  -> hardware.csv
x3_channel.py strong                  -> strong.csv: from the threshold to 100 dB-Hz"""
import re
import sys
import time

from sim import B, FORMATS, H, MAIN, R, X, curve, mode, np, receive, run, save, show, spread, wave

HW, M = H.Hw, mode(*MAIN)
STOP = dict(up=0)                                       # sim.stopped(): no finite internal rate
# name: (the radio, more of the channel, what the receiver was told)
CASES = {
    "phase 1 radio": (None, {}, {}),
    "discriminator, no fault": (HW(**STOP), {}, {}),
    "stops at 300 kHz": (HW(limit_hz=300e3, **STOP), {}, {}),
    "stops at 100 kHz": (HW(limit_hz=100e3, **STOP), {}, {}),
    "stops at 50 kHz": (HW(limit_hz=50e3, **STOP), {}, {}),
    "stops at 20 kHz": (HW(limit_hz=20e3, **STOP), {}, {}),
    "bends at 100 kHz": (HW(soft_hz=100e3), {}, {}),
    "high-pass 0.03 Hz": (HW(up=8, hp_hz=.03), {}, {}),
    "high-pass 0.1 Hz": (HW(up=8, hp_hz=.1), {}, {}),
    "high-pass 0.3 Hz": (HW(up=8, hp_hz=.3), {}, {}),
    "high-pass 1 Hz": (HW(up=8, hp_hz=1.), {}, {}),
    "high-pass 0.3 Hz, known": (HW(up=8, hp_hz=.3), {}, dict(hp_hz=.3)),
    "high-pass 1 Hz, known": (HW(up=8, hp_hz=1.), {}, dict(hp_hz=1.)),
    "high-pass 1 Hz, known 10 % wrong": (HW(up=8, hp_hz=1.), {}, dict(hp_hz=1.1)),
    "high-pass 5 Hz, known": (HW(up=8, hp_hz=5.), {}, dict(hp_hz=5.)),
    "AFC 0.1 Hz": (HW(up=8, afc_hz=.1), {}, {}),
    "AFC 1 Hz": (HW(up=8, afc_hz=1.), {}, {}),
    "gain 2 % high": (HW(up=8, counts=5.8 * 1.02), {}, {}),
    "gain 5 % high": (HW(up=8, counts=5.8 * 1.05), {}, {}),
    "gain 5 % low": (HW(up=8, counts=5.8 * .95), {}, {}),
    "gain 10 % high": (HW(up=8, counts=5.8 * 1.10), {}, {}),
    "drift 5 Hz/s": (None, dict(drift=5.), {}),
    "drift 15 Hz/s": (None, dict(drift=15.), {}),
    "phase noise 1 rad2/s": (None, dict(pn=1.), {}),
    "phase noise 5 rad2/s": (None, dict(pn=5.), {}),
    "constant 500 Hz": (HW(up=8, offset_hz=500.), {}, {}),
    "filter 3.0 kHz": (HW(up=8, half_hz=3000.), {}, {}),
    "filter 1.7 kHz": (HW(up=8, half_hz=1700.), dict(cfo=300.), {}),
    "clips at 2.8 kHz": (HW(up=8, clip=int(2800 * 5.8)), {}, {}),
    "clips at 5.6 kHz": (HW(up=8, clip=int(5600 * 5.8)), {}, {}),
}


def job(a):
    name, cn0, seed = a
    hw, more, told = CASES[name]
    r = np.random.default_rng([seed, int(round(10 * cn0)), 3])
    pair, msg = int(r.integers(1, 1 << 24)), int(r.integers(256))
    info = r.integers(0, 2, 424).astype(np.uint8)
    t = B.tones(FORMATS, 3, info, pair, msg)
    sp = {**spread(r, cfo=more.get("cfo", 1000.)), **{k: v for k, v in more.items() if k not in ("cfo", "pn")}}
    z = wave(t)
    if more.get("pn"):                                                     # both oscillators together: a random walk of the phase, so many rad2 a second
        z = z * np.exp(1j * np.cumsum(r.normal(0, np.sqrt(more["pn"] / R.FS), z.size)))
    x = receive(R.Channel(cn0, **sp).apply(z, r, 1., .4), hw, r)
    rx = B.Rx(FORMATS, **told)
    e = rx.feed(np.r_[x, np.zeros(3000, np.int16)])
    return any(q.what == 1 and abs(q.start - 23360) < 200 for q in e), any(q.what == 2 and (i := rx.info(q, pair)) is not None and (i == info).all() for q in e)


def ladder(name):
    """Levels to try: wide steps first is not worth its complexity; the bad cases need higher ones"""
    if name in ("stops at 50 kHz", "stops at 100 kHz", "bends at 100 kHz", "high-pass 0.3 Hz", "gain 10 % high", "high-pass 1 Hz, known 10 % wrong", "high-pass 5 Hz, known", "gain 5 % high", "gain 5 % low", "high-pass 0.1 Hz", "AFC 0.1 Hz", "drift 15 Hz/s", "phase noise 5 rad2/s"):
        return (21, 22.5, 24, 25.5, 27, 29, 31, 34)
    if name in ("stops at 20 kHz", "clips at 2.8 kHz", "high-pass 1 Hz", "AFC 1 Hz"):
        return (24, 27, 30, 33, 36, 40, 45, 60)
    return (20.4, 21.2, 22, 22.8, 24, 26)


if __name__ == "__main__":
    t0 = time.time()
    if sys.argv[1] == "strong":
        rows, n = [], int(sys.argv[2]) if len(sys.argv) > 2 else 40
        jobs = [("phase 1 radio", c, s) for c in (24, 30, 40, 50, 60, 70, 80, 100) for s in range(n)]
        o = run(job, jobs, 4)
        for c in sorted({j[1] for j in jobs}):
            q = np.mean([x for j, x in zip(jobs, o) if j[1] == c], 0)
            rows.append(dict(cn0_dbhz=c, found=q[0], decoded=q[1], runs=n))
        save("strong", rows, t0, seeds=f"0..{n - 1}")
        show(rows)
        sys.exit()
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 60
    names = [k for k in CASES if len(sys.argv) < 4 or re.search(sys.argv[3], k)]
    jobs = [(k, c, s) for k in names for c in ladder(k) for s in range(n)]
    o, rows = run(job, jobs, 4), []
    for k in names:
        p = {c: np.mean([x for j, x in zip(jobs, o) if j[:2] == (k, c)], 0) for c in ladder(k)}
        th = curve(list(p), [x[1] for x in p.values()], n)
        rows += [dict(case=k, cn0_dbhz=c, found=x[0], decoded=x[1], runs=n, decoded90_dbhz=th[0], lo=th[1], hi=th[2]) for c, x in p.items()]
    save("hardware" if len(names) == len(CASES) else "hardware_part", rows, t0, seeds=f"0..{n - 1}")
    for k in names:
        q = [r for r in rows if r["case"] == k]
        show([dict(case=k, decoded90=q[0]["decoded90_dbhz"], lo=q[0]["lo"], hi=q[0]["hi"], best=max(r["decoded"] for r in q))])
