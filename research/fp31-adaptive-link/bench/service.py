#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Services B (advisor) and D (text and position when voice fails), each alone, voice in one fixed mode. SIMULATION. Parts:
  check     the fast data model of alink/service.py against whole waveforms (results/blind_messages.csv)  -> results/service_check.csv
  fallback  rules for D over all scenarios, long-range voice and HD                                       -> results/service_fallback.csv
  data      is there data when there is no voice? position outcomes                                       -> results/service_data.csv
  advice    B: is the advice right for the turn it is given for?                                          -> results/service_advice.csv
usage: service.py [part ...]"""
import csv, dataclasses, sys, time
from multiprocessing import Pool
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from alink import HERE, policy as X, service as V, traces as T  # noqa: E402
from alink.convo import Conversation, scenarios  # noqa: E402

SEEDS = 40
RULES = {"1 bad report": V.Rules(bad_turns=1), "2 bad reports": V.Rules(bad_turns=2), "3 bad reports": V.Rules(bad_turns=3), "2 bad reports, silence ignored": V.Rules(unanswered=0),
         "1 bad report, silence ignored": V.Rules(bad_turns=1, unanswered=0), "2 bad reports, silence replaces voice": V.Rules(keep_voice=False), "2 bad reports, 2 good answers to return": V.Rules(back=2), "own reception (counterexample)": V.Rules(evidence="own"), "voice only": V.Rules(evidence="none"), "knows the truth": V.Rules(evidence="truth")}
QUIET = {"peer only listens": "asymmetric 6 dB", "peer only listens, weak": "very weak static"}       # B never presses the key


def table(name, rows):
    with open(HERE / "results" / name, "w", newline="") as f:
        w = csv.DictWriter(f, rows[0], lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def one(a):
    name, seed = a
    c = Conversation(QUIET.get(name, name), seed)
    q = (1,) if name in QUIET else ()
    out = {}
    for voice in ("LR", "HD"):
        for k, r in RULES.items():
            rows = V.run(c, r, voice, quiet=q)
            out[voice, k] = V.score(rows)
            if k == "voice only":
                pos = [x["position"] for x in rows]
                ages = [x["age"] for x in rows if x["position"] in ("confirmed", "arrived, unknown to the sender")]
                out[voice, "data"] = [(x["usable"], x["text"], x["text_ok"]) for x in rows], pos, ages, [x["position"] in ("confirmed", "arrived, unknown to the sender") for x in rows if not x["usable"]]
    return name, out


def fallback():
    names = [n for n in (*scenarios(), *QUIET) if n != "one FP3 peer"]        # it has neither reports nor robust data: no such service there
    acc = {}
    with Pool(4) as p:
        for name, o in p.imap_unordered(one, [(n, s) for s in range(SEEDS) for n in names], chunksize=4):
            for k, v in o.items():
                acc.setdefault((name, *k), []).append(v)
    q = lambda x, z: round(float(np.quantile(x, z)), 1) if x else ""        # noqa: E731
    rows, drows = [], []
    for name in (*names, "ALL"):
        for voice in ("LR", "HD"):
            for k in RULES:
                v = acc[name, voice, k] if name != "ALL" else [x for n in names for x in acc[n, voice, k]]
                s = lambda f: sum(x[f] for x in v)                          # noqa: E731, B023
                r = lambda a, b: round(s(a) / s(b), 4) if s(b) else ""      # noqa: E731, B023
                find, back = [y for x in v for y in x["find"]], [y for x in v for y in x["back"]]
                rows.append({"scenario": name, "voice": voice, "rule": k, "turns": s("turns"), "voice_unusable": r("unusable", "turns"), "voice_replaced_though_usable": r("false", "usable"), "text_beside_usable_voice": r("checked_though_usable", "usable"),
                             "not_offered_though_unusable": r("not_offered", "unusable"), "episodes": s("episodes"), "episodes_missed": r("episodes_missed", "episodes"), "found_after_s_median": q(find, .5), "found_after_s_p95": q(find, .95),
                             "voice_again_after_s_median": q(back, .5), "voice_again_after_s_p95": q(back, .95), "turns_that_got_through": r("through", "turns"), "data_turns": s("data"), "data_confirmed": r("confirmed", "data"),
                             "data_arrived_but_unknown": r("unknown", "data"), "data_lost": r("lost", "data"), "nothing_confirmed_shown": s("silent"), "of_these_text_arrived": r("silent_but_worked", "silent"),
                             "data_airtime_s_per_10min": round(s("airtime") / len(v), 1)})
            d = acc[name, voice, "data"] if name != "ALL" else [x for n in names for x in acc[n, voice, "data"]]
            t = np.array([y for x in d for y in x[0]], bool)
            un, pos, ages = t[~t[:, 0]], [y for x in d for y in x[1]], [y for x in d for y in x[2]]
            m = lambda x: round(float(np.mean(x)), 4) if len(x) else ""     # noqa: E731
            drows.append({"scenario": name, "voice": voice, "turns": len(t), "voice_unusable": m(~t[:, 0]), "text_arrives_when_voice_unusable": m(un[:, 1]), "text_confirmed_when_voice_unusable": m(un[:, 2]),
                          "position_arrives_when_voice_unusable": m([y for x in d for y in x[3]]), "nothing_at_all": m(~t[:, 0] & ~t[:, 1]),
                          **{"position_" + k.replace(",", "").replace(" ", "_"): m([x == k for x in pos]) for k in ("confirmed", "arrived, unknown to the sender", "not delivered", "no valid fix")},
                          "position_age_s_p95": q(ages, .95), "arrived_already_stale": m([x >= V.VALID_S for x in ages])})
    table("service_fallback.csv", rows)
    table("service_data.csv", drows)


def check():
    ref = [r for r in csv.DictReader(open(HERE / "results" / "blind_messages.csv")) if r["how"] == "blind, 4 tries"]
    out = []
    for r in ref:
        dop, asym = {"steady": (0, 0), "fading 1 Hz": (1., 0), "fading 10 Hz": (10., 0), "steady, answer 6 dB weaker": (0, -6)}[r["channel"]]
        c, v = float(r["cn0_dbhz"]), []
        for s in range(150):
            g = np.random.default_rng([s, int(c * 10), 81])
            f = lambda lv: lv + (T.rayleigh_db(6000, dop, g) if dop else np.zeros(6000))       # noqa: E731, B023
            v.append(V.exchange(T.Trace(f(c), f(c + asym)), 1., 0, r["message"], g, 99.))
        a, b = np.mean([x.delivered for x in v]), np.mean([x.confirmed for x in v])
        out.append({"channel": r["channel"], "message": r["message"], "cn0_dbhz": c, "delivered_waveform": r["delivered"], "delivered_model": round(a, 3), "confirmed_waveform": r["confirmed"], "confirmed_model": round(b, 3)})
    table("service_check.csv", out)
    for k in ("delivered", "confirmed"):
        d = np.array([float(x[k + "_model"]) - float(x[k + "_waveform"]) for x in out])
        print(k, "model - waveform: mean", d.mean().round(3), "worst", d.min().round(2), d.max().round(2))


# ---------------------------------------------------------------- the advisor
class Watch:
    """Voice in a fixed mode; notes at every press what an advisor would have shown."""
    def __init__(self, mode, src, p, log):
        self.mode, self.src, self.log, self.a = mode, src, log, X.ADAPTIVE[src](p)

    def heard(self, h): self.a.heard(h)
    def report(self, now): return self.a.report(now)
    def take(self, r, now): self.a.take(r, now)

    def choose(self, now):
        known = self.a.fresh(now) if hasattr(self.a, "fresh") else self.a.last is not None and now - self.a.last.at <= 45
        self.log.append((now, self.a.choose(now) if known else None))
        return self.mode


def advise(a):
    name, seed = a
    c, out = Conversation(name, seed), {}
    for mode in ("LR", "HD"):
        for label, src, p in ADVICE:
            log = []
            c.run(lambda _: Watch(mode, src, p, log))                       # noqa: B023
            log = dict(log)
            t = []
            for i, (at, _, w) in enumerate(c.turns):
                if at in log:
                    t.append((w, log[at], c.blocks(i, "HD").mean() >= .9, c.blocks(i, "LR").mean() - c.blocks(i, "HD").mean()))
            ch = sum(x != y for w in (0, 1) for q in [[z[1] for z in t if z[0] == w and z[1]]] for x, y in zip(q, q[1:]))
            hd = [x for x in t if x[1] == "HD"]
            lr = [x for x in t if x[1] == "LR"]
            out[mode, label] = np.array([len(t), len(hd), sum(x[2] for x in hd), len(lr), sum(x[2] for x in lr), sum(x[3] > .1 for x in lr), sum(x[2] for x in t), ch], float)
    return name, out


ADVICE = (("peer's report, 2 clean turns, 3 % / 10 %", "B directional", X.Params()), ("peer's report, 3 clean turns, 1 % / 10 %", "B directional", X.Params(up_turns=3, clean=.01)), ("peer's report, 3 clean turns, 30 s apart", "B directional", X.Params(up_turns=3, dwell_s=30)),
          ("own reception (counterexample)", "own signal only", X.Params()))


def advice():
    names, acc = list(scenarios()), {}
    with Pool(4) as p:
        for n, o in p.imap_unordered(advise, [(n, s) for s in range(SEEDS) for n in names], chunksize=4):
            for k, v in o.items():
                for m in (n, "ALL"):
                    acc.setdefault((m, *k), []).append(v)
    rows = []
    for (n, mode, label), v in sorted(acc.items(), key=lambda x: ([*names, "ALL"].index(x[0][0]), x[0][1])):
        s = np.sum(v, 0)
        f = lambda a, b: round(a / b, 4) if b else ""                       # noqa: E731
        rows.append({"scenario": n, "voice_in_use": mode, "advice_from": label, "turns": int(s[0]), "no_advice": f(s[0] - s[1] - s[3], s[0]), "says_HD": f(s[1], s[0]), "HD_advice_right": f(s[2], s[1]), "says_long_range": f(s[3], s[0]),
                     "long_range_advice_though_HD_was_fine": f(s[4], s[3]), "long_range_really_better": f(s[5], s[3]), "HD_was_fine": f(s[6], s[0]), "of_these_HD_advised": f(s[2], s[6]), "changes_per_10min": round(s[7] / len(v), 2)})
    table("service_advice.csv", rows)


if __name__ == "__main__":
    for k in sys.argv[1:] or ("check", "fallback", "advice"):
        t = time.time()
        {"check": check, "fallback": fallback, "advice": advice}[k]()
        print(k, round(time.time() - t), "s", flush=True)
