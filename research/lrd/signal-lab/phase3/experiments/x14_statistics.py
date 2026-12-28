# SPDX-License-Identifier: MIT
"""How sure are the zeros? False messages and false answers with their whole statistics.
x14_statistics.py words [millions]   -> statistics_words.csv: the checksum on random words and on what the C decoder makes of noise. The checksum is XORed with the pair, so every word is
                                        accepted by exactly one of 2^24 pairs; counted is how often that pair is one of 65,536, 256 times rarer than which nothing needs to be simulated
x14_statistics.py answers [windows]  -> statistics_answers.csv: the highest evidence reached in windows without my answer, against the bound N exp(-x) that sets the threshold
x14_statistics.py slow               -> statistics_slow.csv: both runs at 1 Hz together (sense_fading.csv and fades.csv, different paths)
x14_statistics.py summary            -> statistics.csv: every count of the phase 3 experiments with exact 95 % intervals. Reads results/*.csv, simulates nothing"""
import ctypes as C
import csv
import sys
import time

from scipy import stats

from sim import B, FORMATS, H, P3, R, np, receive, run, save, show, spread, wave

BELOW, PEERS = 1 << 16, 8


def words_job(a):
    kind, k, seed, n = a
    l = B.lib()
    if kind == "random words":
        l.h_random_words.restype = C.c_uint32
        return n, l.h_random_words(C.c_uint64(seed + 1), C.c_uint32(n), k, C.c_uint32(BELOW))
    l.h_accepted_by.restype = C.c_uint32
    r, hit, b = np.random.default_rng([seed, k]), 0, np.zeros(72, np.uint8)
    for s in np.clip(np.round(r.normal(size=(n, 3 * k)) * 12), -127, 127).astype(np.int8):
        l.h_viterbi(s.ctypes.data_as(C.c_void_p), k, b.ctypes.data_as(C.c_void_p))
        hit += l.h_accepted_by(b.ctypes.data_as(C.c_void_p), k) < BELOW
    return n, hit


def poisson(k, t):
    """Exact 95 % interval of a rate"""
    return (stats.chi2.ppf(.025, 2 * k) / 2 / t if k else 0.), stats.chi2.ppf(.975 if k else .95, 2 * k + 2) / 2 / t


def share(k, n):
    """Clopper-Pearson; with no event at all the one-sided 95 % bound"""
    return (stats.beta.ppf(.025, k, n - k + 1) if k else 0.), stats.beta.ppf(.975 if k else .95, k + 1, n - k) if k < n else 1.


def words(millions, t0):
    jobs = [("random words", f[1], s, 1_000_000) for f in (FORMATS[0], FORMATS[3]) for s in range(millions // 2)] + [("the decoder's words from noise", f[1], s, 2000) for f in (FORMATS[0], FORMATS[3]) for s in range(100)]
    acc, rows = {}, []
    for j, o in zip(jobs, run(words_job, jobs, 1)):
        q = acc.setdefault(j[:2], [0, 0])
        q[0] += o[0]
        q[1] += o[1]
    for (kind, k), (n, h) in acc.items():
        lo, hi = share(h, n)
        rows.append(dict(what=kind, bits=k, words=n, accepted_by_one_of_65536=h, expected=n * BELOW / (1 << 24), a_pair=h / n / BELOW, lo=lo / BELOW, hi=hi / BELOW, a_word_with_8_peers=PEERS * h / n / BELOW, a_word_with_8_peers_hi=PEERS * hi / BELOW))
    save("statistics_words", rows, t0)
    show(rows)


def answers_job(a):
    kind, seed = a
    r, l, out = np.random.default_rng([seed, 141]), B.lib(), []
    for _ in range(12):
        pair, msg = int(r.integers(1, 1 << 24)), int(r.integers(256))
        if kind == "noise":
            x = receive(H.noise(40, r), None, r)
        else:
            t = np.concatenate([B.answer(int(r.integers(1, 1 << 24)), msg) if kind == "answers to other pairs" else B.answer(pair, (msg + 1 + int(r.integers(255))) % 256) if kind == "answers to my other messages" else r.integers(0, 4, 144) for _ in range(12)])
            x = receive(R.Channel(float(r.choice([25., 40., 60.])), **spread(r)).apply(wave(t), r, .05, .1), None, r)
        for i in range(0, x.size - 26112, 26112 if kind == "noise" else 23040):          # noise: windows that share no sample
            rx, ev = B.Rx([(7, 96)]), C.c_int(0)
            rx.listen(pair, msg)
            y = np.ascontiguousarray(x[i:i + 26112])
            out.append((l.h_answer_top(rx.mem, y.ctypes.data_as(C.c_void_p), y.size, C.byref(ev)) - 48, ev.value == 4))
    return out


def answers(windows, t0):
    kinds, rows = ("noise", "answers to other pairs", "answers to my other messages", "bursts of random tones"), []
    jobs = [(k, s) for k in kinds for s in range(windows // (4 * 132 if k != "noise" else 4 * 144) + 1)]
    o = run(answers_job, jobs, 1)
    for k in kinds:
        v = [y for (w, _), q in zip(jobs, o) if w == k for y in q]
        top, heard = np.array([q[0] for q in v]) / 4, sum(q[1] for q in v)
        for need in (4, 6, 8, 10, 12, 14, 16, 23.75):
            h = int((top >= need).sum()) if need < 23 else heard
            lo, hi = share(h, len(v))
            rows.append(dict(what=k, evidence_nats=need, windows=len(v), reached=h, share=h / len(v), lo=lo, hi=hi, bound=min(1., 24 * 71 * np.exp(-need))))
    save("statistics_answers", rows, t0)
    show(rows)


def summary(t0):
    R3 = P3 / "results"
    rd = lambda n: list(csv.DictReader(open(R3 / f"{n}.csv", encoding="utf-8")))                                                          # noqa: E731
    rows = []

    def put(group, what, k, n, unit, note=""):
        k = int(float(k))
        lo, hi = (poisson if unit == "hour" else share)(k, float(n))
        rows.append(dict(group=group, what=what, events=k, out_of=n, unit=unit, rate=k / float(n), lo=lo, hi=hi, note=note))
    f = rd("false")
    for q in f:
        put("taken for a burst", f"{q['on_the_air']}, {float(q['cn0_dbhz']):.0f} dB-Hz" if q["on_the_air"] != "noise" else "noise", round(float(q["openings_per_hour"]) * float(q["hours"])), float(q["hours"]), "hour")
    put("false message", "all of these, 16 pairs known", sum(int(q["accepted_of_16_pairs"]) for q in f), sum(float(q["hours"]) for q in f), "hour", f"{sum(int(q['decoded']) for q in f)} words came to the checksum")
    put("false message", "noise alone, 16 pairs known", f[0]["accepted_of_16_pairs"], float(f[0]["hours"]), "hour")
    t = [q for n in ("text", "short", "pauses", "strong", "fading", "fading_more", "tight") for q in rd(f"transactions_{n}")]
    # A false confirmation can only be told where no answer was on the air: the message had not arrived. A message can only be shown twice where the ordinary try came first
    came = lambda q: sum(round(float(v.split(":")[1]) * int(q["runs"])) for v in q["shares"].split()) + int(q["delivered_not_confirmed"])          # noqa: E731
    silent = sum(int(q["exchanges"]) - came(q) for q in t)
    both = [q for q in t if "ordinary first" in q["plan"]]
    n = sum(int(q["exchanges"]) for q in t)
    put("false message", "a wrong text in a whole exchange", sum(int(q["wrong"]) for q in t), n, "exchange")
    put("false message", "a message shown twice", sum(int(q["shown_twice"]) for q in both), sum(int(q["exchanges"]) for q in both), "exchange", "only those that try the ordinary way first")
    put("false answer", "a confirmation although the message had not arrived", sum(int(q["false_confirmed"]) for q in t), silent, "exchange", "only those in which no answer was on the air")
    a = [q for q in rd("statistics_answers") if float(q["evidence_nats"]) > 23]
    for q in a:
        put("false answer", q["what"], q["reached"], int(q["windows"]), "window")
    put("false answer", "all of the four", sum(int(q["reached"]) for q in a), sum(int(q["windows"]) for q in a), "window")
    put("false answer", "traffic of false.csv", sum(int(q["false_answers"]) for q in f), sum(int(q["answer_windows"]) for q in f), "window")
    save("statistics", rows, t0)
    show(rows)


def slow(t0):
    from sim import point
    rd = lambda n: list(csv.DictReader(open(P3 / f"results/{n}.csv", encoding="utf-8")))                                                  # noqa: E731
    lv, p, n = (22., 24., 26., 28., 30.), {}, 300
    for v in ("k9", "python"):
        p[v] = np.array([sum(round(float(q["decoded"]) * int(q["runs"])) for f in ("sense_fading", "fades") for q in rd(f) if q["receiver"] == v and float(q["doppler_hz"]) == 1 and float(q["cn0_dbhz"]) == c) for c in lv]) / n
    r = np.random.default_rng(1)
    d = [point(lv, r.binomial(n, p["k9"]) / n, n) - point(lv, r.binomial(n, p["python"]) / n, n) for _ in range(1000)]
    save("statistics_slow", [dict(cn0_dbhz=c, runs=n, c=a, python=b, c90_dbhz=point(lv, p["k9"], n), python90_dbhz=point(lv, p["python"], n), difference_db=point(lv, p["k9"], n) - point(lv, p["python"], n), lo=np.nanpercentile(d, 2.5), hi=np.nanpercentile(d, 97.5)) for c, a, b in zip(lv, p["k9"], p["python"])], t0)


if __name__ == "__main__":
    what, n = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 0
    {"words": lambda: words(n or 200, time.time()), "answers": lambda: answers(n or 200_000, time.time()), "slow": lambda: slow(time.time()), "summary": lambda: summary(time.time())}[what]()
