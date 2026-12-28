"""FP3.1's strongest data frame and exchange, rebuilt from its published format, importing nothing from S1 or S2.
4800 sym/s, +-2400 Hz, RRC 0.2 at both ends, 368 bits, K = 7 rate 1/2 (178 information bits + 6 tail), header sent twice (240 + ...), ideal timing (flatters FP3.1).
-> results/fp31.json"""
import json, pathlib, sys, time
from concurrent.futures import ProcessPoolExecutor
import numpy as np
from numba import njit
from scipy import signal
import pathsim as P
G = (0o171, 0o133); SEED = 7_400_000; B4 = np.array([1, 3, -1, -3.])      # dibit 00 01 10 11
def rrc(b, os, span=16):
    t = np.arange(-span*os//2, span*os//2+1)/os+1e-9
    h = (np.sin(np.pi*t*(1-b))+4*b*t*np.cos(np.pi*t*(1+b)))/(np.pi*t*(1-(4*b*t)**2)); return h
@njit(cache=True)
def par(x):
    c = 0
    while x: c ^= x & 1; x >>= 1
    return c
@njit(cache=True)
def enc(u, g0, g1):
    s = 0; o = np.empty(2*u.size, np.uint8)
    for i in range(u.size):
        s = (s >> 1) | (int(u[i]) << 6); o[2*i] = par(s & g0); o[2*i+1] = par(s & g1)
    return o
@njit(cache=True)
def vit(L, n, g0, g1):
    M = np.full(64, -1e18); M[0] = 0; T = np.empty((n, 64), np.uint8)
    o0 = np.array([1.-2*par(s & g0) for s in range(128)]); o1 = np.array([1.-2*par(s & g1) for s in range(128)])
    for i in range(n):
        N = np.empty(64)
        for t in range(64):                                                  # t = new state = register >> 1
            b = -1e30; w = 0
            for x in (0, 1):
                r = (t << 1) | x; m = M[r & 63]+o0[r]*L[2*i]+o1[r]*L[2*i+1]
                if m > b: b = m; w = x
            N[t] = b; T[i, t] = w
        M = N
    s = 0; u = np.empty(n, np.uint8)
    for i in range(n-1, -1, -1):
        u[i] = s >> 5; s = ((s << 1) | T[i, s]) & 63
    return u
def frames(a):
    cn0, copies, seed, nf = a; r = np.random.default_rng([SEED, seed, copies, int(cn0*100)]); n = 368*copies//2; os = P.FB//4800
    nb = 184 if copies == 1 else 246                                         # header: 240 + 6 tail = 492 coded in 736, the rest repeated
    perm = r.permutation(368*copies); U = r.integers(0, 2, (nf, nb), np.uint8); U[:, -6:] = 0
    C = np.stack([np.resize(enc(u, *G), 368*copies)[perm] for u in U]).ravel(); lv = B4[2*C[::2]+C[1::2]]
    lv = np.r_[r.choice(B4, 40), lv, r.choice(B4, 40)]; x = np.zeros(lv.size*os); x[::os] = lv
    h = rrc(.2, os); f = signal.oaconvolve(x, h, "same")*800; sg = np.exp(1j*P.TWO*np.cumsum(f)/P.FB)
    s = np.sqrt(P.FB/10**(cn0/10)/2); z = sg+s*(r.standard_normal(x.size)+1j*r.standard_normal(x.size))
    z = signal.oaconvolve(z, signal.firwin(161, 3750+400, window=("kaiser", 7), fs=P.FB), "same")
    y = signal.oaconvolve(P.det(np.pad(z, (0, z.size % 2)), "wrap", 1)[:z.size], h/h.sum(), "same")
    k = np.arange(lv.size)*os; best = max(range(-2, 3), key=lambda d: np.corrcoef(y[np.clip(k+d, 0, y.size-1)], lv)[0, 1]); v = y[np.clip(k+best, 0, y.size-1)]
    g, o = np.polyfit(lv, v, 1); v = (v-o)/g; q = -(v[:, None]-B4)**2/2/np.var(v-lv)
    L = np.stack([np.logaddexp(q[:, 0], q[:, 1])-np.logaddexp(q[:, 2], q[:, 3]), np.logaddexp(q[:, 0], q[:, 2])-np.logaddexp(q[:, 1], q[:, 3])], 1)[40:-40].reshape(nf, -1)
    bad = 0; m = min(2*nb, 368*copies)
    for i in range(nf):
        d = np.empty(368*copies); d[perm] = L[i]; w = d[:m].copy(); e = d[m:]; w[:e.size] += e
        bad += (vit(w, nb, *G) != U[i]).any()
    return cn0, copies, bad, nf
def link(pf, ph, size, tries, r, deadline=30., comp=False):
    """Selective repeat: preamble + doubled header .12 s, 40 ms a frame, 18 bytes each, .2 s turn, .12 s answer (as S2 states FP3.1)."""
    n = -(-(size+10)//18); have = np.zeros(n, bool); t = 0.
    for _ in range(tries):
        k = max(1, int((~have).sum())); d = .12+.04*k
        if t+d+.32 > deadline: return False
        t += d; h = r.random() < ph
        if h: i = np.flatnonzero(~have); have[i[r.random(i.size) < pf]] = True
        t += .32
        if h and have.all() and r.random() < ph: return True
        t += .5
    return False
if __name__ == "__main__":
    t = time.time(); C = np.arange(42.5, 47.01, .5); nf = 40; J = [(float(c), k, s, nf) for c in C for k in (1, 2) for s in range(20)]; acc = {}
    with ProcessPoolExecutor(3) as ex:
        for c, k, b, n in ex.map(frames, J): v = acc.setdefault((c, k), [0, 0]); v[0] += b; v[1] += n
    fer = {k: [acc[(float(c), k)][0]/acc[(float(c), k)][1] for c in C] for k in (1, 2)}
    r = np.random.default_rng(SEED); out = []; fine = np.arange(42.5, 47.01, .1)
    lg = lambda k: np.interp(fine, C, np.log((np.array(fer[k])+1e-3)/(1.001-np.array(fer[k]))))
    p = {k: 1/(1+np.exp(lg(k))) for k in (1, 2)}
    for what, size in (("text, 178 bytes", 178), ("text compressed, 42 bytes", 42), ("position, 12 bytes", 12)):
        for tries in (3, 999):
            y = np.array([np.mean([link(a, b, size, tries, r) for _ in range(800)]) for a, b in zip(p[1], p[2])]); i = np.flatnonzero((y[1:] >= .9) & (y[:-1] < .9))
            lvl = None if not i.size else float(np.interp(.9, y[i[0]:i[0]+2], fine[i[0]:i[0]+2]))
            out.append(dict(message=what, tries="3" if tries == 3 else "30 s of repeats", confirmed90_dbhz=None if lvl is None else round(lvl, 2))); print(out[-1])
    for i, c in enumerate(C): print(c, fer[1][i], fer[2][i])
    pathlib.Path(__file__).resolve().parent.parent.joinpath("results/fp31.json").write_text(json.dumps(dict(label="SYNTHETIC, own code", seeds=SEED, frames_per_point=800, cn0=C.tolist(), fer_mcs1=fer[1], fer_header=fer[2], exchange=out), indent=1)); print(round(time.time()-t), "s")
