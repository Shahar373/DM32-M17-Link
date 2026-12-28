"""Refits S2's published counts with three curve shapes and parametric bootstrap; bounds for events never seen. usage: LRD_S2=... python scripts/exp_stats.py -> results/stats.json"""
import csv, json, os, pathlib
import numpy as np
from scipy.optimize import minimize
from scipy.stats import norm, beta
R = pathlib.Path(os.environ["LRD_S2"])/"results"; r = np.random.default_rng(7_600_000)
F = dict(logistic=lambda x: 1/(1+np.exp(-x)), probit=norm.cdf, gumbel=lambda x: np.exp(-np.exp(-x)))
INV = dict(logistic=lambda p: np.log(p/(1-p)), probit=norm.ppf, gumbel=lambda p: -np.log(-np.log(p)))
def fit(c, k, n, f):
    nll = lambda v: -np.sum(k*np.log(np.clip(F[f](np.exp(v[1])*(c-v[0])), 1e-9, 1))+(n-k)*np.log(np.clip(1-F[f](np.exp(v[1])*(c-v[0])), 1e-9, 1)))
    b = min((minimize(nll, [c[np.argmin(abs(k/n-.5))], s], method="Nelder-Mead") for s in (0., 1.)), key=lambda o: o.fun); return b.x, b.fun
out = []
for name in ("final_text", "final_position", "final_fallback"):
    g = {}
    for x in csv.DictReader(open(R/(name+".csv"))):
        if float(x["rayleigh_doppler_hz"]) == 0: g.setdefault((x["plan"], x["information_bits"]), []).append((float(x["cn0_dbhz"]), round(float(x["confirmed"])*int(x["trials"])), int(x["trials"])))
    for key, v in g.items():
        c, k, n = np.array(sorted(v), float).T
        if len(c) < 3: continue
        at = {}
        for f in F:
            p, nll = fit(c, k, n, f); at[f] = [round(float(p[0]+INV[f](q)/np.exp(p[1])), 2) for q in (.5, .9, .99)]
        p, _ = fit(c, k, n, "logistic"); b = []
        for _ in range(300):
            q, _ = fit(c, r.binomial(n.astype(int), F["logistic"](np.exp(p[1])*(c-p[0]))), n, "logistic"); b.append([q[0]+INV["logistic"](z)/np.exp(q[1]) for z in (.9, .99)])
        lo, hi = np.percentile(b, [2.5, 97.5], 0); inside = int(np.sum((k/n > .02) & (k/n < .98)))
        out.append(dict(file=name, plan=key[0], bits=int(key[1]), points=len(c), points_on_slope=inside, runs=int(n.sum()), dbhz_50_90_99=at, ci90=[round(float(lo[0]), 2), round(float(hi[0]), 2)], ci99=[round(float(lo[1]), 2), round(float(hi[1]), 2)])); print(out[-1])
up = lambda n: float(beta.ppf(.95, 1, n))
z = {f"none in {n}": f"below {up(n):.2g}" for n in (24, 60, 200, 15976)}; z["none in 40 (stress cell), true success at least"] = round(1-up(40), 3); z["share right in 40 of 40, two-sided 95 % lower end"] = round(float(beta.ppf(.025, 40, 1)), 3); z["none in 1 h"] = "below 3.0 an hour"; z["none in 2.6 h"] = f"below {3/2.6:.2f} an hour"
print(z); pathlib.Path(__file__).resolve().parent.parent.joinpath("results/stats.json").write_text(json.dumps(dict(fits=out, never_seen_upper95=z), indent=1))
