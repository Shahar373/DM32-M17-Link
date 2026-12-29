# SPDX-License-Identifier: MIT
"""The proposed time budgets, whole transactions with integration/lrd_svc.c at both ends (k9-tight): access to the channel - ordinary try - fallback burst - blind reception - answer - recognition. All
formats are open at the receiver. Time counts from "send"; confirmed = the sender's own code says so before the budget is over. SIMULATION; the ordinary try is phase 1's model of HD DATA.
y7_transactions.py budget                         -> budget.csv: the arithmetic, and how often an access wait leaves no room for the fallback (no signals)
y7_transactions.py options                        -> budget_options.csv: what a shorter window or a longer budget would change
y7_transactions.py run <name> <doppler,..> [runs] [two]  -> transactions_<name>.csv; name: free | access | access_window2s (an option, not adopted) | strong"""
import sys
import time

from sim4 import B, E, R, TIGHT, TWO, curve, np, run, save, show
from lrd import fp31 as P, units as U
import station as ST

PAIR = 7654321
KINDS = {"text": (448, 1040, 30.), "GPS": (96, 440, 18.), "short telemetry": (96, 440, 18.), "long telemetry": (176, 690, 23.)}      # bits, tones, budget
ORDINARY, KEY = 2.9, .12                                # the ordinary try's window; keying up (LRD-S3's figure)
OVER = 96 + 32 + 144                                    # tones that are not data
SPARE = .65                                             # what lrd_svc.c adds to burst and answer when it asks whether they still fit
GUESS = {"text": 22., "GPS": 21.4, "short telemetry": 21.4, "long telemetry": 21.6}
SLOT = .05                                              # FP3.1's channel access (m17_csma_poll): 40 ms slots looked at every 25 ms, one in four is taken


def access(r):
    return SLOT * float(r.geometric(.25))


def budget():
    r = np.random.default_rng(1)
    a, b = SLOT * r.geometric(.25, 200000), SLOT * r.geometric(.25, 200000)
    rows = []
    for k, (bits, n, whole) in KINDS.items():
        burst = (n + 128) * .02
        need = burst + 144 * .02 + SPARE
        room = whole - need                             # so late the fallback may begin
        rows.append(dict(kind=k, bits=bits, tones=n, budget_s=whole, ordinary_s=ORDINARY, burst_s=burst, turnaround_s=.55, answer_s=2.88, planned_end_s=ORDINARY + KEY + burst + .55 + 2.88, latest_start_s=room, spare_s=room - ORDINARY,
                         fallback_refused_if_window_moves=float((a + ORDINARY + b > room).mean()), fallback_refused_if_window_counts_from_send=float((ORDINARY + b > room).mean()), spare_for_1_percent_s=float(np.quantile(b, .99))))
    save("budget", rows, time.time())
    show(rows)


def options():
    """How much room makes the refusals go away, and what a shorter window costs the ordinary try. Arithmetic and phase 1's model; nothing here is adopted"""
    r = np.random.default_rng(2)
    a, b = SLOT * r.geometric(.25, 200000), SLOT * r.geometric(.25, 200000)
    rows = []
    for window in (2.9, 2.6, 2.3, 2., 1.7):
        ok = {}
        for lv in (46., 47., 48., 50., 55.):
            q = np.random.default_rng(3)
            x = np.full(int(12 / P.STEP_S), lv)
            ok[lv] = np.mean([np.isfinite(P.exchange(x, x, 56, q, 2, window)[1]) for _ in range(1500)])
        for more in (0., .5, 1.):
            room = 3.11 + more
            rows.append(dict(ordinary_window_s=window, budget_longer_by_s=more, spare_s=room - window, refused_one_wait_counts=float((window + b > room).mean()), refused_both_waits_count=float((a + window + b > room).mean()), **{f"ordinary_confirms_text_at_{q:g}": v for q, v in ok.items()}))
    save("budget_options", rows, time.time())
    show(rows)


def job(a):
    kind, cn0, doppler, seed, how, variant = a
    bits, _, whole = KINDS[kind]
    r = np.random.default_rng([seed, int(round(cn0 * 10)), sum(kind.encode()), 41])
    w = E.World(cn0, doppler=doppler)
    g, fs = E.shadow(w, whole + 8, r)
    cfo, drift, ppm = r.uniform(-1000, 1000), r.uniform(-1, 1), r.uniform(-10, 10)
    wait = [access(r), access(r)]                       # drawn always: the same radio path with and without
    if how != "access":
        wait = [0., 0.]
    A, C = (ST.Station(p, ms=0, variant=variant) for p in ([PAIR], [99, PAIR]))
    info = r.integers(0, 2, bits - 24).astype(np.uint8)
    msg = 32 * int(r.integers(8)) + int("".join(map(str, info[3:8])), 2)
    assert A.send(PAIR, msg, info, whole, True)
    out = dict(delivered=np.nan, confirmed=np.nan, by="", refused=0, wrong=0, shown=0, late=0, false=0)
    k = int(P.STEP_S * fs)
    lv = cn0 + U.db(np.abs(g[:g.size // k * k].reshape(-1, k)) ** 2 + 1e-9).mean(1)
    lv = lv[int(wait[0] / P.STEP_S):]
    got, conf, _, _ = P.exchange(lv, lv, bits // 8, r, 2, ORDINARY)
    if got == got:
        C.heard(PAIR, msg, info)
        out.update(delivered=wait[0] + got, shown=1)
    if conf == conf:
        A.ms = 1000 * (wait[0] + conf)
        A.normal_over(msg, True)
        A.poll()
        assert A.notes[-1][3] == ST.CONFIRMED
        return dict(out, confirmed=wait[0] + conf, by="ordinary")
    t = wait[0] + ORDINARY + wait[1]                    # first the channel, then the question whether everything still fits
    A.ms = 1000 * t
    A.normal_over(msg, False)
    A.poll()
    if A.busy != 2:
        return dict(out, refused=1)
    t += KEY
    A.ms += 1000 * KEY
    z = R.chip_tx(A.symbols(), 300.)
    burst = z.size / R.FS
    late = float(r.uniform(0, .032))                    # where the receiver's blocks lie
    x = R.dm32(E._way(z, t, g, fs, late, .7, cn0, cfo, drift, ppm, w, r), phase=float(r.uniform()))
    C.ms = 0
    for i in range(0, x.size - 255, 256):
        C.hear(x[i:i + 256])
        if C.notes and out["delivered"] != out["delivered"]:
            out["delivered"] = t + C.ms / 1000 - late
        if C.busy == 2:
            break
    out["shown"] += len(C.notes)
    out["wrong"] = int(any((np.unpackbits(np.frombuffer(q[4], np.uint8))[:info.size] != info).any() for q in C.notes))
    begin = C.ms / 1000 - late + float(r.uniform(0, .06))
    y = R.chip_tx(C.symbols(), 300.) if C.busy == 2 else np.zeros(int(2.88 * R.FS), complex)
    back = begin - burst if y.any() else .55
    x = R.dm32(E._way(y, t + burst, g, fs, back, .9, cn0, -cfo, -drift, -ppm, w, r), phase=float(r.uniform()))
    off = float(r.uniform(.03, .06))                    # going back to reception
    x = x[int(8000 * off):]
    A.ms += 1000 * off
    n0 = len(A.notes)
    for i in range(0, x.size - 255, 256):
        A.hear(x[i:i + 256])
        if len(A.notes) > n0:
            break
    A.ms = max(A.ms, 1000 * (whole + .1))
    A.poll()
    if A.notes[-1][3] == ST.CONFIRMED:
        at = A.notes[-1][0] / 1000
        out.update(confirmed=at, by="fallback", late=int(at > whole), false=int(not y.any()))
    return out


def part(name, dopplers, n, variant, t0):
    global ORDINARY
    how = "access" if name.startswith("access") else "free"
    ORDINARY = 2. if name == "access_window2s" else ORDINARY                    # the workers are forked after this
    spreads = {0.: (-1.6, -.8, 0., .8, 1.8), 1.: (0., 2., 4., 6., 9.), 10.: (-1., .5, 1.8, 3.2, 5.), 36.: (0., 1.6, 3.2, 4.8, 7.)}
    jobs = [(k, round(GUESS[k] + c, 2) if name != "strong" else c, d, s, how, variant) for k in KINDS for d in dopplers for c in (spreads[d] if name != "strong" else (12., 30., 40., 60.)) for s in range(n)]
    acc, rows = {}, []
    for j, o in zip(jobs, run(job, jobs, 2)):
        acc.setdefault((j[0], j[2]), {}).setdefault(j[1], []).append(o)
    for (k, d), h in acc.items():
        whole = KINDS[k][2]
        c = {q: np.mean([x["confirmed"] <= whole for x in v]) for q, v in h.items()}
        g = {q: np.mean([x["delivered"] == x["delivered"] for x in v]) for q, v in h.items()}
        sent = {q: np.mean([x["confirmed"] <= whole for x in v if not x["refused"]] or [0]) for q, v in h.items()}
        every = [x for v in h.values() for x in v]
        th, ts = (curve(list(v), list(v.values()), n) if name != "strong" else (np.nan,) * 3 for v in (c, sent))
        fine = [x["confirmed"] for x in every if x["by"] == "fallback"]
        rows.append(dict(kind=k, budget_s=whole, channel=how, doppler_hz=d, receiver=variant, confirmed90_dbhz=th[0], lo=th[1], hi=th[2], confirmed90_if_sent=ts[0], latest_s=max(fine, default=np.nan), median_s=float(np.median(fine)) if fine else np.nan,
                         by_ordinary=sum(x["by"] == "ordinary" for x in every), by_fallback=len(fine), refused=sum(x["refused"] for x in every), refused_but_delivered=sum(x["refused"] and x["delivered"] == x["delivered"] for x in every),
                         delivered_not_confirmed=sum(x["delivered"] == x["delivered"] and x["confirmed"] != x["confirmed"] for x in every), late=sum(x["late"] for x in every), wrong=sum(x["wrong"] for x in every), false_confirmed=sum(x["false"] for x in every),
                         shown_twice=sum(x["shown"] > 1 for x in every), exchanges=len(every), runs=n, confirmed=" ".join(f"{q:g}:{v:.2f}" for q, v in sorted(c.items())), delivered=" ".join(f"{q:g}:{v:.2f}" for q, v in sorted(g.items()))))
    tag = "_".join([name, *(["two_constants"] if variant == TWO else []), *(f"{d:g}hz" for d in dopplers if len(dopplers) == 1 or variant == TWO)])
    save("transactions_" + tag, rows, t0, seeds=f"0..{n - 1}")
    show([{q: x[q] for q in ("kind", "doppler_hz", "confirmed90_dbhz", "lo", "hi", "confirmed90_if_sent", "latest_s", "by_ordinary", "by_fallback", "refused", "delivered_not_confirmed", "late", "wrong", "false_confirmed", "shown_twice")} for x in rows])


if __name__ == "__main__":
    if sys.argv[1] == "budget":
        budget()
    elif sys.argv[1] == "options":
        options()
    else:
        v = TWO if sys.argv[-1] == "two" else TIGHT
        B.lib(v)
        ST.library(variant=v)
        part(sys.argv[2], [float(q) for q in sys.argv[3].split(",")], int(sys.argv[4]) if len(sys.argv) > 4 else 100, v, time.time())
