"""S2's receiver on receiver noise with fresh seeds: openings and accepted texts. usage: LRD_S2=... python scripts/exp_false.py [minutes] -> results/false_noise.json"""
import json, os, pathlib, sys, time
from concurrent.futures import ProcessPoolExecutor
S2 = pathlib.Path(os.environ["LRD_S2"]); sys.path[:0] = [str(S2/"src")]
import numpy as np
from scipy.stats import chi2
from lrd import exchange as E, modem as X, radio as R
G = [[p.mode for p in E.radio_plans(ms).values()] for ms in (60, 30)]
def job(s):
    r = np.random.default_rng([7_500_000, s]); y = R.front(R.Channel(30.).apply(np.zeros(60*R.FS, complex), r, 0, 0), "remod", r)
    v = [e for g in G for e in X.listen(y, g, list(range(1, 17)), tries=5, bits8=True)]
    return [sum(e["mode"].reps == k for e in v) for k in (288, 144)]+[sum(e["info"] is not None for e in v)]
if __name__ == "__main__":
    t = time.time(); n = int(sys.argv[1]) if len(sys.argv) > 1 else 120
    with ProcessPoolExecutor(3) as ex: a = np.array(list(ex.map(job, range(n))))
    k = a.sum(0); h = n/60; ci = lambda c: [round(float(chi2.ppf(.025, 2*c)/2/h if c else 0), 2), round(float(chi2.ppf(.975, 2*c+2)/2/h), 2)]
    o = dict(label="SYNTHETIC, S2's code", hours=h, openings_60ms=int(k[0]), openings_30ms=int(k[1]), per_hour=(k[0]+k[1])/h, per_hour_95=ci(k[0]+k[1]), accepted=int(k[2]), accepted_per_hour_upper95_one_sided=round(3/h, 2))
    print(o, round(time.time()-t), "s"); pathlib.Path(__file__).resolve().parent.parent.joinpath("results/false_noise.json").write_text(json.dumps(o, indent=1, default=float))
