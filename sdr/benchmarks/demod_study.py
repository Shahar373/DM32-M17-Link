# SPDX-License-Identifier: MIT
"""Symbol-level study: how much could a coherent (or phase-tracking sequence) demodulator gain over the FM
discriminator the core uses? SYNTHETIC; nothing touches hardware or transmits. Assessment only: no detector here is
wired into a receiver.

    PYTHONPATH=sdr:host/sdk/python python sdr/benchmarks/demod_study.py [--symbols 20000] [--out sdr/results/demod_study]

Signal model (the core's modulator, ``m17_modulate_baseband``): 4FSK symbols a in {-3,-1,+1,+3} at 4800 Bd, upsampled
to 48 kS/s (sps 10), shaped by the core's RRC taps (alpha 0.5, span 8, energy-normalised: area = 1 symbol), 800 Hz
per unit -> continuous-phase FM, phase step per symbol a*pi/3 (effective modulation index h = 1/3). Complex AWGN at
Es/N0; CNR in 12.5 kHz = Es/N0 - 10*log10(12500/4800) = Es/N0 - 4.16 dB.

Detectors (all with ideal symbol timing, so only the demodulation is compared):

D1 ``discriminator``: channel low-pass (6 kHz), FM discriminator, RRC matched filter (unit DC gain), sample at the
   symbol centre, slice at 0 and +-1600 Hz. This is the core's chain without its sync fit (gain/DC are ideal here).
D2 ``mlse_genie``: coherent maximum-likelihood sequence detection (Viterbi) over the CPM trellis with the carrier
   phase known. The receiver's pulse model is the RRC truncated to +-2 symbols (renormalised to area 1), so the
   trellis has 4^3 symbol states x 6 phase states = 384 states; the truncation residual is part of the result.
   An upper bound for any practical coherent receiver with this model.
D3 ``mlse_psp``: the same trellis with per-survivor phase tracking (PSP, second-order loop per state: phase and
   frequency). Unknown random carrier phase and a residual frequency offset (default 25 Hz) are applied; the
   tolerance table shows what happens when the residual is not pre-corrected.

Coded study (``--coded-frames``): the core's rate 1/2 K=5 code over 4FSK; FER/BER after Viterbi for the\ndiscriminator with the core's bounded soft demapper, the discriminator with hard decisions, and the two MLSE\ndetectors with hard decisions (a soft-output MLSE, SOVA or max-log BCJR, is not implemented here).\n\nOutputs uncoded symbol error rate (SER) and bit error rate (Gray map of M17: 01 +3, 00 +1, 10 -1, 11 -3) per Es/N0,
and the Es/N0 each detector needs for SER 1e-1, 5e-2 and 1e-2 (log-linear interpolation).
"""
from __future__ import annotations

import argparse
import json
import math
import pathlib
import platform
import time

import numpy as np

FS = 48_000.0
SPS = 10
T = SPS / FS
DEV = 800.0
LEVELS = np.array([-3, -1, 1, 3])
GRAY = {3: (0, 1), 1: (0, 0), -1: (1, 0), -3: (1, 1)}


def rrc_taps(sps: int = SPS, span: int = 8, a: float = 0.5) -> np.ndarray:
    """The core's m17_rrc_taps (energy-normalised: sum h^2 = sps)."""
    n = span * sps + 1
    t = (np.arange(n) - (n - 1) // 2) / sps
    h = np.empty(n)
    for i, ti in enumerate(t):
        if abs(ti) < 1e-9:
            h[i] = 1.0 - a + 4.0 * a / math.pi
        elif abs(abs(ti) - 1.0 / (4.0 * a)) < 1e-9:
            h[i] = a / math.sqrt(2) * ((1 + 2 / math.pi) * math.sin(math.pi / (4 * a))
                                       + (1 - 2 / math.pi) * math.cos(math.pi / (4 * a)))
        else:
            h[i] = (math.sin(math.pi * ti * (1 - a)) + 4 * a * ti * math.cos(math.pi * ti * (1 + a))) / (
                math.pi * ti * (1 - (4 * a * ti) ** 2))
    return h * math.sqrt(sps / np.sum(h * h))


TX_TAPS = rrc_taps()


def modulate(sym: np.ndarray) -> tuple[np.ndarray, int]:
    """Unit-amplitude complex baseband at 48 kS/s; returns (z, centre sample of symbol 0)."""
    n = (len(sym) + 8) * SPS
    f = np.zeros(n)
    up = np.zeros(n)
    c0 = 4 * SPS
    up[c0 + np.arange(len(sym)) * SPS] = sym
    half = (len(TX_TAPS) - 1) // 2
    f = np.convolve(up, TX_TAPS)[half:half + n] * DEV
    ph = 2 * np.pi * np.cumsum(f) / FS
    return np.exp(1j * ph).astype(np.complex128), c0


def awgn(z: np.ndarray, esn0_db: float, rng) -> np.ndarray:
    # Es = 1 * T (unit amplitude); noise variance per complex sample = fs * N0 = SPS / (Es/N0)
    var = SPS / 10 ** (esn0_db / 10)
    return z + rng.normal(0, math.sqrt(var / 2), (len(z), 2)).view(np.complex128).ravel()


def lowpass(cut_hz: float, ntaps: int = 81) -> np.ndarray:
    n = np.arange(ntaps) - (ntaps - 1) / 2
    h = np.sinc(2 * cut_hz / FS * n) * np.blackman(ntaps)
    return h / h.sum()


def det_discriminator(r: np.ndarray, c0: int, nsym: int, chan_hz: float = 6000.0) -> np.ndarray:
    lp = lowpass(chan_hz)
    x = np.convolve(r, lp, mode="same")
    d = np.angle(x[1:] * np.conj(x[:-1])) * FS / (2 * np.pi)
    d = np.concatenate([[0.0], d])
    rx = TX_TAPS / TX_TAPS.sum()
    y = np.convolve(d, rx, mode="same")
    s = y[c0 + np.arange(nsym) * SPS]
    # the RRC+RRC cascade restores the levels to about a*800 Hz at the centres
    return LEVELS[np.digitize(s, [-1600.0, 0.0, 1600.0])]


class Trellis:
    """CPM trellis for the truncated pulse: state = (a_{k-1}, a_k, a_{k+1}) x phase index (multiple of pi/3)."""

    def __init__(self, span: int = 4):
        assert span == 4
        g = rrc_taps(span=span)                   # +-2 symbols, 41 taps
        g = g * (SPS / g.sum())                   # area 1 symbol: phase step a*pi/3 exactly
        q = np.concatenate([[0.0], np.cumsum(g)]) / FS     # q[i]: integral up to tap i (seconds-weighted)
        self.q = q
        self.L = len(g)                           # 41
        self.half = (len(g) - 1) // 2             # 20 = 2 symbols
        # waveform of the interval [c_k, c_k + SPS) for every (a_{k-1}, a_k, a_{k+1}, a_{k+2}) -> phase relative
        # to theta (the phase accumulated by symbols <= k-2)
        idx = np.arange(SPS)
        W = np.zeros((4, 4, 4, 4, SPS), np.complex128)
        for i1 in range(4):
            for i2 in range(4):
                for i3 in range(4):
                    for i4 in range(4):
                        ph = np.zeros(SPS)
                        for off, ii in zip((-1, 0, 1, 2), (i1, i2, i3, i4)):
                            # sample c_k + n relative to the centre of symbol k+off: m = n - off*SPS
                            m = idx - off * SPS
                            pos = np.clip(m + self.half + 1, 0, len(q) - 1)   # q index: taps up to and incl. m
                            ph += 2 * np.pi * DEV * LEVELS[ii] * q[pos]
                        W[i1, i2, i3, i4] = np.exp(1j * ph)
        self.W = W.reshape(256, SPS)
        self.theta = np.exp(1j * np.pi / 3 * np.arange(6))

    def run(self, r: np.ndarray, c0: int, nsym: int, known, psp: bool = False, mu: float = 0.15,
            nu: float = 0.006) -> np.ndarray:
        """Viterbi over symbols 0..nsym-1 given the first three (``known``). Interval k (samples c_k .. c_k+SPS)
        decides symbol k+2."""
        nst = 64 * 6
        INF = -1e30
        # start: symbols 0..2 are known (in M17 the sync word plays this role) and nothing was sent before them,
        # so the phase accumulated by symbols <= -1 is 0. The first branch is interval 1 (a_0, a_1, a_2, a_3).
        metric = np.full(nst, INF)
        i0, i1_, i2_ = (int(np.searchsorted(LEVELS, v)) for v in known)
        metric[((i0 * 4 + i1_) * 4 + i2_) * 6] = 0.0
        phi = np.zeros(nst)          # per-survivor phase (rad) and frequency (rad/symbol): 2nd-order loop
        wf = np.zeros(nst)
        nsteps = nsym - 3
        back = np.zeros((nsteps, nst), np.int16)
        # predecessor table: state (i2, i3, i4, p) at the next step comes from (i1, i2, i3, p') with
        # p = p' + level(i1) (in pi/3 units, mod 6)
        st = np.arange(nst)
        i2s, i3s, i4s, ps = (st // 6) // 16, ((st // 6) // 4) % 4, (st // 6) % 4, st % 6
        preds = np.zeros((nst, 4), np.int64)
        for i1 in range(4):
            pp = (ps - LEVELS[i1]) % 6
            preds[:, i1] = ((i1 * 4 + i2s) * 4 + i3s) * 6 + pp
        widx = np.stack([((i1 * 4 + i2s) * 4 + i3s) * 4 + i4s for i1 in range(4)], axis=1)   # (nst, 4)
        thp = np.stack([self.theta[preds[:, i1] % 6] for i1 in range(4)], axis=1)
        for step in range(nsteps):
            k = step + 1
            a = c0 + k * SPS
            seg = r[a:a + SPS]
            c = self.W.conj() @ seg                  # (256,)
            cand = c[widx] * thp.conj()              # (nst, 4): correlation with the hypothesis at theta=0 phase
            if psp:
                cand = cand * np.exp(-1j * phi[preds])
            bm = cand.real
            tot = metric[preds] + bm
            j = np.argmax(tot, axis=1)
            metric = tot[np.arange(nst), j]
            back[step] = j
            if psp:
                chosen = cand[np.arange(nst), j]
                pj = preds[np.arange(nst), j]
                e = np.angle(chosen)
                wf = wf[pj] + nu * e
                phi = phi[pj] + mu * e + wf
            metric -= metric.max()
        # traceback from the best state
        s = int(np.argmax(metric))
        out = np.zeros(nsym, np.int64)
        for step in range(nsteps - 1, -1, -1):
            out[step + 3] = (s // 6) % 4          # i4 = symbol k+2 = step+3
            s = int(preds[s, back[step, s]])
        out[:3] = [int(np.searchsorted(LEVELS, v)) for v in known]
        return LEVELS[out]


def errors(ref: np.ndarray, est: np.ndarray, skip: int = 8) -> tuple[int, int, int]:
    a, b = ref[skip:-skip], est[skip:-skip]
    se = int(np.sum(a != b))
    be = sum((GRAY[int(x)][0] != GRAY[int(y)][0]) + (GRAY[int(x)][1] != GRAY[int(y)][1]) for x, y in zip(a, b) if x != y)
    return se, int(be), len(a)


def need(curve: list[tuple[float, float]], target: float) -> float | None:
    """Es/N0 where the SER curve crosses target (log-linear interpolation)."""
    pts = sorted(curve)
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if y0 >= target > y1 and y1 > 0:
            t = (math.log10(target) - math.log10(y0)) / (math.log10(y1) - math.log10(y0))
            return round(x0 + t * (x1 - x0), 2)
        if y0 >= target and y1 == 0:
            return round(x1, 2)
    return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--symbols", type=int, default=20000)
    ap.add_argument("--block", type=int, default=2000, help="symbols per independent block (random phase per block)")
    ap.add_argument("--esn0", type=float, nargs="*", default=[4, 6, 8, 9, 10, 11, 12, 14, 16])
    ap.add_argument("--cfo-hz", type=float, default=25.0, help="residual frequency offset for the PSP detector")
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--out", default="sdr/results/demod_study")
    ap.add_argument("--coded-frames", type=int, default=150, help="frames per point for the coded study (0 = skip)")
    ap.add_argument("--coded-bits", type=int, default=200, help="information bits per coded frame")
    ap.add_argument("--coded-esn0", type=float, nargs="*", default=[4, 5, 6, 7, 8, 9, 10])
    a = ap.parse_args(argv)
    rng = np.random.default_rng(a.seed)
    tr = Trellis()
    res = {"label": "SYNTHETIC", "study": "uncoded symbol detection, ideal timing", "symbols_per_point": a.symbols,
           "block": a.block, "seed": a.seed, "psp_residual_cfo_hz": a.cfo_hz,
           "machine": f"{platform.machine()} {platform.python_version()}", "points": []}
    names = ("discriminator", "mlse_genie", "mlse_psp")
    curves: dict[str, list] = {n: [] for n in names}
    t0 = time.time()
    for es in a.esn0:
        tot = {n: [0, 0, 0] for n in names}
        for b in range(max(1, a.symbols // a.block)):
            sym = rng.choice(LEVELS, a.block)
            z, c0 = modulate(sym)
            r = awgn(z, es, rng)
            est = {"discriminator": det_discriminator(r, c0, a.block),
                   "mlse_genie": tr.run(r, c0, a.block, sym[:3])}
            ph0 = rng.uniform(0, 2 * np.pi)
            n = np.arange(len(r))
            rp = r * np.exp(1j * (ph0 + 2 * np.pi * a.cfo_hz * n / FS))
            est["mlse_psp"] = tr.run(rp, c0, a.block, sym[:3], psp=True)
            for k in names:
                e = errors(sym, est[k])
                for i in range(3):
                    tot[k][i] += e[i]
        row = {"esn0_db": es, "cnr_12k5_db": round(es - 10 * math.log10(12500 / 4800), 2)}
        for k in names:
            se, be, ns = tot[k]
            row[k] = {"ser": se / ns, "ber": be / (2 * ns), "symbols": ns}
            curves[k].append((es, se / ns))
        res["points"].append(row)
        print(json.dumps({"esn0": es, **{k: round(row[k]["ser"], 5) for k in names}}), flush=True)
    res["esn0_needed_db"] = {k: {str(t): need(curves[k], t) for t in (0.1, 0.05, 0.01)} for k in names}
    # PSP tolerance to an uncorrected residual frequency offset (the loop starts at 0 Hz)
    tol = []
    for es in (8.0, 10.0):
        for cfo in (0.0, 25.0, 50.0, 75.0, 100.0, 150.0):
            se = ns = 0
            for b in range(max(1, a.symbols // a.block // 2)):
                sym = rng.choice(LEVELS, a.block)
                z, c0 = modulate(sym)
                r = awgn(z, es, rng) * np.exp(1j * (rng.uniform(0, 2 * np.pi) + 2 * np.pi * cfo * np.arange(len(z)) / FS))
                e = errors(sym, tr.run(r, c0, a.block, sym[:3], psp=True))
                se, ns = se + e[0], ns + e[2]
            tol.append({"esn0_db": es, "residual_cfo_hz": cfo, "ser": se / ns})
            print(json.dumps(tol[-1]), flush=True)
    res["psp_residual_cfo_tolerance"] = tol
    if a.coded_frames > 0:
        res["coded"] = {"code": "rate 1/2 K=5 (G1 0b11001, G2 0b10111), no puncturing, terminated",
                        "info_bits": a.coded_bits, "decoder": "soft Viterbi (hard outputs fed as +-1)",
                        "points": coded_study(a.coded_esn0, a.coded_frames, a.coded_bits, rng, tr)}
    res["wall_s"] = round(time.time() - t0, 1)
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "demod_study.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res["esn0_needed_db"], indent=1))
    return 0


# ---- coded comparison (rate 1/2, K=5, M17's code without puncturing) --------------------------------------------
G1, G2 = 0b11001, 0b10111


def conv_encode(u: np.ndarray) -> np.ndarray:
    u = np.concatenate([u, np.zeros(4, np.int64)])
    s = np.concatenate([np.zeros(4, np.int64), u])
    out = np.empty(2 * len(u), np.int64)
    for k in range(len(u)):
        w = s[k:k + 5][::-1]
        out[2 * k] = int(np.sum(w * [(G1 >> i) & 1 for i in range(5)]) % 2)
        out[2 * k + 1] = int(np.sum(w * [(G2 >> i) & 1 for i in range(5)]) % 2)
    return out


def _conv_tables():
    nxt = np.zeros((16, 2), np.int64)
    outb = np.zeros((16, 2, 2), np.int64)
    for st in range(16):
        for b in range(2):
            reg = (b << 4) | st                       # bit 4 = newest, bits 3..0 = previous four (newest first)
            w = [(reg >> (4 - i)) & 1 for i in range(5)]   # w[0] newest .. w[4] oldest
            outb[st, b, 0] = sum(w[i] * ((G1 >> i) & 1) for i in range(5)) % 2
            outb[st, b, 1] = sum(w[i] * ((G2 >> i) & 1) for i in range(5)) % 2
            nxt[st, b] = reg >> 1
    return nxt, outb


NXT, OUTB = _conv_tables()


def viterbi_decode(llr: np.ndarray, nbits: int) -> np.ndarray:
    """Soft Viterbi: llr > 0 favours bit 0. Hard decisions are llr = +-1."""
    INF = 1e18
    m = np.full(16, -INF)
    m[0] = 0.0
    n = len(llr) // 2
    back = np.zeros((n, 16), np.int64)
    src_b = np.zeros((n, 16), np.int64)
    sgn = 1 - 2 * OUTB                              # bit 0 -> +1
    for k in range(n):
        bm = sgn[:, :, 0] * llr[2 * k] + sgn[:, :, 1] * llr[2 * k + 1]      # (16, 2)
        cand = m[:, None] + bm
        new = np.full(16, -INF)
        bp = np.zeros(16, np.int64)
        bb = np.zeros(16, np.int64)
        for st in range(16):
            for b in range(2):
                t = NXT[st, b]
                if cand[st, b] > new[t]:
                    new[t], bp[t], bb[t] = cand[st, b], st, b
        m = new
        back[k], src_b[k] = bp, bb
    s = 0                                            # flushed to the zero state
    u = np.zeros(n, np.int64)
    for k in range(n - 1, -1, -1):
        u[k] = src_b[k, s]
        s = back[k, s]
    return u[:nbits]


def bits_to_symbols(c: np.ndarray) -> np.ndarray:
    inv = {v: k for k, v in GRAY.items()}
    return np.array([inv[(int(c[2 * i]), int(c[2 * i + 1]))] for i in range(len(c) // 2)])


def disc_soft(r: np.ndarray, c0: int, nsym: int, chan_hz: float = 6000.0) -> np.ndarray:
    """The core's soft demapper (m17_rx.c): u in symbol units; soft MSB = clip(u, -1, 1), soft LSB =
    clip(2 - |u|, -1, 1) (positive favours bit 0). Bounded to one level around each threshold, so FM clicks cannot
    dominate the Viterbi metric."""
    lp = lowpass(chan_hz)
    x = np.convolve(r, lp, mode="same")
    d = np.concatenate([[0.0], np.angle(x[1:] * np.conj(x[:-1])) * FS / (2 * np.pi)])
    rx = TX_TAPS / TX_TAPS.sum()
    u = np.convolve(d, rx, mode="same")[c0 + np.arange(nsym) * SPS] / DEV
    llr = np.empty(2 * nsym)
    llr[0::2] = np.clip(u, -1.0, 1.0)
    llr[1::2] = np.clip(2.0 - np.abs(u), -1.0, 1.0)
    return llr


def coded_study(es_list, frames: int, info_bits: int, rng, tr: "Trellis") -> list[dict]:
    rows = []
    for es in es_list:
        tot = {"discriminator_soft": [0, 0], "mlse_genie_hard": [0, 0], "mlse_psp_hard": [0, 0],
               "discriminator_hard": [0, 0]}
        for f in range(frames):
            u = rng.integers(0, 2, info_bits)
            c = conv_encode(u)
            pre = np.array([3, -3, 3])                  # 3 known symbols (the sync word's role)
            sym = np.concatenate([pre, bits_to_symbols(c), pre])
            z, c0 = modulate(sym)
            r = awgn(z, es, rng)
            ns = len(sym)
            sl = slice(3, 3 + len(c) // 2)
            ll = disc_soft(r, c0, ns)[2 * 3: 2 * (3 + len(c) // 2)]
            dec = {"discriminator_soft": viterbi_decode(ll, info_bits),
                   "discriminator_hard": viterbi_decode(np.sign(ll) + (ll == 0), info_bits)}
            for name, s_est in (("mlse_genie_hard", tr.run(r, c0, ns, sym[:3])),
                                ("mlse_psp_hard", tr.run(r * np.exp(1j * rng.uniform(0, 2 * np.pi)), c0, ns,
                                                         sym[:3], psp=True))):
                hb = np.array([b for s_ in s_est[sl] for b in GRAY[int(s_)]])
                dec[name] = viterbi_decode(1.0 - 2.0 * hb, info_bits)
            for k, v in dec.items():
                e = int(np.sum(v != u))
                tot[k][0] += e
                tot[k][1] += int(e > 0)
        row = {"esn0_db": es, "cnr_12k5_db": round(es - 10 * math.log10(12500 / 4800), 2)}
        for k, (be, fe) in tot.items():
            row[k] = {"ber": be / (frames * info_bits), "fer": fe / frames, "frames": frames}
        rows.append(row)
        print(json.dumps({"esn0": es, **{k: row[k]["fer"] for k in tot}}), flush=True)
    return rows


if __name__ == "__main__":
    raise SystemExit(main())
