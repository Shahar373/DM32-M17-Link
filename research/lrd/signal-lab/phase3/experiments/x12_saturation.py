# SPDX-License-Identifier: MIT
"""Why did a discriminator that stops at +-300 kHz cost 3.1 to 3.9 dB in phase 2 and about 0.5 dB in phase 3? One thing changed at a time, on the same noise. SIMULATION.
x12_saturation.py tones      -> saturation_tones.csv: single tones, phase 2's criterion (level at which an ideal receiver makes as many tone errors), by tone length, spacing, level and
                                the detector's model (the stop simulated at 768 kHz to 6 MHz, or exactly)
x12_saturation.py messages   -> saturation_messages.csv: whole bursts, phase 3's criterion (90 % decoded), by waveform, receiver and model
x12_saturation.py paired [300] -> saturation_paired.csv: the C receiver alone, every burst with and without the stop"""
import sys
import time

from sim import B, FORMATS, MAIN, H, PL, R, X, curve, point, mode, np, receive, run, save, show, spread, wave  # noqa: F401
from scipy import signal
from scipy.optimize import brentq
from lrd import detect as D, units as U

LOW, S1 = np.array([-100, -100 / 3, 100 / 3, 100.]), np.array([-300., -100, 100, 300])
WAVES = {"50/s: 20 ms, +-100 +-300 Hz": (20, S1, 10), "30 ms, +-33 +-100 Hz (LRD-M)": (30, LOW, 14), "60 ms, +-33 +-100 Hz (LRD-M)": (60, LOW, 22), "30 ms, +-100 +-300 Hz": (30, S1, 14), "60 ms, +-100 +-300 Hz": (60, S1, 22)}
LEVELS = {"9 dB a tone": None, "22 dB-Hz": 22., "24 dB-Hz": 24.}
MODELS = {"no stop": H.Hw(), "stop, 768 kHz": H.Hw(up=32, limit_hz=300e3), "stop, 1.5 MHz": H.Hw(up=64, limit_hz=300e3), "stop, 3 MHz": H.Hw(up=128, limit_hz=300e3), "stop, 6 MHz": H.Hw(up=256, limit_hz=300e3), "stop, exact": H.Hw(up=0, limit_hz=300e3)}
SEC, LEAD = 9.6, .6


def tones_job(a):
    w, level, seed = a
    ms, T4, _ = WAVES[w]
    r, T = np.random.default_rng([seed, ms, int(T4[3])]), ms / 1000
    k = r.integers(0, 4, int(SEC / T))
    s = np.concatenate([np.ones(int(LEAD * R.FS)), R.ideal_tx(T4[k], T), np.ones(int(.1 * R.FS))])
    cn0 = LEVELS[level] or 9. - U.db(T)
    z = R.Channel(cn0).apply(s, r, 0, 0)
    bad = {"IQ": int((D.energies(z, LEAD, 0., T4, T, k.size, R.FS).argmax(1) != k).sum())}
    walk, whole = {}, None
    for m, hw in MODELS.items():
        x = receive(z, hw, np.random.default_rng(seed)).astype(float)
        bad[m] = int((D.energies(R.remod(np.round(x).astype(np.int16)), LEAD, 0., T4, T, k.size).argmax(1) != k).sum())
        if whole is None:
            whole = x
        n = int(.02 * 8000)                             # the phase that the stop alone adds or takes, over 20 ms: rad^2 a second
        e = np.cumsum(x - whole)[int(LEAD * 8000)::n] * 2 * np.pi / 8000 / hw.counts
        walk[m] = float(np.mean(np.diff(e) ** 2) / .02)
    return bad, walk, k.size


def tones(n, t0):
    jobs = [(w, l, s) for w, (_, _, c) in WAVES.items() for l in LEVELS for s in range(max(1, c * n // 10))]
    acc, rows = {}, []
    for j, o in zip(jobs, run(tones_job, jobs, 1)):
        acc.setdefault(j[:2], []).append(o)
    for (w, l), o in acc.items():
        ms = WAVES[w][0]
        cn0 = LEVELS[l] or 9. - U.db(ms / 1000)
        es, N = cn0 + U.db(ms / 1000), sum(q[2] for q in o)

        def loss(pick, m):
            p = (sum(o[i][0][m] for i in pick) + .5) / (sum(o[i][2] for i in pick) + 1)
            return es - brentq(lambda v: U.ser_mfsk_nc(v, 4) - p, -40, 25) if p < .745 else np.nan
        r = np.random.default_rng(1)
        picks = [r.integers(0, len(o), len(o)) for _ in range(200)]                     # the same draws for every model: the differences are sharper than the values
        for m in ("IQ", *MODELS):
            d = [loss(q, m) - loss(q, "no stop") for q in picks]
            rows.append(dict(waveform=w, level=l, cn0_dbhz=cn0, es_n0_db=es, model=m, tones=N, tone_errors=sum(q[0][m] for q in o) / N, loss_against_iq_db=loss(range(len(o)), m) - loss(range(len(o)), "IQ"),
                             loss_by_stop_db=loss(range(len(o)), m) - loss(range(len(o)), "no stop"), lo=float(np.nanpercentile(d, 2.5)), hi=float(np.nanpercentile(d, 97.5)), phase_walk_rad2_s=np.mean([q[1][m] for q in o]) if m != "IQ" else np.nan))
    save("saturation_tones", rows, t0)
    show([{k: q[k] for k in ("waveform", "level", "model", "tone_errors", "loss_against_iq_db", "loss_by_stop_db", "lo", "hi", "phase_walk_rad2_s")} for q in rows])


PLAN = {"50/s": mode(*MAIN), "LRD-M 30 ms": PL.lrdm(448, 30, 30).mode, "LRD-M 60 ms": PL.lrdm(448, 60, 30).mode}
CASES = {("50/s", "C", "no stop"): 21.6, ("50/s", "C", "stop, exact"): 22.2, ("50/s", "C", "stop, 768 kHz"): 22., ("50/s", "C", "stop, 3 MHz"): 22.2, ("50/s", "Python", "no stop"): 21.6, ("50/s", "Python", "stop, exact"): 22.2,
         ("LRD-M 30 ms", "Python", "no stop"): 20.7, ("LRD-M 30 ms", "Python", "stop, exact"): 22., ("LRD-M 30 ms", "Python", "stop, 768 kHz"): 21.4, ("LRD-M 30 ms", "Python", "stop, 3 MHz"): 22., ("LRD-M 60 ms", "Python", "no stop"): 20.4, ("LRD-M 60 ms", "Python", "stop, exact"): 22.8}


def message_job(a):
    """One burst; every receiver and model that wants this level hears the same noise"""
    w, cn0, seed, models = a
    m, r = PLAN[w], np.random.default_rng([seed, len(w), 12])
    pair, msg = int(r.integers(1, 1 << 24)), int(r.integers(256))
    info = r.integers(0, 2, m.k - 24).astype(np.uint8)
    t = X.tones_of(m, X.seal(info, pair), X.tag_of(pair, msg))
    c = spread(r)
    y = R.Channel(cn0, **c).apply(wave(t) if w == "50/s" else X.send(t, m), r, .6, .4)
    out = {}
    for name in {q[1] for q in models}:
        x = receive(y, MODELS[name], np.random.default_rng(seed))
        for who in {q[0] for q in models if q[1] == name}:
            if who == "C":
                rx = B.Rx(FORMATS)
                got = [rx.info(e, pair) for e in rx.feed(np.r_[x, np.zeros(3000, np.int16)]) if e.what == 2]
            else:
                got = [e["info"] for e in X.listen(R.remod(x), [m], [pair], bits8=True)]
            out[who, name] = any(g is not None and (g == info).all() for g in got)
    return out


def messages(n, t0):
    want = {}
    for (w, who, m), g in CASES.items():
        for c in (-.9, -.3, .3, 1.1):
            want.setdefault((w, round((g + c) * 10 / 3) * .3), []).append((who, m))      # on one grid of 0.3 dB, so that cases share their noise
    jobs = [(w, c, s, tuple(v)) for s in range(n) for (w, c), v in want.items()]
    acc = {}
    for j, o in zip(jobs, run(message_job, jobs, 1)):
        for k, v in o.items():
            acc.setdefault((j[0], *k), {}).setdefault(j[1], []).append(v)
    rows = []
    for k in CASES:
        h = dict(sorted(acc[k].items()))
        th = curve(list(h), [np.mean(v) for v in h.values()], n)
        rows.append(dict(waveform=k[0], receiver=k[1], model=k[2], decoded90_dbhz=th[0], lo=th[1], hi=th[2], runs=n, shares=" ".join(f"{c:.1f}:{np.mean(v):.2f}" for c, v in h.items())))
    base = {(q["waveform"], q["receiver"]): q["decoded90_dbhz"] for q in rows if q["model"] == "no stop"}
    for q in rows:
        q["cost_db"] = q["decoded90_dbhz"] - base[q["waveform"], q["receiver"]]
    save("saturation_messages", rows, t0, seeds=f"0..{n - 1}, the same noise for every model and receiver of one waveform and level")
    show(rows)


STOPS = {"no stop": H.Hw(up=0), "300 kHz": H.Hw(up=0, limit_hz=300e3), "100 kHz": H.Hw(up=0, limit_hz=100e3)}


def paired_job(a):
    cn0, seed = a
    r = np.random.default_rng([seed, int(round(10 * cn0)), 121])
    pair, msg = int(r.integers(1, 1 << 24)), int(r.integers(256))
    info = r.integers(0, 2, 424).astype(np.uint8)
    y = R.Channel(cn0, **spread(r)).apply(wave(B.tones(FORMATS, 3, info, pair, msg)), r, 1., .4)
    out = {}
    for k, hw in STOPS.items():
        rx = B.Rx(FORMATS)
        got = [rx.info(e, pair) for e in rx.feed(np.r_[receive(y, hw, np.random.default_rng(seed)), np.zeros(3000, np.int16)]) if e.what == 2]
        out[k] = any(g is not None and (g == info).all() for g in got)
    return out


def paired(n, t0):
    lv = (20.7, 21.3, 21.9, 22.5, 23.1, 23.9, 24.7)
    o = np.array([[q[k] for k in STOPS] for q in run(paired_job, [(c, s) for c in lv for s in range(n)], 4)], float).reshape(len(lv), n, len(STOPS))
    r, rows = np.random.default_rng(4), []
    draws = [r.integers(0, n, (len(lv), n)) for _ in range(1000)]
    at = lambda i, d=None: point(lv, [(o[j, :, i] if d is None else o[j, d[j], i]).mean() for j in range(len(lv))], n)                    # noqa: E731
    boot = np.array([[at(i, d) for i in range(len(STOPS))] for d in draws])
    for i, k in enumerate(STOPS):
        z = boot[:, i] - boot[:, 0]
        rows.append(dict(stop=k, decoded90_dbhz=at(i), lo=np.nanpercentile(boot[:, i], 2.5), hi=np.nanpercentile(boot[:, i], 97.5), cost_db=at(i) - at(0), cost_lo=np.nanpercentile(z, 2.5), cost_hi=np.nanpercentile(z, 97.5), runs=n, shares=" ".join(f"{c:g}:{o[j, :, i].mean():.3f}" for j, c in enumerate(lv))))
    save("saturation_paired", rows, t0, seeds=f"0..{n - 1}, the same noise with and without the stop; ranges 95 %")
    show(rows)


if __name__ == "__main__":
    what, n = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 0
    {"tones": tones, "messages": messages, "paired": paired}[what](n or {"tones": 10, "messages": 60, "paired": 300}[what], time.time())
