#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Mode recognition under difficult conditions, on new seeds. SIMULATION, the radio's own modem and framer (native/probe.c).
Three errors, kept apart because they have different denominators and different consequences:
  wrong class   a long-range or HD transmission is taken for another of our modes     (of those decided)
  missed        no decision at all                                                    (of all transmissions)
  false         something that is none of our voice modes opens as one                 (per input and per hour)
The earlier result (results/recognition.csv) is not touched. -> results/recognition_hard.csv, recognition_header.csv
usage: recognition_hard.py [thousands per cell] | header [thousands]"""
import csv, sys, time
from multiprocessing import Pool
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import alink  # noqa: E402,F401
from alink import HERE, blind as B, phy as P  # noqa: E402
from alink.recog import first  # noqa: E402
from hdlab import hdproto as H  # noqa: E402
from hdlab.wave import modulate  # noqa: E402

TRY = ("hd", "mbe24r3", "c16x2")
AT90 = {"hd": 46.3, "mbe24r3": 44.5, "c16x2": 43.3}
# "+ strict": a frame may open a call only when few of its channel bits were wrong; following a call keeps the wide limits of alink.phy.LIMIT.
# The limits were set on 24 other pieces of signal: mean error count at the 90 % point plus about two standard deviations
STRICT = {"hd": 40, "mbe24r3": 45, "c16x2": 22}
RULES = {"2 agree + place": (2, True, False), "3 agree + place": (3, True, False), "2 agree + place + strict": (2, True, True)}
OWN = ("late entry, 43-50 dB-Hz", "1 to 4 dB under the 90 % point", "offset to 2 kHz", "clock error to 100 ppm", "only 3 to 10 frames sent", "co-channel M17 3 to 9 dB down", "fading 10 Hz",
       "header sent but jammed", "right after another mode")
ALIEN = ("noise only", "standard M17 voice", "random four-level", "random two-level", "robust data, voice sync", "robust data, data sync", "FM tones")
RUN = dict(lost=25, sticky=12)


def own(cond, mode, r):
    """-> samples, seconds before which nothing counts"""
    n, c, kw, t0 = 24, AT90[mode] + r.uniform(0, 5), dict(lead=0.), 0.
    if cond == OWN[0]:
        c = r.uniform(43, 50)
    elif cond == OWN[1]:
        c = AT90[mode] - r.uniform(1, 4)
    elif cond == OWN[2]:
        kw["cfo"] = r.uniform(-2000, 2000)
    elif cond == OWN[3]:
        kw["ppm"] = r.uniform(-100, 100)
    elif cond == OWN[4]:
        n = int(r.integers(3, 11))
    elif cond == OWN[6]:
        c, kw["doppler"] = AT90[mode] + r.uniform(3, 10), 10.
    s, _, _ = P.call(mode, n + 2, r, header=cond == OWN[7])
    if cond == OWN[4]:
        s = s[192 - 40:192 + n * 192]
        kw["lead"], kw["tail"] = r.uniform(.05, .3), .5
    elif cond == OWN[7]:
        # the header's 384 symbols are replaced by a strong burst of other symbols
        s = np.concatenate([s[:192], r.choice([-3., -1., 1., 3.], 384), s[576:-192]])
    elif cond == OWN[8]:
        other = [m for m in (*TRY, "std") if m != mode][int(r.integers(3))]
        q = P.call(other, 14, r, header=True)[0]
        gap = np.zeros(int(r.uniform(0, .3) * 4800))        # carrier without modulation
        t0 = (q.size + gap.size) / 4800
        s = np.concatenate([q, gap, s[:-192]])
    else:
        s = s[192 + int(r.integers(0, 384)):-192]
    if cond == OWN[5]:
        z = modulate(r.choice([-3., -1., 1., 3.], s.size + 2000), P.W)
        z = z * np.exp(2j * np.pi * r.uniform(-300, 300) * np.arange(z.size) / 48000)
        kw["interferer"], c = z * 10 ** (-r.uniform(3, 9) / 20), 60.
    return P.signal(s, c, r, **kw), t0


def alien(cond, r):
    c, m = r.uniform(41, 55), 4800 * 10
    if cond == ALIEN[0]:
        return P.signal(np.zeros(0), -20, r, lead=0., tail=10.)
    if cond == ALIEN[1]:
        s = np.concatenate([P.call("std", 40, r)[0] for _ in range(6)])
    elif cond == ALIEN[2]:
        s = r.choice([-3., -1., 1., 3.], m)
    elif cond == ALIEN[3]:
        s = r.choice([-3., 3.], m)
    elif cond in ALIEN[4:6]:
        s = np.concatenate([np.concatenate([B.burst("text0", [r.bytes(7) for _ in range(12)], sync="voice" if cond == ALIEN[4] else "data"), np.zeros(960)]) for _ in range(5)])
    else:
        t = np.arange(m) / 4800
        s = 3 * np.sin(2 * np.pi * np.cumsum(np.interp(t, np.arange(0, 11, .1), r.uniform(100, 1500, 110))) / 4800)
    return P.signal(s, c, r, lead=0., tail=0.)


def job(a):
    cond, mode, seed = a
    r = np.random.default_rng([seed, (*OWN, *ALIEN).index(cond), TRY.index(mode) if mode else 9, 20262])
    if mode is None:
        x, t0 = alien(cond, r), 0.
    else:
        x, t0 = own(cond, mode, r)
    rec, _ = P.run(x, TRY, **RUN)
    rec = rec[rec["t"] / 1e6 - 1 - P.delay() >= t0]
    out = []
    for need, count, strict in RULES.values():
        q = rec.copy()
        if strict:
            for i, k in enumerate(TRY):
                q["chosen"][(q["chosen"] == i) & (q["errs"] > STRICT[k])] = -1
        d = first(q, need, count)
        me = TRY.index(mode) if mode else -1
        out.append([d is not None, d is not None and d[0] != me, d is not None and d[0] == me and d[1] - t0 <= 1.])
    return cond, mode, np.array(out, float), x.size / 8000


def up(k, n):
    from scipy.stats import beta
    return f"{beta.ppf(.95, k + 1, n - k):.2e}" if n > k else "1"


def main(n):
    acc, t = {}, time.time()
    J = [(c, m, i) for i in range(n) for c, m in [(c, m) for c in OWN for m in TRY] + [(c, None) for c in ALIEN]]
    with Pool(4) as p:
        for c, m, v, s in p.imap_unordered(job, J, chunksize=32):
            q = acc.setdefault((c, m), [0, 0., 0])
            q[0], q[1], q[2] = q[0] + v, q[1] + s, q[2] + 1
    from scipy.stats import chi2
    with open(HERE / "results" / "recognition_hard.csv", "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["condition", "sent", "rule", "inputs", "hours", "decided", "wrong_class", "wrong_class_upper95", "missed", "missed_share", "missed_upper95", "right_within_1s", "false", "false_per_input_upper95", "false_per_hour", "false_per_hour_upper95"])
        def line(c, m, k, v, s, q):                             # noqa: E306
            d, bad = int(v[0]), int(v[1])
            if m:
                w.writerow([c, m, k, q, round(s / 3600, 2), d, bad, up(bad, max(d, 1)), q - d, round(1 - d / q, 4), up(q - d, q), round(v[2] / q, 4), "", "", "", ""])
            else:
                w.writerow([c, "none of ours", k, q, round(s / 3600, 2), d, "", "", "", "", "", "", d, up(d, q), round(d / s * 3600, 3), round(chi2.ppf(.95, 2 * d + 2) / 2 / s * 3600, 3)])
        for i, k in enumerate(RULES):
            for (c, m) in [(c, m) for c in OWN for m in TRY] + [(c, None) for c in ALIEN]:
                v, s, q = acc[c, m]
                line(c, m, k, v[i], s, q)
            for name, keys in (("ALL OWN", [(c, m) for c in OWN for m in TRY]), ("ALL OWN at or above the 90 % point, whole calls", [(c, m) for c in OWN if c not in (OWN[0], OWN[1], OWN[4], OWN[5]) for m in TRY]), ("ALL OTHER", [(c, None) for c in ALIEN])):
                line(name, "all" if keys[0][1] else None, k, sum(acc[x][0][i] for x in keys), sum(acc[x][1] for x in keys), sum(acc[x][2] for x in keys))
    print(len(J), round(time.time() - t), "s")


# ---------------------------------------------------------------- the header alone
def head(a):
    """1000 headers with their channel bits damaged; both copies are added, as the receiver does."""
    ber, seed = a
    r = np.random.default_rng([seed, int(ber * 1000), 71])
    from hdlab import fec
    h = H.Header(int(r.integers(1 << 47)), int(r.integers(1 << 47)), H.KIND_VOICE, int(r.integers(1, 5)), int(r.integers(1 << 16)))
    b = H.code(h.info())
    s = np.sqrt(2) * _q(ber)                                    # antipodal soft bits with this raw error rate
    L = np.stack([(1 - 2. * b)[None] * s / np.sqrt(2) + r.normal(size=(1000, 368)) for _ in range(2)]).sum(0) if ber < .5 else r.normal(size=(1000, 368))
    m = fec.punct(2 * 246, 368)
    full = np.zeros((1000, m.size), np.float32)
    full[:, m] = (L * (1 - 2. * H.WH))[:, H.IL]
    u = fec.viterbi(full, fec.K7)[:, :240]
    ok = (fec.crc16(u[:, :224]) == u[:, 224:]).all(1)
    right = (u == h.info()).all(1)
    wrong = ok & ~right
    # believable: a version this design knows and a voice codec number it knows
    f = [H.Header.parse(x) for x in u[wrong]]
    return ber, 1000, int((ok & right).sum()), int(wrong.sum()), sum(x.version == H.VERSION and x.kind == H.KIND_VOICE and x.codec in (1, 2, 3, 4) for x in f)


def _q(p):
    from scipy.stats import norm
    return float(norm.isf(p))


def header(k):
    acc = {}
    with Pool(4) as p:
        for b, *v in p.imap_unordered(head, [(b, s) for s in range(k) for b in (.15, .20, .25, .30, .35, .5)]):
            acc[b] = acc.get(b, 0) + np.array(v)
    with open(HERE / "results" / "recognition_header.csv", "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["channel_bit_errors", "headers", "right", "missed", "wrong_accepted", "wrong_accepted_upper95", "wrong_and_a_known_voice_mode", "that_upper95"])
        for b in sorted(acc):
            n, ok, bad, bel = map(int, acc[b])
            w.writerow([b, n, ok, n - ok - bad, bad, up(bad, n), bel, up(bel, n)])


if __name__ == "__main__":
    if sys.argv[1:2] == ["header"]:
        header(int(sys.argv[2]) if len(sys.argv) > 2 else 200)
    else:
        main(int(float(sys.argv[1] if len(sys.argv) > 1 else 4) * 1000))
