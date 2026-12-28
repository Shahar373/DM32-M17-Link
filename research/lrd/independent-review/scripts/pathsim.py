"""Receive-path simulator written for this review. Imports nothing from S1 or S2.

complex noise + 4-FSK at 24 kHz (white, variance N0*fs) -> channel filter -> exact band-limited interpolation to the detector's
rate -> one of many detector models -> audio low-pass -> 8 kHz -> phase sum -> non-coherent tone energies, time and frequency given.
Loss is measured against the closed-form error rate of orthogonal non-coherent 4-FSK, so it includes nothing hidden.
"""
import numpy as np
from math import comb
from numba import njit
from scipy import signal
from scipy.optimize import brentq

FB, FT, TWO = 24000, 8000, 2*np.pi
TONES = np.array([-100., -100/3, 100/3, 100.])
FULL = 32767/5.8                                         # Hz at the 16-bit rail
A_HZ = [0, 10, 50, 100, 1000, 2000, 2500, 3000, 3300, 3600, 4000]
A_DB = [.8, .8, .6, .6, 0, -.1, -1.4, -4.1, -12.4, -32.8, -60]

def ser4(es):
    return sum((-1)**(k+1)*comb(3, k)/(k+1)*np.exp(-k/(k+1)*es) for k in (1, 2, 3))
def loss_db(errors, n, es_db):
    p = (errors+.5)/(n+1)
    return float("inf") if p > .74 else es_db - brentq(lambda x: ser4(10**(x/10))-p, -30, 25)

def make_if(cn0, T, nsym, rng, half=3750., offset=0., notch=0., tones=TONES, pad=.1):
    """Filtered complex signal at 24 kHz, sent tones. notch: corner of a first-order DC block on I and Q, Hz."""
    k = rng.integers(0, len(tones), nsym)
    n = int(round(T*FB)); p = int(pad*FB)
    f = np.r_[np.zeros(p), np.repeat(tones[k], n), np.zeros(p)] + offset
    x = np.exp(1j*(TWO*np.cumsum(f)/FB + rng.uniform(0, TWO)))
    s = np.sqrt(FB/10**(cn0/10)/2)
    x += s*(rng.standard_normal(x.size) + 1j*rng.standard_normal(x.size))
    h = signal.firwin(161, half+400, window=("kaiser", 7), fs=FB)
    x = signal.oaconvolve(x, h, "same")
    if notch:
        b, a = signal.butter(1, notch, "high", fs=FB); x = signal.lfilter(b, a, x)
    return x, k

def up(z, m):
    if m == 1: return z
    n = z.size; Z = np.fft.fft(z); Y = np.zeros(n*m, complex)
    Y[:n//2] = Z[:n//2]; Y[-(n//2):] = Z[-(n//2):]
    return np.fft.ifft(Y)*m

@njit(cache=True)
def _pll(ph, k1, k2):
    out = np.empty(ph.size); th = 0.; w = 0.
    for i in range(ph.size):
        e = np.sin(ph[i]-th); w += k2*e; s = w + k1*e; th += s; out[i] = s
    return out

def step(u):
    return np.angle(u[1:]*np.conj(u[:-1]))
def det(z, kind, m, par=0.):
    """Detector output in Hz at rate m*24 kHz."""
    fs = m*FB; u = up(z, m)
    if kind == "wrap": d = step(u)                       # phase step modulo one turn: CORDIC / arctangent
    elif kind == "sat": d = np.clip(step(u), -TWO*par/fs, TWO*par/fs)
    elif kind == "sin": d = np.sin(step(u))              # limiter, delay, multiply (product detector on a limited signal)
    elif kind == "tri":                                  # limiter, delay, XOR: triangular S-curve
        d = step(u); d = np.where(np.abs(d) > np.pi/2, np.sign(d)*np.pi-d, d)
    elif kind == "cross":                                # I dQ - Q dI without a limiter, scaled by the mean power
        d = np.imag(u[1:]*np.conj(u[:-1]))/np.mean(np.abs(u)**2)
    elif kind == "floor":                                # the same, divided by the power with a floor (a guarded divider)
        p = np.abs(u[1:]*u[:-1]); d = np.imag(u[1:]*np.conj(u[:-1]))/(p+par*np.mean(p))
    elif kind == "pll":                                  # second-order loop, natural bandwidth par Hz
        w = TWO*par/fs; d = _pll(np.angle(u), 1.414*w, w*w)[1:]
    return np.r_[d[0], d]*fs/TWO

def audio(d, m, flat=False, sample="filter"):
    """Detector rate -> 8 kHz Hz-valued samples."""
    r = m*FB//FT
    if sample == "point": return d[::r]
    if sample == "window":
        c = np.r_[0, np.cumsum(d)]/ (m*FB); return np.diff(c[::r])*FT
    n = d.size; D = np.fft.rfft(d); k = n//r//2+1
    f = np.arange(k)*m*FB/n
    h = 10**(np.interp(f, A_HZ, A_DB)/20) if not flat else 10**(np.interp(f, [0, 3000, 3300, 3600, 4000], [0, 0, -12, -33, -60])/20)
    return np.fft.irfft(D[:k]*h, n//r)/r

def flatten(y):
    """Undo the known audio response up to 3.3 kHz."""
    f = np.fft.rfftfreq(y.size, 1/FT); g = 10**(-np.interp(f, A_HZ, A_DB)/20); g[f > 3300] = 0
    return np.fft.irfft(np.fft.rfft(y)*g, y.size)

def rebuild(y, gain=1.): return np.exp(1j*TWO*np.cumsum(y*gain)/FT)

def tone_errors(z8, k, T, offset=0., pad=.1, tones=TONES):
    n = int(round(T*FT)); p = int(pad*FT); t = np.arange(n)/FT
    s = z8[p:p+n*k.size].reshape(k.size, n)
    e = np.abs(s@np.exp(-1j*TWO*np.outer(t, tones+offset)))
    return int((e.argmax(1) != k).sum())
