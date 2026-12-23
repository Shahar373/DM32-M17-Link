# SPDX-License-Identifier: MIT
"""Receiver for the HD frames from IQ (offline): discriminator, matched filter, sync search, per-frame level and timing, decode.

It never needs side information: carrier offset, level and timing come from the sync words. Voice is released only after the header or a
complete late-entry record passed its CRC, so an unknown signal never makes sound."""
from __future__ import annotations

import numpy as np
from scipy import signal

from . import hdproto as H
from .voiceframe import SCHEMES
from .wave import _chan, _tap_fir, disc, llr, pulse

FRAME = 192
OPEN_RHO, KEEP_RHO, MAX_MISSED = 0.86, 0.6, 8


class Receiver:
    def __init__(self, fs=48000, rx="sdr"):
        assert fs % 4800 == 0
        self.fs, self.os, self.rx = fs, fs // 4800, rx

    def soft(self, z):
        if self.rx == "sdr":
            d = disc(_chan(z, self.fs, 4500), self.fs)
            h = pulse("rrc", .35, self.os)
        else:
            d = signal.fftconvolve(disc(_chan(z, self.fs, 5000), self.fs), _tap_fir(self.fs), "same")
            n = int(d.size / self.fs * 8000)
            d = signal.resample_poly(np.interp(np.arange(n) / 8000 * self.fs, np.arange(d.size), d), self.fs // 8000, 1)
            h = pulse("rrc", .2, self.os)
        return signal.fftconvolve(d, h / h.sum(), "same") / 800.0

    def rho(self, y, name):
        """Normalised correlation of eight symbols with a sync word; the mean is not removed from the word, so an offset costs correlation."""
        s = H.sync_symbols(name)
        s0 = s - s.mean()
        x = np.lib.stride_tricks.sliding_window_view(y, 7 * self.os + 1)[:, ::self.os]
        c = x @ s0
        v = np.sqrt(np.maximum(((x - x.mean(1, keepdims=True)) ** 2).sum(1), 1e-9))
        lvl = c / (s0 @ s0)
        r = c / (v * np.sqrt(s0 @ s0))
        r[(lvl < .4) | (lvl > 2.5)] = 0          # the deviation must be near the known one: noise after a discriminator is much larger
        return r

    def decode(self, z):
        """-> list of events, in time order (t = seconds of the frame's start)."""
        y = self.soft(np.asarray(z, np.complex64))
        r = {k: self.rho(y, k) for k in H.SYNC}
        n = y.size - (FRAME - 1) * self.os - 1
        cand = [(i, k) for k in ("header", "voice", "data") for i in np.flatnonzero(r[k][:n] > OPEN_RHO)
                if r[k][i] >= r[k][max(0, i - self.os):i + self.os + 1].max()]
        cand.sort()
        ev, pos = [], -1
        for i, k in cand:
            if i < pos:
                continue
            e, end = self._burst(y, r, i, k, n)
            if e:
                ev += e
                pos = end
        return ev

    def _frame(self, y, i, name, prev):
        """Level and offset by least squares on the sync, smoothed over frames -> (LLRs, (gain, offset), rms misfit)."""
        x, s = y[i:i + FRAME * self.os:self.os][:FRAME], H.sync_symbols(name)
        g, o = np.linalg.lstsq(np.stack([s, np.ones(8)], 1), x[:8], rcond=None)[0]
        if prev:
            g, o = .75 * prev[0] + .25 * g, .75 * prev[1] + .25 * o
        # refine on the whole frame: decisions on the outer and inner levels, once
        q = (x - o) / g
        d = np.clip(2 * np.round((q + 1) / 2) - 1, -3, 3)
        g, o = np.linalg.lstsq(np.stack([d, np.ones(FRAME)], 1), x, rcond=None)[0]
        return llr((x[8:] - o) / g, 4), (g, o)

    def _burst(self, y, r, i, kind, n):
        T, os, t0, lv = FRAME * self.os, self.os, i, None
        ev, st = [], {"hdr": None, "rec": {}, "id": None, "voice": 0, "hl": None}
        missed, frame_no, k = 0, 0, kind
        confirmed = False
        while i < n:
            L, lv2 = self._frame(y, i, k, lv)
            t = i / self.fs
            if k == "header":
                h = H.Header.parse(H.decode(L if st["hl"] is None else L + st["hl"], 240)) or H.Header.parse(H.decode(L, 240))
                again = r["header"][max(0, i + T - 2):i + T + 3]
                if h is None:
                    if st["hl"] is None and again.size and again.max() > KEEP_RHO:
                        st["hl"], i = L, i + T  # the second copy follows: add the soft values
                        continue
                    if not confirmed:
                        return [], i            # a chance match
                else:
                    if st["hl"] is None and again.size and again.max() > KEEP_RHO:
                        i += T                  # skip the second copy
                    confirmed, lv = True, lv2
                    st["hdr"] = h
                    ok = h.version == H.VERSION
                    ev.append({"t": t, "event": "header" if ok else "unsupported_version", "header": h})
                    if not ok:
                        return ev, i + T
                    if h.kind == H.KIND_VOICE:
                        if h.codec not in H.CODEC:
                            ev.append({"t": t, "event": "unsupported_codec", "codec": h.codec})
                            return ev, i + T
                        st["id"] = {"dst": h.dst, "src": h.src, "codec": h.codec}
                    if h.kind in (H.KIND_ACK, H.KIND_CONTROL):
                        return ev, i + T
            elif k == "voice":
                lv = lv2
                last = self._voice(L, t, st, ev, frame_no)
                confirmed |= st["id"] is not None
                if last:
                    return ev, i + T
                if not confirmed and frame_no > 25:
                    return [], t0               # a second of frames and no identity: not a call
            elif k == "data":
                h = st["hdr"]
                if h is None or h.kind != H.KIND_DATA or h.codec not in H.MCS:
                    return ev, i                # data without its header: nothing can be checked
                lv = lv2
                d = H.parse_data(L, h.codec, h.session)
                ev.append({"t": t, "event": "data", "block": d[0], "index": d[1], "payload": d[2]} if d else {"t": t, "event": "data_bad"})
            # the next frame, or the end of the transmission
            j = i + T
            frame_no += 1
            if j >= n + os:
                break
            w = lambda name: r[name][max(0, j - 2):j + 3]  # noqa: E731
            expect = {"header": {0: "voice", 1: "data"}.get(st["hdr"].kind if st["hdr"] else 0, "voice"), "voice": "voice", "data": "data"}[k]
            best = max(("voice", "data", "eot", "header"), key=lambda a: w(a).max())
            if best == "eot" and w("eot").max() > .8 and r["eot"][min(j + 8 * os, r["eot"].size - 1)] > .6:
                ev.append({"t": j / self.fs, "event": "eot"})
                return (ev if confirmed else []), j
            if w(expect).max() > KEEP_RHO:
                missed = 0
                i = j + int(np.argmax(w(expect))) - 2 if w(expect).max() > .8 else j
            else:
                missed += 1
                i = j
                if missed > MAX_MISSED or not confirmed:
                    ev.append({"t": j / self.fs, "event": "lost"})
                    return (ev if confirmed else []), j
            k = expect
        if confirmed:
            ev.append({"t": i / self.fs, "event": "truncated"})
        return (ev if confirmed else []), i

    def _voice(self, L, t, st, ev, n):
        """True after the last frame."""
        codec = st["id"]["codec"] if st["id"] else 1
        v, sig, errs = SCHEMES[H.CODEC[codec]].decode(L)
        pos, val = H.bint(sig[0, :4]), sig[0, 4:]
        good = errs[0] <= 40                         # of 354 channel bits: above this the path is a guess (measured in bench/voice_limits)
        if pos == H.POS_LAST and good:
            ev.append({"t": t, "event": "voice", "bits": v[0], "errs": int(errs[0]), "good": True} if st["id"] else {"t": t, "event": "muted"})
            ev.append({"t": t, "event": "last", "count": H.bint(val)})
            return True
        if pos < H.RECORD_FRAMES and good:
            if not st["rec"]:
                st["n0"] = n
            st["rec"][pos] = val
            if len(st["rec"]) == H.RECORD_FRAMES:
                p = H.parse_record(np.concatenate([st["rec"][i] for i in range(H.RECORD_FRAMES)]))
                if p is None or p["version"] != H.VERSION or p["codec"] not in H.CODEC:
                    st["rec"] = {}
                else:
                    new = {a: p[a] for a in ("dst", "src", "codec")}
                    if st["id"] is None:
                        ev.append({"t": t, "event": "late_entry", "id": new, "frames": n + 1})
                        st["id"] = new
                    elif new != st["id"]:            # another station's call continued in the same slot grid: stop, do not mix identities
                        ev.append({"t": t, "event": "identity_changed", "id": new})
                        st["id"] = new
                    st["rec"] = {}
        if st["id"]:
            ev.append({"t": t, "event": "voice", "bits": v[0], "errs": int(errs[0]), "good": bool(good)})
        else:
            ev.append({"t": t, "event": "muted"})
        return False
