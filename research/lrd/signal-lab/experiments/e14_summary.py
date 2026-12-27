#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""From counts to thresholds: a logistic curve through each sensitivity curve by maximum likelihood, 95 % intervals by redrawing the counts, and the
balance of where the gain comes from. Reads results/*.csv -> results/thresholds.csv, results/attribution.csv, results/ranking.csv"""
import numpy as np
from common import RES, load, save
from scipy.optimize import minimize
from lrd import units as U

LOGIT = {p: np.log(p / (1 - p)) for p in (.5, .9, .95, .99)}


def fit(c, k, n):
    """-> level of 50 %, slope per dB. A weak prior keeps the slope finite when only one point is between 0 and 1."""
    c, k, n = map(np.asarray, (c, k, n))
    m0 = np.interp(.5, np.maximum.accumulate(k / n) + np.arange(c.size) * 1e-6, c)

    def cost(v):
        g = np.exp(v[1]) * (c - v[0])
        return float(np.sum(n * np.logaddexp(0, g) - k * g)) + .5 * ((v[1] - np.log(2.5)) / .8) ** 2
    r = minimize(cost, [m0, np.log(2.5)], method="Nelder-Mead", options=dict(xatol=1e-3, fatol=1e-4))
    return r.x[0], np.exp(r.x[1])


def levels(c, k, n, seed=1, draws=200):
    m, s = fit(c, k, n)
    r = np.random.default_rng(seed)
    p = 1 / (1 + np.exp(-s * (np.asarray(c) - m)))
    b = np.array([fit(c, r.binomial(np.asarray(n, int), p), n) for _ in range(draws)])
    out = {}
    for q, z in LOGIT.items():
        v = b[:, 0] + z / b[:, 1]
        out[f"cn0_{int(q * 100)}"], out[f"cn0_{int(q * 100)}_lo"], out[f"cn0_{int(q * 100)}_hi"] = m + z / s, float(np.quantile(v, .025)), float(np.quantile(v, .975))
    return out


def curves():
    """Every sensitivity curve of confirmed delivery: (label fields) -> levels, counts."""
    out = {}
    for f in sorted([*RES.glob("exchange_*.csv"), *RES.glob("final_*.csv")]):
        for r in load(f.stem):
            key = (f.stem, r["plan"], int(r["information_bits"]), r.get("receiver", "remod"), r["rayleigh_doppler_hz"], r.get("rician_k_db", ""), r.get("back_db", 0.))
            out.setdefault(key, []).append((r["cn0_dbhz"], round(r["confirmed"] * r["trials"]), r["trials"], round(r["delivered"] * r["trials"])))
    return out


if __name__ == "__main__":
    rows = []
    for (f, plan, k, rx, d, kdb, back), v in curves().items():
        c, ok, n, dl = map(list, zip(*sorted(v)))
        if max(ok) < .5 * n[int(np.argmax(ok))]:
            continue
        ev = {"iq": "IDEAL SIMULATION", "remod": "REALISTIC SIMULATION"}.get(rx, "HARDWARE-CONSTRAINED SIMULATION")
        if f.startswith("final"):
            ev = "HARDWARE-CONSTRAINED SIMULATION"
        a = levels(c, ok, n)
        rows.append(dict(source=f, plan=plan, information_bits=k, receiver=rx, rayleigh_doppler_hz=d, rician_k_db=kdb, back_db=back, trials=int(sum(n)), **a, snr_12k5_at_90=a["cn0_90"] - U.db(12500), delivered_90=levels(c, dl, n, draws=2)["cn0_90"],
                         reached_99="yes" if any(o / m >= .99 for o, m in zip(ok, n)) else "extrapolated", evidence=ev))
    Y = load("yardstick")
    for w in dict.fromkeys(r["message"] for r in Y):
        for t in ("3", "until 30 s"):
            for d in (0., 1., 10.):
                v = [r for r in Y if (r["message"], str(r["tries"]).split(".")[0], r["rayleigh_doppler_hz"]) == (w, t, d)]
                x, y = [r["cn0_dbhz"] for r in v], [r["confirmed"] for r in v]
                rows.append(dict(source="yardstick", plan=f"FP3.1 HD DATA, {t} {'tries' if t == '3' else ''}: {w}".replace(" :", ":"), information_bits="", receiver="today's", rayleigh_doppler_hz=d, trials=int(sum(r["runs"] for r in v)), **{f"cn0_{int(100 * q)}": U.threshold(x, y, q) for q in LOGIT},
                                 snr_12k5_at_90=U.threshold(x, y, .9) - U.db(12500), reached_99="yes", evidence="HARDWARE-CONSTRAINED SIMULATION, fast model"))
    save("thresholds", rows)
    for r in rows:
        print(f"{r['source']:22} {r['plan'][:58]:58} k{r['information_bits']} {r['receiver']:7} fd{r['rayleigh_doppler_hz']:.0f} {'K' + str(r.get('rician_k_db')) if r.get('rician_k_db') not in ('', None) else ''} {r.get('back_db', '')} 50% {r['cn0_50']:.1f}  90% {r['cn0_90']:.1f} [{r.get('cn0_90_lo', np.nan):.1f} {r.get('cn0_90_hi', np.nan):.1f}]  95% {r['cn0_95']:.1f}  99% {r['cn0_99']:.1f}")

    def at(q, **w):
        x = [r for r in rows if all(r.get(k) == v for k, v in w.items())]
        assert len(x) == 1, (w, len(x))
        return x[0]["cn0_" + q]
    B = load("yardstick_bound")
    need = lambda bits: float(np.interp(np.log(bits), np.log([b["bits_in_26_s"] for b in B]), [b["cn0_dbhz"] for b in B]))       # noqa: E731
    out = []
    for task, big, small, k, size in (("100 Hebrew characters", "100 Hebrew characters, UTF-8", "100 Hebrew characters, compressed", 448, 1424), ("position", "position, FP3.1 body", "position, 72 bits", 96, 96)):
        y = lambda t, w: at("90", source="yardstick", plan=f"FP3.1 HD DATA, {t}: {w}", rayleigh_doppler_hz=0.)      # noqa: E731, B023
        steps = [("FP3.1 as it is, three tries", y("3 tries", big), "HARDWARE-CONSTRAINED SIMULATION, fast model"), ("+ 30 s of repeats of missing frames", y("until 30 s", big), "HARDWARE-CONSTRAINED SIMULATION, fast model"),
                 ("+ compression", y("until 30 s", small), "HARDWARE-CONSTRAINED SIMULATION, fast model"), ("+ all copies added perfectly, timing given (no such receiver)", need(k + 15), "THEORETICAL BOUND on simulated soft bits"),
                 ("LRD-L: spread two-level FSK on the frequency samples", at("90", source="exchange_linear", plan="LRD-L, 1 try", information_bits=k, rayleigh_doppler_hz=0.), "REALISTIC SIMULATION"),
                 ("LRD-M: narrow tones on the re-modulated samples, radio-sized receiver", at("90", source="final_" + ("text" if k > 96 else "position"), plan="LRD-M radio, 60 ms", information_bits=k), "HARDWARE-CONSTRAINED SIMULATION")]
        iq = at("90", source="exchange_sdr", plan="LRD-M 60 ms, 1 try", information_bits=k)
        steps.append(("the same burst into an IQ receiver (both ends)", iq, "IDEAL SIMULATION"))
        for i, (n, c, e) in enumerate(steps):
            out.append(dict(task=task, step=n, cn0_90_confirmed=c, better_than_fp31_as_is=steps[0][1] - c, better_than_fp31_equal_time=steps[1][1] - c, evidence=e))
            print(f"{task:24} {n:72} {c:.1f}  {steps[0][1] - c:+.1f} {steps[1][1] - c:+.1f}")
    save("attribution", out)
