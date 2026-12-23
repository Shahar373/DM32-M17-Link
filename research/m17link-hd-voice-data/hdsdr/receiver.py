# SPDX-License-Identifier: MIT
"""IQ in chunks of any size -> events. 48 kHz inside, ten samples a symbol. Memory and delay are bounded: a frame is decided when it is complete.

Events: start {src, dst, late}, voice {frames: two 11-byte IMBE frames or None, corrected}, end {why, sent}, refused {why}. Voice comes only between a
start and an end, and a start only from a header or a late entry record that passed its CRC."""
from __future__ import annotations

import numpy as np
from scipy import signal

FS, SPS, FRAME = 48000, 10, 192
WORDS = {"header": 0x57DF, "voice": 0xF7F5, "end": 0x7D55}
OPEN, KEEP = 0.88, 0.60                          # normalised sync correlation: to begin, and where a call's next one is due
MAX_MISSED, MAX_UNNAMED, MAX_ERRS = 8, 25, 40


def _word(w):
    return np.array([[1, 3, -1, -3][(w >> (14 - 2 * i)) & 3] for i in range(8)], float)


PAT = {k: _word(w) for k, w in WORDS.items()}


def _whitening():
    r, out = 0x1FF, []
    for _ in range(368):
        out.append(r & 1)
        r = r >> 1 | ((r ^ r >> 4) & 1) << 8
    return np.array(out, np.uint8)


def crc16(bits):
    r = 0xFFFF
    for b in bits:
        r = (r << 1 & 0xFFFF) ^ (0x5935 if (r >> 15) ^ int(b) else 0)
    return r


K = np.arange(368)
PERM = (45 * K + 92 * K * K) % 368               # coded bit k goes out at PERM[k]
SCRAMBLE = 1.0 - 2.0 * _whitening()[PERM]
VOICE_BITS = [*range(79), 85, 86, *range(79, 85), 87]        # a codec frame's bits as the air frame takes them: 81 coded, 7 not

# The K = 7 code as butterflies over 64 states: state = the last six bits, the newest on top
_S = np.arange(64)
_REG = (np.arange(128))                          # bit 6 the new bit, 5..0 the state before
_PAR = np.array([[bin(r & g).count("1") & 1 for g in (0o171, 0o133)] for r in _REG])
_NEXT_FROM = np.array([[(s << 1 & 63), (s << 1 & 63) | 1] for s in _S])     # the two states before s
_IN = _S >> 5
_REGS = _IN[:, None] << 6 | _NEXT_FROM
_OUT = 1 - 2 * _PAR[_REGS]                       # (64, 2, 2) as +-1


def viterbi(llr, n):
    """llr: 2 n values, 0 where nothing was sent, positive for a 0 bit; ends in state 0."""
    m = np.full(64, -1e9)
    m[0] = 0
    back = np.empty((n, 64), np.uint8)
    for t in range(n):
        c = m[_NEXT_FROM] + _OUT[:, :, 0] * llr[2 * t] + _OUT[:, :, 1] * llr[2 * t + 1]
        back[t] = c[:, 1] > c[:, 0]
        m = np.where(back[t], c[:, 1], c[:, 0])
    s, out = 0, np.empty(n, np.uint8)
    for t in range(n - 1, -1, -1):
        out[t] = s >> 5
        s = _NEXT_FROM[s, back[t, s]]
    return out


def encode(bits):
    s, out = 0, []
    for b in bits:
        r = int(b) << 6 | s
        out += _PAR[r].tolist()
        s = r >> 1
    return np.array(out, np.uint8)


def _kept(coded, keep):
    i = np.arange(coded)
    return np.flatnonzero(i * keep // coded != (i + 1) * keep // coded)


KEEP_H, KEEP_V = _kept(492, 368), _kept(368, 354)


def _num(bits):
    return int("".join(map(str, bits)), 2)


class HdReceiver:
    def __init__(self, rate: float, offset_hz: float = 0.0):
        """rate: the IQ's, a multiple of 48 kHz (or any rate a small ratio turns into 48 kHz); offset_hz: the channel in the IQ."""
        self.rate, self.offset = float(rate), float(offset_hz)
        g = np.gcd(int(round(rate)), FS)
        self.up, self.down = FS // g, int(round(rate)) // g
        if self.up > 64 or rate < FS:
            raise ValueError(f"cannot turn {rate} samples/s into {FS}")
        self._ph = 0
        n = 24 * max(self.up, self.down) + 1
        self._h = signal.firwin(n, 8000, fs=FS * self.down if self.up == 1 else rate * self.up) * self.up if self.down * self.up > 1 else None
        self._chan = signal.firwin(161, 4400, fs=FS)
        t = np.arange(-8 * SPS, 8 * SPS + 1) / SPS
        a = 0.2
        with np.errstate(divide="ignore", invalid="ignore"):
            h = (np.sin(np.pi * t * (1 - a)) + 4 * a * t * np.cos(np.pi * t * (1 + a))) / (np.pi * t * (1 - (4 * a * t) ** 2))
        h[t == 0] = 1 - a + 4 * a / np.pi
        h[np.isclose(np.abs(t), 1 / (4 * a))] = a / 2 ** .5 * ((1 + 2 / np.pi) * np.sin(np.pi / 4 / a) + (1 - 2 / np.pi) * np.cos(np.pi / 4 / a))
        self._rrc = h / h.sum()
        self.reset()

    # --- samples ---
    def reset(self):
        """After a gap in the samples or a retune: nothing from before is continued."""
        out = self._end("reset") if getattr(self, "call", None) or getattr(self, "track", None) is not None else []
        self._tail = np.zeros(0, np.complex128)      # resampler input kept, and where its output grid stands
        self._skip = 0
        self._zc = np.zeros(self._chan.size - 1, complex)
        self._zr = np.zeros(self._rrc.size - 1)
        self._last = 0j
        self.y, self.y0 = np.zeros(0), 0             # matched filter output, absolute index of its first value
        self.at = 0                                  # next index the search looks at
        self.track = None                            # index of the next frame's first symbol
        self.call, self.missed, self.unnamed, self.rec, self.hdr, self.lev = None, 0, 0, {}, None, None
        return [e for e in out if e["event"] == "end" and e.get("was")]

    def _resample(self, z):
        if self._h is None:
            return z
        # polyphase by hand: output k is at input k * down / up; keep the filter's length of input between calls
        x = np.concatenate([self._tail, z])
        need = self._h.size // self.up + 2
        first, last = self._skip, (x.size - need) * self.up
        if last <= first:
            self._tail = x
            return np.zeros(0, complex)
        k = np.arange(first, last, self.down)
        base, phase = k // self.up, k % self.up
        m = np.arange(need)
        i = m[None] * self.up + (self.up - 1 - phase)[:, None]
        w = np.where(i < self._h.size, self._h[np.minimum(i, self._h.size - 1)], 0)
        y = np.zeros(k.size, complex)
        for j in range(need):                        # x index base + need - 1 - j is the newest first
            y += w[:, j] * x[base + need - 1 - j]
        nxt = k[-1] + self.down
        drop = min(nxt // self.up, x.size)
        self._tail, self._skip = x[drop:], nxt - drop * self.up
        return y

    def feed(self, z):
        z = np.asarray(z, np.complex128)
        if self.offset:
            n = np.arange(self._ph, self._ph + z.size)
            z = z * np.exp(-2j * np.pi * ((self.offset / self.rate * n) % 1.0))
            self._ph = (self._ph + z.size) % int(round(self.rate))
        z = self._resample(z)
        if z.size:
            z, self._zc = signal.lfilter(self._chan, 1, z, zi=self._zc)
            d = np.angle(z * np.conj(np.concatenate([[self._last], z[:-1]]))) * FS / (2 * np.pi)
            self._last = z[-1]
            y, self._zr = signal.lfilter(self._rrc, 1, d, zi=self._zr)
            self.y = np.concatenate([self.y, y])
        return self._work()

    # --- frames ---
    def _corr(self, a, b):
        """Best word at each start index in [a, b): (rho, name)."""
        i = np.arange(a, b)[:, None] - self.y0 + SPS * np.arange(8)[None]
        v = self.y[i]
        v = v - v.mean(1, keepdims=True)
        e = np.sqrt((v * v).sum(1)) + 1e-9
        r = np.stack([v @ (p - p.mean()) / np.sqrt(((p - p.mean()) ** 2).sum()) for p in PAT.values()]) / e
        k = r.argmax(0)
        return r[k, np.arange(b - a)], k

    def _work(self):
        ev, names = [], list(PAT)
        end = lambda: self.y0 + self.y.size  # noqa: E731
        while True:
            if self.track is None:
                stop = end() - SPS * 8 - 6
                if stop - self.at < 8:
                    break
                rho, k = self._corr(self.at, stop)
                hit = np.flatnonzero(rho > OPEN)
                if not hit.size:
                    self.at = stop - 6
                    break
                j = hit[0]
                w = rho[j:j + 6]                       # the peak is within half a symbol of the first crossing
                if j + 6 > rho.size:
                    self.at += max(j - 1, 0)
                    break
                j += int(w.argmax())
                self.track, name, seen = self.at + j, names[k[j]], True
            else:
                if end() < self.track + 3 + SPS * 8:
                    break
                lo = max(self.track - 2, self.y0)
                rho, k = self._corr(lo, self.track + 3)
                j = int(rho.argmax())
                seen = rho[j] > KEEP
                name = names[k[j]] if seen else "voice"
                if seen:
                    self.track = lo + j
            need = SPS * (16 if name == "end" else FRAME)
            if end() < self.track + need:
                if self.call is None and not self.rec and self.lev is None and seen:
                    self.at, self.track = self.track, None    # not begun: look again when it is all here
                break
            busy = self.call is not None
            got = self._frame(name, seen, ev)
            if got:
                self.track += SPS * FRAME
            else:
                self.at, self.track = self.track + (SPS * 8 if busy else SPS // 2), None    # a chance match: from just behind it
                self.lev, self.rec, self.unnamed = None, {}, 0
        keep = (self.track if self.track is not None else self.at) - 8
        if keep > self.y0:
            self.y, self.y0 = self.y[keep - self.y0:], keep
        return [{k: v for k, v in e.items() if k != "was"} for e in ev]

    def _symbols(self, n):
        return self.y[self.track - self.y0 + SPS * np.arange(n)]

    def _llr(self, name, seen):
        s = self._symbols(FRAME)
        if seen:
            p = PAT[name]
            g, o = np.linalg.lstsq(np.stack([p, np.ones(8)], 1), s[:8], rcond=None)[0]
            if not 400 < g < 1400:                 # 800 Hz a level is nominal
                return None
            self.lev = (g, o) if self.lev is None else (.75 * self.lev[0] + .25 * g, .75 * self.lev[1] + .25 * o)
        if self.lev is None:
            return None
        g, o = self.lev
        for _ in range(2):
            q = np.clip(np.round(((s - o) / g + 3) / 2), 0, 3) * 2 - 3
            g, o = np.linalg.lstsq(np.stack([q, np.ones(FRAME)], 1), s, rcond=None)[0]
        if not 400 < g < 1400:
            g, o = self.lev
        x = (s[8:] - o) / g
        a = np.abs(x)
        L = np.empty(368)
        L[0::2], L[1::2] = np.sign(x) * np.where(a > 2, 2 * a - 2, a), 2 - a
        # dibit's first bit: the sign; second: outer. Positive says 0
        return L[PERM] * SCRAMBLE

    def _header(self, L):
        full = np.zeros(492)
        full[KEEP_H] = L
        b = viterbi(full, 246)[:240]
        return b if crc16(b) == 0 else None

    def _frame(self, name, seen, ev):
        """One unit at self.track. False: not ours, or the call is over; search on."""
        if name == "end":
            s = self._symbols(16)[8:]
            s = s - (self.lev[1] if self.lev else 0)
            if (np.sign(s) != np.sign(PAT["end"])).sum() > 1:
                if self.call is None:
                    return False
                name, seen = "voice", False
                if self.y0 + self.y.size < self.track + SPS * FRAME:
                    self.missed += 1
                    ev.append({"event": "voice", "frames": None, "corrected": None})
                    return True
            else:
                ev += self._end("end words")
                return False
        first = self.lev is None
        L = self._llr(name, seen)
        if L is None:
            return self._miss(ev) if self.call is not None else False
        if name == "header":
            b = self._header(L)
            if b is None and self.hdr is not None and abs(self.track - self.hdr[0] - SPS * FRAME) < 6:
                b = self._header(L + self.hdr[1])
            self.hdr = None if b is not None else (self.track, L)
            if b is None:
                if self.call is not None:
                    return self._miss(ev)
                return False                    # search on: the second copy, 40 ms behind, is added to this one
            ver, kind, codec = _num(b[96:100]), _num(b[100:104]), _num(b[104:108])
            if (ver, kind, codec) != (1, 0, 1):
                ev += self._end("identity")
                ev.append({"event": "refused", "why": f"version {ver}, kind {kind}, codec {codec}"})
                return False
            self._name(b[:48], b[48:96], False, ev)
            self.missed = 0
            return True
        full = np.zeros(368)
        full[KEEP_V] = L[:354]
        b = viterbi(full, 184)
        errs = int(((L[:354] < 0) != encode(b)[KEEP_V]).sum())
        pos, val = _num(b[:4]), b[4:16]
        if errs > MAX_ERRS or 10 <= pos < 15:
            return self._miss(ev) if not first or self.call else False
        self.missed = 0
        if pos < 10:
            self.rec[pos] = val
            if len(self.rec) == 10:
                r = np.concatenate([self.rec[i] for i in range(10)])
                self.rec = {}
                if crc16(r) == 0:
                    if (_num(r[96:100]), _num(r[100:104])) != (1, 1):
                        ev += self._end("identity")
                        ev.append({"event": "refused", "why": f"version {_num(r[96:100])}, codec {_num(r[100:104])}"})
                        return False
                    self._name(r[:48], r[48:96], True, ev)
        if self.call is None:
            self.unnamed += 1
            return pos != 15 and self.unnamed <= MAX_UNNAMED
        fr = []
        for i in (0, 1):
            f = np.empty(88, np.uint8)
            f[VOICE_BITS] = np.concatenate([b[16 + 81 * i:97 + 81 * i], L[354 + 7 * i:361 + 7 * i] < 0])
            fr.append(np.packbits(f).tobytes())
        ev.append({"event": "voice", "frames": fr, "corrected": errs})
        if pos == 15:
            ev += self._end("last frame", sent=_num(val))
            return False
        return True

    def _miss(self, ev):
        self.missed += 1
        if self.missed > MAX_MISSED or (self.call is None and self.missed > 2):
            ev += self._end("lost")
            return False
        if self.call is not None:
            ev.append({"event": "voice", "frames": None, "corrected": None})
        return True

    def _name(self, dst, src, late, ev):
        who = (_num(dst), _num(src))
        if self.call == who:
            return
        ev += self._end("identity")
        self.call, self.unnamed = who, 0
        ev.append({"event": "start", "dst": who[0], "src": who[1], "late": late})

    def _end(self, why, **kw):
        was, self.call = self.call, None
        self.missed = self.unnamed = 0
        return [{"event": "end", "why": why, "was": True, **kw}] if was else []

    def close(self):
        """No more samples."""
        return [{k: v for k, v in e.items() if k != "was"} for e in self._end("lost")]
