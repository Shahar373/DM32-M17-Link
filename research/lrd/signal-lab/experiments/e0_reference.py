#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FP3.1's frame on our chain, to tie our dB to the published ones: 4FSK 4800 symbols/s, +-2400 Hz, 368 bits, rate 1/2 K = 7 (HD DATA MCS 1) and M17's packet
code (K = 5, 11/12 punctured from 1/2), ideal timing, on (a) the earlier study's receiver, +-5 kHz, (b) the contract's +-3.75 kHz. Also IQ energies as a bound.
And: does the discriminator model depend on the simulation rate? -> results/reference_frames.csv, results/rate_check.csv"""
import time
import numpy as np
from scipy import signal
from common import load, run, save  # noqa: F401
from lrd import detect as D, fec as F, radio as R, units as U

PUBLISHED = {"mcs1": {43: .94375, 44: .69375, 45: .31, 46: .08, 47: .015}, "m17_packet": {43: .99625, 44: .92, 45: .65875, 46: .30375, 47: .10375, 48: .02625}}
LV = np.array([-3., -1., 1., 3.])


def frames(a, doppler=0.):
    kind, half, cn0, seed = a
    r, nf = np.random.default_rng([seed, int(cn0 * 10), int(half), len(kind)]), 40
    n = 368
    gens, info = {"mcs1": (F.K7, 178), "header_x2": (F.K7, 240), "m17_packet": (F.K5, 206)}[kind]
    copies = 2 if kind == "header_x2" else 1
    code = F.Conv(info, n, gens, tb=False, crc=0)
    perm = np.arange(n) * 229 % n
    u = r.integers(0, 2, (nf, code.k)).astype(np.uint8)
    c = np.stack([np.tile(code.encode(x)[perm], copies) for x in u]).ravel()
    lv = LV[D.map_tones(c, 4)]
    lv = np.concatenate([[3., -3.] * 8, lv, [3., -3.] * 8])
    z = R.Channel(cn0, doppler=doppler).apply(R.chip_tx(lv, 2400.), r, .02, .02)
    x = R.linear(R.dm32(z, R.Dm32(half_hz=half)))
    # receive filter: the pulse again, at 48 kHz; ideal timing, level and offset by least squares on each frame
    y = signal.resample_poly(x, 6, 1)
    h = R.rrc(.2, 10, 6)                                        # 10 samples a symbol
    y = np.convolve(y, h / h.sum(), "same")
    s = y[960 + 5 + 10 * np.arange(lv.size)][16:-16].reshape(nf, -1)
    w = lv[16:-16].reshape(nf, -1)
    bad = wrong_bits = 0
    for i in range(nf):
        g, o = np.polyfit(w[i], s[i], 1)
        v = (s[i] - o) / g
        q = -(v[:, None] - LV) ** 2 / 2 / np.var(v - w[i])
        B = D.gray(4).astype(bool)
        L = np.stack([np.logaddexp.reduce(q[:, ~B[:, j]], 1) - np.logaddexp.reduce(q[:, B[:, j]], 1) for j in (0, 1)], 1).ravel()
        M = np.empty(n)
        M[perm] = L.reshape(copies, n).sum(0)
        wrong_bits += int(((L < 0) != c.reshape(nf, -1)[i]).sum())
        bad += (code.decode(M)[0] != u[i]).any()
    return kind, half, cn0, bad, nf, wrong_bits / c.size


def rates(a):
    fs, cn0, seed = a
    r, T, n = np.random.default_rng([seed, fs]), .03, 1200
    k = r.integers(0, 4, n)
    z = R.Channel(cn0).apply(R.ideal_tx(np.array([-100., -100 / 3, 100 / 3, 100.])[k], T, fs), r, .1, .1, fs)
    z = signal.oaconvolve(z, signal.firwin(int(6 * fs / 3750) | 1, 3750., fs=fs, window=("kaiser", 6)), "same")
    d = np.zeros(z.size)
    d[1:] = np.angle(z[1:] * np.conj(z[:-1])) * fs / 2 / np.pi
    h = signal.firwin2(int(fs / 20) | 1, np.r_[R.AUDIO_HZ, fs / 2], 10 ** (np.r_[R.AUDIO_DB, -80] / 20), fs=fs)
    x = np.round(signal.oaconvolve(d, h, "same")[::fs // 8000] * 5.8)
    e = D.energies(R.remod(np.clip(x, -32768, 32767)), .1, 0., np.array([-100., -100 / 3, 100 / 3, 100.]), T, n)
    return fs, cn0, int((e.argmax(1) != k).sum()), n


if __name__ == "__main__":
    t = time.time()
    J = [(k, h, c, s) for k in ("mcs1", "m17_packet") for h in (5000., 3750.) for c in (43, 44, 45, 46, 47, 48) for s in range(10)]
    acc = {}
    for *k, b, n, _ in run(frames, J, 4):
        a = acc.setdefault(tuple(k), [0, 0])
        a[0] += b
        a[1] += n
    rows = [dict(frame=k[0], channel_filter_half_hz=k[1], cn0_dbhz=k[2], frame_errors=b, frames=n, fer=b / n, lo95=U.wilson(b, n)[0], hi95=U.wilson(b, n)[1], published_fer=PUBLISHED[k[0]].get(k[2], "") if k[1] == 5000 else "") for k, (b, n) in acc.items()]
    save("reference_frames", rows, t, seeds="0..9")
    for x in rows:
        print(*x.values())
    t = time.time()
    acc = {}
    for fs, c, b, n in run(rates, [(fs, c, s) for fs in (24000, 48000, 96000, 192000) for c in (20, 24) for s in range(4)]):
        a = acc.setdefault((fs, c), [0, 0])
        a[0] += b
        a[1] += n
    rows = [dict(simulation_rate_hz=k[0], cn0_dbhz=k[1], symbol_errors=b, symbols=n, ser=b / n, ser_iq_exact=U.ser_mfsk_nc(U.esn0(k[1], .03), 4)) for k, (b, n) in acc.items()]
    save("rate_check", rows, t)
    for x in rows:
        print(*x.values())
