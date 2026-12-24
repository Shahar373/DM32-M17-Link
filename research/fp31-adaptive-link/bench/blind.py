#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Robust data with blind acquisition (alink/blind.py), against FP3's data and against the earlier receiver that was told where frames start.
SIMULATION. Parts:
  noise     inputs that hold no burst: openings per hour by threshold, frames accepted     -> results/blind_noise.csv
  bursts    single bursts: missed, wrong word, time to acquire, frames, text, position     -> results/blind_bursts.csv
  messages  whole exchanges with answers and repeats, equal tries and equal airtime        -> results/blind_messages.csv
usage: blind.py part [...]"""
import csv, sys, time
from multiprocessing import Pool
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import alink  # noqa: E402,F401
from alink import HERE, blind as B, data as FP, linkmodel as L, phy as P  # noqa: E402
from alink.traces import STEP_S  # noqa: E402

THR = (.30, .35, .40, .45)


def table(name, head, rows):
    with open(HERE / "results" / name, "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(head)
        w.writerows(rows)


def upper(k, n):
    from scipy.stats import beta
    return float(beta.ppf(.95, k + 1, n - k)) if n > k else 1.


# ---------------------------------------------------------------- nothing there
def quiet(a):
    kind, seed = a
    r, sec = np.random.default_rng([seed, 41, sum(map(ord, kind))]), 60
    c = float(r.uniform(40, 55))
    if kind == "noise":
        x = P.signal(np.zeros(0), -20, r, lead=0., tail=sec)
    elif kind == "random four-level symbols":
        x = P.signal(r.choice([-3., -1., 1., 3.], 4800 * sec), c, r, lead=0., tail=0.)
    elif kind == "random two-level symbols":
        x = P.signal(r.choice([-3., 3.], 4800 * sec), c, r, lead=0., tail=0.)
    elif kind == "FM speech-like tone sweep":
        t = np.arange(4800 * sec) / 4800
        f = np.interp(t, np.arange(0, sec + 1, .1), r.uniform(100, 1200, sec * 10 + 10))
        x = P.signal(3 * np.sin(2 * np.pi * np.cumsum(f) / 4800) * (1 + np.sin(2 * np.pi * 3 * t)) / 2, c, r, lead=0., tail=0.)
    else:
        x = np.concatenate([P.signal(P.call({"HD voice": "hd", "standard M17 voice": "std", "long-range voice": "mbe24r3"}[kind], 150, r)[0], c, r, lead=.0, tail=0.) for _ in range(sec // 6)])
    m, out = B.correlate(x).max(0), []
    for th in THR:                                  # openings, each a word long at least
        h, n, last = np.flatnonzero(m > th), 0, -10 ** 9
        for i in h:
            if i - last >= B.BLOCK:
                n, last = n + 1, i
        out.append(n)
    ev = B.receive(x, B.Rx(), thresh=.30)
    return kind, x.size / 8000, out, sum(len(e["frames"]) for e in ev), float(m.max())


def noise(minutes=120):
    kinds = ("noise", "random four-level symbols", "random two-level symbols", "FM speech-like tone sweep", "HD voice", "standard M17 voice", "long-range voice")
    acc = {k: [0., np.zeros(len(THR), int), 0, 0.] for k in kinds}
    with Pool(4) as p:
        for k, s, o, w, m in p.imap_unordered(quiet, [(k, i) for i in range(minutes) for k in kinds], chunksize=2):
            a = acc[k]
            a[0], a[1], a[2], a[3] = a[0] + s, a[1] + o, a[2] + w, max(a[3], m)
    from scipy.stats import chi2
    table("blind_noise.csv", ["input", "hours", "threshold", "openings", "openings_per_hour", "per_hour_upper95", "frames_accepted_at_0.30", "highest_correlation"],
          [[k, round(a[0] / 3600, 2), t, int(n), round(n / a[0] * 3600, 2), round(chi2.ppf(.95, 2 * n + 2) / 2 / a[0] * 3600, 2), a[2], round(a[3], 3)] for k, a in acc.items() for t, n in zip(THR, a[1])])


# ---------------------------------------------------------------- one burst
def ray(n, doppler, r, fs=48000):
    """Rayleigh fading, unit mean power, made slowly and interpolated."""
    m = np.arange(0, n + 480, 48) / fs
    a = 2 * np.pi * (np.arange(16) + r.uniform()) / 16
    z = np.exp(1j * (2 * np.pi * doppler * np.cos(a)[:, None] * m + r.uniform(0, 2 * np.pi, 16)[:, None])).sum(0) / 4
    i = np.arange(n) / 48
    return np.interp(i, np.arange(m.size), z.real) + 1j * np.interp(i, np.arange(m.size), z.imag)


CH = {"steady": 0., "fading 1 Hz": 1., "fading 10 Hz": 10.}


def one(a):
    ch, c, name, copies, seed = a
    r = np.random.default_rng([seed, int(c * 10), copies, list(B.WORDS).index(name), list(CH).index(ch), 51])
    n = B.WORDS[name]
    pay = [r.bytes(7) for _ in range(n)]
    s = B.burst(name, pay, copies)
    lead = .25 + r.uniform(0, .1)
    size = int((lead + s.size / 4800 + .2) * 48000) + 4800
    x = P.signal(s, c, r, lead=lead, tail=.1, cfo=r.uniform(-600, 600), ppm=r.uniform(-20, 20), gain=ray(size, CH[ch], r) if CH[ch] else None)
    ev = B.receive(x, B.Rx(), copies=copies)
    t0 = lead + 96 / 4800
    mine = [e for e in ev if e["word"] == name and min(abs(e["at"] - t0 - k * .04 * (n + 1)) for k in range(copies)) < .006]
    got = {}
    for e in mine:
        got.update(e["frames"])
    right = [got.get(i) == pay[i] for i in range(n)]
    bad = sum(e["frames"][i] != (pay[i] if e in mine else None) for e in ev for i in e["frames"])
    return a[:4], (not ev, not mine, any(e not in mine for e in ev), mine[0]["at"] + .04 - t0 if mine else np.nan, np.mean(right), all(right), bad,
                   next((e["done"] - lead for e in mine if e["whole"]), np.nan))


def bursts(seeds=120):
    lv = {"steady": (37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 48), "fading 1 Hz": (40, 42, 44, 46, 48, 50, 54), "fading 10 Hz": (40, 42, 44, 46, 48, 50, 54)}
    J = [(ch, c, w, k, s) for ch in CH for c in lv[ch] for w, ks in (("text0", (1, 2, 4)), ("pos0", (1, 4, 8)), ("ack", (4,))) for k in ks for s in range(seeds)]
    acc = {}
    with Pool(4) as p:
        for k, v in p.imap_unordered(one, J, chunksize=16):
            acc.setdefault(k, []).append(v)
    rows = []
    for k in sorted(acc, key=lambda k: (list(CH).index(k[0]), k[2], k[3], k[1])):
        v = np.array(acc[k], float)
        q = lambda c, p: round(float(np.nanquantile(v[:, c], p)), 3) if not np.isnan(v[:, c]).all() else ""      # noqa: E731, B023
        rows.append([k[0], k[1], k[2].rstrip("01"), k[3], round(B.airtime(k[2], k[3]), 3), len(v), round(v[:, 0].mean(), 4), round(v[:, 1].mean(), 4), round(upper(int(v[:, 1].sum()), len(v)), 4), int(v[:, 2].sum()),
                     q(3, .5), q(3, .95), round(v[:, 4].mean(), 4), round(v[:, 5].mean(), 4), int(v[:, 6].sum()), q(7, .5), q(7, .95)])
    table("blind_bursts.csv", ["channel", "cn0_dbhz", "message", "copies", "airtime_s", "bursts", "nothing_heard", "missed", "missed_upper95", "opened_on_something_else", "acquired_s_median", "acquired_s_p95",
                               "frames_right", "whole_message", "wrong_frames_accepted", "done_s_median", "done_s_p95"], rows)


# ---------------------------------------------------------------- whole exchanges
class Way:
    """One direction: a level and a fading path, as complex gain for the waveform and as C/N0 every 5 ms for the FP3 curves."""
    def __init__(self, level, doppler, r, secs):
        self.level = level
        z = ray(int(secs * 1000), doppler, r, 1000) if doppler else np.ones(int(secs * 1000), complex)
        self.z = z
        self.c = level + 10 * np.log10(np.maximum(np.abs(z[::5]) ** 2, 1e-6))

    def send(self, s, t, r, lead=.06):
        n = int((lead + s.size / 4800 + .08) * 48000) + 4800
        i = np.arange(n) / 48 + (t - lead) * 1000
        k = np.arange(self.z.size)
        return P.signal(s, self.level, r, lead=lead, tail=.04, cfo=self.cfo, ppm=self.ppm, gain=np.interp(i, k, self.z.real) + 1j * np.interp(i, k, self.z.imag))


def robust(fwd, back, name, r, tries):
    """-> per try: (delivered, confirmed, seconds to delivery, forward airtime, all airtime, clock at the end)"""
    n, t = B.WORDS[name], 1.
    pay, rx, out, done, conf, air, fair = [r.bytes(7) for _ in range(n)], B.Rx(), [], np.nan, False, 0., 0.
    s, a = B.burst(name, pay), B.burst("ack", [b"\1" + bytes(6)])
    for _ in range(tries):
        if not conf:
            ev = B.receive(fwd.send(s, t, r), rx, t - .06, names=("text0", "text1", "pos0", "pos1"))
            t += s.size / 4800
            air, fair = air + s.size / 4800, fair + s.size / 4800
            hit = [e for e in ev if e["whole"] and e["word"] == name and all(e["frames"][i] == pay[i] for i in range(n))]
            if hit and np.isnan(done):
                done = hit[0]["done"] - 1. if hit[0]["done"] else t - 1.
            if hit:                                     # it answers every time it holds the whole message
                e2 = B.receive(back.send(a, t + .2, r), B.Rx(), 0., names=("ack",))
                conf = any(e["frames"].get(0) == b"\1" + bytes(6) for e in e2)
                air += a.size / 4800
            t += .2 + a.size / 4800 + (0 if conf else .3)
        out.append((not np.isnan(done), conf, done, fair, air, t - 1.))
    return out


def fp3(fwd, back, size, r, tries=None, budget=None, soft_sync=True):
    """FP3's MCS 1 frames behind their header, the published curves; only what is missing is sent again, although the sender would need the
    answer to know it. soft_sync: a header needs one of its two sync words to be seen, as the radio's framer does."""
    n, t, k = -(-size // 18), 1., 0
    have, done, conf, air, fair = np.zeros(n, bool), np.nan, False, 0., 0.
    def header(way, at):                                                    # noqa: E306
        lv = FP._level(way.c, at, 2, "four")
        see = 1 - np.prod(1 - L.p_sync(lv)) if soft_sync else 1.
        return r.uniform() < FP.p_frame("header_x2", lv.mean()) * see
    while not conf and (k < tries if tries else True):
        todo = np.flatnonzero(~have) if np.isnan(done) else np.arange(1)
        cost = .12 + len(todo) * .04
        if budget is not None and air + cost > budget or t + 1.5 > fwd.c.size * STEP_S:
            break
        got = header(fwd, t + .04)
        if got:
            have[todo] |= r.uniform(size=len(todo)) < FP.p_frame("mcs1", FP._level(fwd.c, t + .12, len(todo), "four"))
        t, air, fair, k = t + cost, air + cost, fair + cost, k + 1
        if have.all() and np.isnan(done):
            done = t - 1.
        if got:                                                             # a receiver that heard the header answers, with what is missing
            conf = header(back, t + .24) and not np.isnan(done)
            air += .12
        t += .32 + (0 if conf else .3)
    return not np.isnan(done), conf, done, fair, air, t - 1.


CASES = {"steady": (0., 0.), "fading 1 Hz": (1., 0.), "fading 10 Hz": (10., 0.), "steady, answer 6 dB weaker": (0., -6.)}


def exchange(a):
    case, c, kind, seed = a
    r = np.random.default_rng([seed, int(c * 10), len(kind), list(CASES).index(case), 61])
    dop, asym = CASES[case]
    fwd, back = Way(c, dop, r, 90), Way(c + asym, dop, r, 90)
    for w in (fwd, back):
        w.cfo, w.ppm = r.uniform(-600, 600), r.uniform(-10, 10)
    name = {"text": "text0", "position": "pos0"}[kind]
    out = {f"blind, {k + 1} tries": v for k, v in enumerate(robust(fwd, back, name, r, 4)) if k in (0, 1, 3)}
    size = FP.SIZES[kind]
    for k in (1, 2, 4):
        out[f"FP3, {k} tries"] = fp3(fwd, back, size, r, tries=k)
    for k in (1, 4):                                                        # as much air as the robust exchange used at most
        out[f"FP3, airtime of {k} blind tries"] = fp3(fwd, back, size, r, budget=k * (B.airtime(name) + B.airtime("ack")))
    return a[:3], out


def messages(seeds=100):
    lv = {"steady": (38, 39, 40, 41, 42, 43, 44, 45, 46, 48), "fading 1 Hz": (40, 43, 46, 49, 52), "fading 10 Hz": (40, 43, 46, 49, 52), "steady, answer 6 dB weaker": (42, 44, 46, 48, 50)}
    acc = {}
    with Pool(4) as p:
        for k, o in p.imap_unordered(exchange, [(x, c, k, s) for x in CASES for c in lv[x] for k in ("text", "position") for s in range(seeds)], chunksize=8):
            for h, v in o.items():
                acc.setdefault((*k, h), []).append(v)
    rows = []
    for k in sorted(acc, key=lambda k: (list(CASES).index(k[0]), k[2], k[1])):
        v = np.array(acc[k], float)
        q = lambda p: round(float(np.nanquantile(v[:, 2], p)), 2) if not np.isnan(v[:, 2]).all() else ""      # noqa: E731, B023
        rows.append([k[0], k[1], k[2], k[3], len(v), round(v[:, 0].mean(), 3), round(v[:, 1].mean(), 3), round((v[:, 0] - v[:, 1]).mean(), 3), q(.5), q(.95), round(v[:, 3].mean(), 2), round(v[:, 4].mean(), 2)])
    table("blind_messages.csv", ["channel", "cn0_dbhz", "message", "how", "exchanges", "delivered", "confirmed", "delivered_but_unknown_to_sender", "seconds_median", "seconds_p95", "forward_airtime_s", "all_airtime_s"], rows)


if __name__ == "__main__":
    for x in sys.argv[1:]:
        t = time.time()
        globals()[x]()
        print(x, round(time.time() - t), "s", flush=True)
