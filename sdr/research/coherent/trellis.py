# SPDX-License-Identifier: MIT
"""CPM trellis for M17 (h = 1/3, RRC frequency pulse truncated to ``L`` symbols), with

* ``viterbi``  : hard decisions; optional per-survivor phase/frequency tracking (PSP); optional M-algorithm pruning;
* ``bcjr``     : max-log BCJR soft output (two bits per symbol) with a fixed, externally supplied phase;
* a cost model (branch metrics and add-compare-select operations per symbol).

States: the last L-1 symbols x the accumulated phase of the symbols that are already complete (6 values, multiples of
pi/3). L = 4: 4^3 x 6 = 384 states (the model of the SYNTHETIC study in demod_study.py); L = 2: 24 states.
Interval k (samples c_k .. c_k + SPS) is explained by the symbols a_{k-L/2+1} .. a_{k+L/2}.
"""
from __future__ import annotations

import numpy as np

from . import frames as F

SPS, FS, DEV = F.SPS, F.FS, F.DEV
LEVELS = F.LEVELS
LEV_P = np.array([int(v) % 6 for v in LEVELS])           # phase increment of one symbol, in pi/3 units


class Trellis:
    def __init__(self, L: int = 4, alpha: float = 0.5, dev_scale: float = 1.0):
        assert L in (2, 4, 6)
        self.L, self.alpha, self.dev_scale = L, alpha, dev_scale
        g = F.rrc_taps(span=L, a=alpha)
        g = g * (SPS / g.sum())                        # area 1 symbol: the phase step is a*pi/3 (times dev_scale)
        q = np.concatenate([[0.0], np.cumsum(g)]) / FS
        half = (len(g) - 1) // 2
        idx = np.arange(SPS)
        offs = list(range(-L // 2 + 1, L // 2 + 1))
        nw = 4 ** L
        W = np.zeros((nw, SPS), np.complex128)
        for w in range(nw):
            digs = [(w >> (2 * (L - 1 - j))) & 3 for j in range(L)]        # oldest first
            ph = np.zeros(SPS)
            for off, d in zip(offs, digs):
                pos = np.clip(idx - off * SPS + half + 1, 0, len(q) - 1)
                ph += 2 * np.pi * DEV * dev_scale * LEVELS[d] * q[pos]
            W[w] = np.exp(1j * ph)
        self.W = W
        self.theta = np.exp(1j * np.pi / 3 * np.arange(6))
        self.nst = 4 ** (L - 1) * 6
        st = np.arange(self.nst)
        sdig, p = st // 6, st % 6
        self.newest = sdig % 4                                  # the symbol this state's last transition decided
        self.preds = np.zeros((self.nst, 4), np.int64)
        self.widx = np.zeros((self.nst, 4), np.int64)
        for b in range(4):
            pdig = b * 4 ** (L - 2) + sdig // 4
            pp = (p - LEV_P[b]) % 6
            self.preds[:, b] = pdig * 6 + pp
            self.widx[:, b] = b * 4 ** (L - 1) + sdig
        self.thp_conj = np.conj(self.theta[self.preds % 6])    # (nst, 4)

    # ---- helpers --------------------------------------------------------------------------------------------
    def costs(self, M: int | None = None) -> dict:
        """Per symbol: complex multiply-accumulates of the branch-metric stage, real adds of the ACS stage."""
        surv = self.nst if M is None else min(M, self.nst)
        # one complex correlation per distinct waveform, shared by states; only the 4 branches of each kept survivor
        # need one, so an M-algorithm decoder needs at most min(4^L, 4M) of them
        mac = min(4 ** self.L, 4 * surv) * SPS
        return {"states": self.nst, "survivors": surv, "waveforms": 4 ** self.L, "complex_mac_per_symbol": mac,
                "acs_per_symbol": surv * 4, "L": self.L}

    def start_state(self, known_syms, p0: int) -> int:
        """State holding the symbols ``known_syms`` (length L-1, oldest first) with accumulated phase index p0."""
        d = 0
        for v in known_syms:
            d = d * 4 + int(np.searchsorted(LEVELS, v))
        return d * 6 + (p0 % 6)

    def _segs(self, r: np.ndarray, c_first: int, nsteps: int) -> np.ndarray:
        idx = c_first + np.arange(nsteps)[:, None] * SPS + np.arange(SPS)[None, :]
        out = np.zeros((nsteps, SPS), np.complex128)
        ok = (idx >= 0) & (idx < len(r))
        out[ok] = r[idx[ok]]
        return out

    def correlations(self, r: np.ndarray, c_first: int, nsteps: int) -> np.ndarray:
        """(nsteps, 4^L): Re/Im parts of sum r * conj(W) for every interval and every waveform hypothesis."""
        return self._segs(r, c_first, nsteps) @ self.W.conj().T

    def branch_metrics(self, C: np.ndarray) -> np.ndarray:
        """(nsteps, nst, 4) real metrics Re{ conj(theta) * C[waveform] } for a fixed phase."""
        return (C[:, self.widx] * self.thp_conj[None]).real

    # ---- hard Viterbi ---------------------------------------------------------------------------------------
    def viterbi(self, r: np.ndarray, c_first: int, nsteps: int, start_state: int, *, psp: bool = False,
                mu: float = 0.15, nu: float = 0.006, phi0: float = 0.0, wf0: float = 0.0,
                M: int | None = None) -> tuple[np.ndarray, dict]:
        """Decide the symbol a_{k+L/2} for the intervals k = 0 .. nsteps-1 (the first interval starts at sample
        ``c_first``). Returns (decisions as symbol values, info). ``phi0``/``wf0``: initial survivor phase (rad) and
        frequency (rad per symbol) for PSP. ``M``: keep only the best M survivors after every step (M-algorithm)."""
        nst = self.nst
        INF = -1e30
        C = self.correlations(r, c_first, nsteps)
        metric = np.full(nst, INF)
        metric[start_state] = 0.0
        phi = np.full(nst, phi0)
        wf = np.full(nst, wf0)
        back = np.zeros((nsteps, nst), np.int8)
        ar = np.arange(nst)
        preds, widx, thp_conj = self.preds, self.widx, self.thp_conj
        slip = 0
        for t in range(nsteps):
            cand = C[t][widx] * thp_conj
            if psp:
                cand = cand * np.exp(-1j * phi[preds])
            tot = metric[preds] + cand.real
            j = np.argmax(tot, axis=1)
            metric = tot[ar, j]
            back[t] = j
            if psp:
                pj = preds[ar, j]
                e = np.angle(cand[ar, j])
                wf = wf[pj] + nu * e
                phi = phi[pj] + mu * e + wf
            metric = metric - metric.max()
            if M is not None and M < nst:
                thr = np.partition(metric, nst - M)[nst - M]
                metric = np.where(metric >= thr, metric, INF)
        s = int(np.argmax(metric))
        out = np.zeros(nsteps, np.int64)
        for t in range(nsteps - 1, -1, -1):
            out[t] = self.newest[s]
            s = int(preds[s, back[t, s]])
        return LEVELS[out], {"final_phi": float(phi[int(np.argmax(metric))]) if psp else 0.0}

    # ---- max-log BCJR ---------------------------------------------------------------------------------------
    def bcjr(self, r: np.ndarray, c_first: int, nsteps: int, start_state: int, scale: float) -> np.ndarray:
        """Max-log soft output with a fixed carrier phase. ``scale`` = 2 / noise variance per complex sample
        (metrics are Re{sum r conj(s)}, so log-likelihood = scale * metric). Returns LLR (nsteps, 2): column 0 is
        the MSB, column 1 the LSB of the Gray-mapped symbol a_{k+L/2}; positive favours bit 0."""
        nst = self.nst
        C = self.correlations(r, c_first, nsteps)
        bm = (self.branch_metrics(C) * scale).astype(np.float32)           # (nsteps, nst, 4)
        NEG = np.float32(-1e30)
        alpha = np.full((nsteps + 1, nst), NEG, np.float32)
        alpha[0, start_state] = 0.0
        ar = np.arange(nst)
        for t in range(nsteps):
            tot = alpha[t][self.preds] + bm[t]
            a = tot.max(axis=1)
            alpha[t + 1] = a - a.max()
        beta = np.zeros((nsteps + 1, nst), np.float32)
        # successors: for each state s' (as predecessor) the states reached; build by inverting preds
        succ_state = [[] for _ in range(nst)]
        for s_next in range(nst):
            for b in range(4):
                succ_state[int(self.preds[s_next, b])].append((s_next, b))
        S_next = np.array([[x[0] for x in succ_state[s]] for s in range(nst)])       # (nst, 4)
        S_b = np.array([[x[1] for x in succ_state[s]] for s in range(nst)])
        for t in range(nsteps - 1, -1, -1):
            tot = beta[t + 1][S_next] + bm[t][S_next, S_b]
            bb = tot.max(axis=1)
            beta[t] = bb - bb.max()
        llr = np.zeros((nsteps, 2), np.float32)
        newest = self.newest
        for t in range(nsteps):
            tot = alpha[t][self.preds] + bm[t] + beta[t + 1][:, None]
            best = tot.max(axis=1)                                                  # per next state
            m = np.full(4, NEG, np.float32)
            for d in range(4):
                m[d] = best[newest == d].max()
            # symbol index d: 0 -> -3, 1 -> -1, 2 -> +1, 3 -> +3 ; MSB 0 for {+3,+1}, LSB 0 for {+1,-1}
            llr[t, 0] = max(m[3], m[2]) - max(m[1], m[0])
            llr[t, 1] = max(m[2], m[1]) - max(m[3], m[0])
        return llr
