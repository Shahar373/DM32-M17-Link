"""Analytical and Monte-Carlo bounds. Imports nothing from S1 or S2.

Convention: complex baseband, noise two-sided density N0 per complex Hz, so the variance of a complex
sample at rate fs (white over the sample band) is N0*fs. C/N0 in dBHz = 10log10(P/N0). E/N0 = P*T/N0.
"""
import json, pathlib
from concurrent.futures import ProcessPoolExecutor
import numpy as np
from scipy.optimize import brentq
from scipy.special import ive
from scipy.stats import norm
db = lambda x: 10*np.log10(x)
OUT = pathlib.Path(__file__).resolve().parent.parent/"results"/"bounds.json"

def min_energy(k, eps):
    """Polyanskiy-Poor-Verdu 2011, minimum energy for k bits, unlimited bandwidth, coherent AWGN. Returns E/N0."""
    f = lambda e: (e - np.sqrt(2*e)*norm.isf(eps))/np.log(2) + .5*np.log2(e) - k
    return brentq(f, max(1.0, .3*k), 60+4*k)

def logI0(x): return np.log(ive(0, x)) + x

def mfsk_info(M, g, n=60000, seed=1):
    """Information density mean and variance (bits/symbol), non-coherent orthogonal M-FSK, Es/N0 = g, soft decisions."""
    r = np.random.default_rng(seed)
    z = (r.standard_normal((n, M)) + 1j*r.standard_normal((n, M)))/np.sqrt(2)
    z[:, 0] += np.sqrt(g)
    l = logI0(2*np.sqrt(g)*np.abs(z))
    m = l.max(1, keepdims=True)
    i = np.log2(M) + (l[:, 0] - m[:, 0] - np.log(np.exp(l-m).sum(1)))/np.log(2)
    return i.mean(), i.var()

GRID = np.arange(-9, 17.01, .5)          # Es/N0 in dB

def mfsk_table(M):
    """(mean, variance) of the information density on GRID; common random numbers keep the curve smooth."""
    return np.array([mfsk_info(M, 10**(g/10), 30000) for g in GRID])

def mfsk_need(tab, k, eps, T, Ts):
    """Smallest P/N0 (dBHz) at which k bits fit in T seconds of symbols of Ts seconds (normal approximation)."""
    n = T/Ts
    f = n*tab[:, 0] - np.sqrt(n*tab[:, 1])*norm.isf(eps) + .5*np.log2(n) - k
    if f[-1] < 0 or f[0] > 0: return None
    j = np.where(f < 0)[0][-1]
    return GRID[j] + .5*(-f[j])/(f[j+1]-f[j]) - db(Ts)

def limiter_loss(cnr):
    """Loss of narrowband SNR after an ideal hard limiter with in-band CNR `cnr` (small-CNR limit pi/4 = 1.05 dB).
    Monte Carlo of the coherent gain E[Re e^{j phase}] against the noise power 1 (unit-modulus output)."""
    r = np.random.default_rng(3); n = 400000
    x = np.sqrt(cnr)+(r.standard_normal(n)+1j*r.standard_normal(n))/np.sqrt(2)
    g = (x/np.abs(x)).real.mean()
    return g*g/(1-g*g)/cnr

if __name__ == "__main__":
    res = {"min_energy": [], "mfsk": [], "limiter": []}
    for k in (30, 60, 130, 300, 400, 500, 600, 800):
        for eps in (.1, .05, .01):
            e = min_energy(k, eps)
            res["min_energy"].append(dict(k=k, eps=eps, E_N0_dB=db(e), Eb_N0_dB=db(e/k),
                CN0_dBHz={str(T): db(e/T) for T in (3, 8, 15, 20, 25)}))
    Ms = (2, 4, 8, 16, 32, 64)
    with ProcessPoolExecutor(4) as ex: tabs = dict(zip(Ms, ex.map(mfsk_table, Ms)))
    for M in Ms:
        for Ts in (.02, .04, .08, .16):
            for k, T in ((450, 20), (600, 20), (130, 8)):
                c = mfsk_need(tabs[M], k, .05, T, Ts)
                if c is not None: res["mfsk"].append(dict(M=M, Ts=Ts, k=k, T=T, CN0_dBHz=c, Eb_N0_dB=c+db(T/k)))
    for c in (-25, -20, -15, -10, -5, 0):
        res["limiter"].append(dict(cnr_dB=c, snr_change_dB=db(limiter_loss(10**(c/10)))))
    OUT.write_text(json.dumps(res, indent=1))
    for r in res["min_energy"]:
        if r["eps"] == .05: print(r["k"], round(r["Eb_N0_dB"], 2), {a: round(b, 1) for a, b in r["CN0_dBHz"].items()})
    for r in res["mfsk"]: print(r["M"], r["Ts"], r["k"], r["T"], round(r["CN0_dBHz"], 2), round(r["Eb_N0_dB"], 2))
    print(res["limiter"])
