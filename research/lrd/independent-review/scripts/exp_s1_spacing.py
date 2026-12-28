"""S1's 80 tones/s with D = 300 Hz: spacing 2D/3 = 200 Hz = 2.5/T, not a multiple of 1/T. What does it cost? -> results/s1_spacing.json"""
import json, pathlib
import numpy as np
from scipy.optimize import brentq
import pathsim as P
rows = []
for rate, D in ((80, 300.), (80, 240.), (80, 360.), (50, 300.)):
    for c in (26., 28.):
        r = np.random.default_rng([7_800_000, rate, int(D), int(c)]); t = D*np.array([-1, -1/3, 1/3, 1]); a = [0, 0]; b = 0; n = 0
        for _ in range(4):
            z, k = P.make_if(c, 1/rate, 2500, r, tones=t); w = P.rebuild(P.flatten(P.audio(P.det(z, "wrap", 1), 1)))
            for i, u in enumerate((z[::3], w)): a[i] += P.tone_errors(u, k, 1/rate, tones=t)
            n += 2500
        es = c-10*np.log10(rate); rows.append(dict(rate=rate, dev_hz=D, spacing_T=round(2*D/3/rate, 2), cn0_dbhz=c, ser_iq=a[0]/n, ser_dm32=a[1]/n, loss_iq_db=round(P.loss_db(a[0], n, es), 2), loss_dm32_db=round(P.loss_db(a[1], n, es), 2))); print(*rows[-1].values(), sep=" | ")
pathlib.Path(__file__).resolve().parent.parent.joinpath("results/s1_spacing.json").write_text(json.dumps(dict(label="SYNTHETIC", rows=rows), indent=1))
