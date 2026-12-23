# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""HD LIVE voice and HD DATA from IQ in chunks of any size: EXPERIMENTAL, RECEIVE ONLY, not M17. Research use only.

Written from the protocol documents (research/m17link-hd-voice-data/HD_LIVE_PROTOCOL.md, docs/hd-data/PROTOCOL.md). It shares no code with the
prototype's transmitter, with the firmware's C port or with hddata/m17link_hd/wire.py, so that agreement between them says something. numpy only.

48 kHz inside, ten samples a symbol. Memory and delay are bounded: a frame is decided when it is complete, a burst has at most 88 frames.

Events
  start    {src, dst, late}                       a voice call; only from a header or a late entry record that passed its CRC
  voice    {frames: two 11-byte IMBE frames or None, corrected}      only between a start and an end
  end      {why, sent}
  refused  {why}                                  a valid header this receiver does not follow
and with data=True (t: seconds of samples since the receiver began):
  data     {src, dst, session, mcs, block, block_frames, size, crc, sent, frames: {index: payload}, t}      one burst, when it is over
  answer   {src, dst, session, mcs, block, flags, got | crc | memory_s | reason, t}
  control  {src, dst, session, op, block, crc, t}"""
from __future__ import annotations

import numpy as np

FS, SPS, FRAME = 48000, 10, 192
WORDS = {"header": 0x57DF, "voice": 0xF7F5, "end": 0x7D55}
DATA_WORD = 0xDFF7
OPEN, KEEP = 0.88, 0.60                          # normalised sync correlation: to begin, and where a call's next one is due
MAX_MISSED, MAX_UNNAMED, MAX_ERRS = 8, 25, 40
PAYLOAD = {1: 18, 2: 26, 3: 34}                  # bytes in a data frame, by rate
WINDOW, MAX_BLOCKS = 88, 256
COMPLETE, NOT_SEEN, REFUSED = 1, 2, 4            # flags of an answer


def _word(w):
    return np.array([[1, 3, -1, -3][(w >> (14 - 2 * i)) & 3] for i in range(8)], float)


PAT = {k: _word(w) for k, w in {**WORDS, "data": DATA_WORD}.items()}
_UNIT = {k: (p - p.mean()) / np.sqrt(((p - p.mean()) ** 2).sum()) for k, p in PAT.items()}
CALL, BURST = ("header", "voice", "end"), ("header", "data", "end")       # what can follow; the search uses CALL: data says nothing before its header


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
_OUT = (1 - 2 * _PAR[_REGS]).astype(float)       # (64, 2, 2) as +-1


def viterbi(llr, n):
    """llr: 2 n values, 0 where nothing was sent, positive for a 0 bit; ends in state 0."""
    m = np.full(64, -1e9)
    m[0] = 0
    back = np.empty((n, 64), bool)
    branch = np.tensordot(np.reshape(llr, (n, 2)), _OUT, (1, 2))
    for t in range(n):
        c = m[_NEXT_FROM] + branch[t]
        back[t] = c[:, 1] > c[:, 0]
        m = c.max(1)
    s, out = 0, np.empty(n, np.uint8)
    for t in range(n - 1, -1, -1):
        out[t] = s >> 5
        s = _NEXT_FROM[s, int(back[t, s])]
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
DATA_INFO = {r: 32 + 8 * k + (2 if r == 1 else 0) for r, k in PAYLOAD.items()}     # block, index, payload, CRC; rate 1 has two spare bits
KEEP_D = {r: _kept(2 * (n + 6), 368) for r, n in DATA_INFO.items()}


def _num(bits):
    return int("".join(map(str, bits)), 2)


def frame_count(size, rate):
    return -(-size // PAYLOAD[rate])


def _lowpass(n, cut, fs):
    t = np.arange(n) - (n - 1) / 2
    h = np.sinc(2 * cut / fs * t) * np.hamming(n)
    return h / h.sum()


class _Fir:
    """A real filter over a stream; the end of one chunk is the start of the next."""

    def __init__(self, h, dtype=float):
        self.h, self.tail = h, np.zeros(h.size - 1, dtype)

    def __call__(self, x):
        x = np.concatenate([self.tail, x])
        self.tail = x[x.size - self.h.size + 1:]
        return np.convolve(x, self.h, "valid")


class HdReceiver:
    def __init__(self, rate: float, offset_hz: float = 0.0, *, data: bool = False, invert: bool = False):
        """rate: the IQ's, a multiple of 48 kHz (or any rate a small ratio turns into 48 kHz); offset_hz: the channel in the IQ; data: also HD DATA."""
        self.rate, self.offset, self.data, self.sign = float(rate), float(offset_hz), data, -1.0 if invert else 1.0
        g = np.gcd(int(round(rate)), FS)
        self.up, self.down = FS // g, int(round(rate)) // g
        if self.up > 128 or rate < FS:
            raise ValueError(f"cannot turn {rate} samples/s into {FS}")
        self._ph = 0.0                               # the mixer's phase in turns
        self._poly = None
        if self.up * self.down > 1:
            n = 24 * max(self.up, self.down) + 1
            h = _lowpass(n, 8000, FS * self.down) * self.up      # FS * down = rate * up
            h = np.concatenate([h, np.zeros(-n % self.up)]).reshape(-1, self.up)
            self._poly = np.ascontiguousarray(h[::-1].T)         # [phase][oldest input first]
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
        """After a gap in the samples or a retune: nothing from before is continued. A data burst keeps the frames it has: each passed its CRC."""
        out = (self._end("reset") + self._over()) if hasattr(self, "y") else []
        if self._poly is not None:
            self._tail, self._skip = np.zeros(self._poly.shape[1] - 1, complex), 0       # and where the output grid stands
        self._chan, self._match = _Fir(_lowpass(161, 4400, FS), complex), _Fir(self._rrc)
        self._last = 0j
        self.y0 = self.y0 + self.y.size if hasattr(self, "y") else 0       # absolute index of y's first value: runs on, it is also the clock
        self.y = np.zeros(0)                         # matched filter output
        self.at = self.y0                            # next index the search looks at
        self.track = None                            # index of the next frame's first symbol
        self.call, self.missed, self.unnamed, self.rec, self.lev = None, 0, 0, {}, None
        self.burst, self.told = None, None
        return self._clean(out)

    def _resample(self, z):
        if self._poly is None:
            return z
        x, need = np.concatenate([self._tail, z]), self._poly.shape[1]
        k = np.arange(self._skip, z.size * self.up, self.down)
        self._skip = (k[-1] + self.down if k.size else self._skip) - z.size * self.up
        self._tail = x[x.size - need + 1:]
        if not k.size:
            return np.zeros(0, complex)
        view, y = np.lib.stride_tricks.sliding_window_view(x, need), np.empty(k.size, complex)
        for i in range(0, k.size, 256):
            j = k[i:i + 256]
            y[i:i + 256] = (view[j // self.up] * self._poly[j % self.up]).sum(1)
        return y

    def feed(self, z):
        z = np.asarray(z, np.complex128)
        if not np.isfinite(z.sum()):                 # a damaged float recording
            z = np.nan_to_num(z, nan=0.0, posinf=0.0, neginf=0.0)
        if self.offset:
            step = self.offset / self.rate
            z = z * np.exp(-2j * np.pi * ((self._ph + step * np.arange(z.size)) % 1.0))
            self._ph = (self._ph + step * z.size) % 1.0
        z = self._resample(z)
        if z.size:
            z = self._chan(z)
            d = np.angle(z * np.conj(np.concatenate([[self._last], z[:-1]]))) * FS / (2 * np.pi) * self.sign
            self._last = z[-1]
            self.y = np.concatenate([self.y, self._match(d)])
        return self._work()

    # --- frames ---
    def _corr(self, a, b, names):
        """Best word at each start index in [a, b): (rho, index in names)."""
        v = [self.y[a - self.y0 + SPS * i:b - self.y0 + SPS * i] for i in range(8)]
        mean = sum(v) / 8
        e = np.sqrt(sum((x - mean) ** 2 for x in v)) + 1e-9
        r = np.stack([sum(x * u for x, u in zip(v, _UNIT[n])) for n in names]) / e      # the units have no mean
        k = r.argmax(0)
        return r[k, np.arange(b - a)], k

    def _work(self):
        ev = []
        end = lambda: self.y0 + self.y.size  # noqa: E731
        while True:
            names = CALL if self.burst is None else BURST
            if self.track is None:
                last = end() - SPS * 8 - 6
                stop = min(last, self.at + 4800)       # in steps: a hit starts the search again behind it
                if stop - self.at < 8:
                    break
                rho, k = self._corr(self.at, stop, names)
                hit = np.flatnonzero(rho > OPEN)
                if not hit.size:
                    self.at = stop - 6
                    if stop < last:
                        continue
                    break
                j = hit[0]
                w = rho[j:j + 6]                       # the peak is within half a symbol of the first crossing
                if j + 6 > rho.size:
                    self.at += max(j - 1, 0)
                    if stop < last:
                        continue
                    break
                j += int(w.argmax())
                self.track, name, seen = self.at + j, names[k[j]], True
            else:
                if end() < self.track + 3 + SPS * 8:
                    break
                lo = max(self.track - 2, self.y0)
                rho, k = self._corr(lo, self.track + 3, names)
                j = int(rho.argmax())
                seen = rho[j] > KEEP
                name = names[k[j]] if seen else names[1]
                if seen:
                    self.track = lo + j
            if name == "end" and (self.call or self.burst) and end() >= self.track + SPS * 16 and not self._ends():
                name, seen = names[1], False           # one word that only looks like it: a frame as any other
            need = SPS * (16 if name == "end" else FRAME)
            if name == "header" and self.call is None and self.burst is None:
                need = 2 * need + 3                    # both copies
            if end() < self.track + need:
                if self.call is None and self.burst is None and not self.rec and self.lev is None and seen:
                    self.at, self.track = self.track, None    # not begun: look again when it is all here
                break
            busy = self.call is not None or self.burst is not None
            got = self._frame(name, seen, ev)
            if got:
                self.track += SPS * FRAME
            else:
                self.at, self.track = self.track + (SPS * 8 if busy else SPS // 2), None    # a chance match: from just behind it
                self.lev, self.rec, self.unnamed = None, {}, 0
        keep = (self.track if self.track is not None else self.at) - 8 - (SPS * FRAME if self.call is None and self.burst is None else 0)
        if keep > self.y0:
            self.y, self.y0 = self.y[keep - self.y0:], keep
        return self._clean(ev)

    @staticmethod
    def _clean(ev):
        return [{k: v for k, v in e.items() if k != "was"} for e in ev]

    def _symbols(self, n):
        return self.y[self.track - self.y0 + SPS * np.arange(n)]

    def _ends(self):
        """The end word is sent several times: the one behind it must be there too."""
        s = self._symbols(16)[8:]
        return (np.sign(s - (self.lev[1] if self.lev else 0)) != np.sign(PAT["end"])).sum() <= 1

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
                break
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

    def _either(self, L):
        """A header from this copy, or together with the one 40 ms behind or before it: one of the two sync words has to be clear, not both."""
        b, here = self._header(L), (self.track, self.lev)
        for step in (SPS * FRAME, -SPS * FRAME):
            at = here[0] + step
            if b is None and at - 2 >= self.y0 and at + 3 + SPS * FRAME <= self.y0 + self.y.size:
                rho, _ = self._corr(at - 2, at + 3, ("header",))
                self.track, self.lev = at - 2 + int(rho.argmax()), None
                other = self._llr("header", True) if rho.max() > KEEP else None
                b = None if other is None else self._header(L + other)
        self.track, self.lev = here
        return b

    def _frame(self, name, seen, ev):
        """One unit at self.track. False: not ours, or the call is over; search on."""
        if name == "end":
            if not self._ends():
                return False
            ev += self._end("end words") + self._over()
            return False
        if self.burst is not None:
            return self._data(name, seen, ev)
        first = self.lev is None
        L = self._llr(name, seen)
        if L is None:
            return self._miss(ev) if self.call is not None else False
        if name == "header":
            b = self._either(L)
            if b is None:
                if self.call is not None:
                    return self._miss(ev)
                return False
            return self._begin(b, ev)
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

    def _begin(self, b, ev):
        """A header that passed its CRC."""
        ver, kind, codec = _num(b[96:100]), _num(b[100:104]), _num(b[104:108])
        if (ver, kind, codec) == (1, 0, 1):
            ev += self._over()
            self._name(b[:48], b[48:96], False, ev)
            self.missed = 0
            return True
        ev += self._end("identity") + self._over()
        why = self._open(np.packbits(b[:224]).tobytes(), ev) if self.data and ver == 1 and 1 <= kind <= 3 else f"version {ver}, kind {kind}, codec {codec}"
        if why:
            if self.told is None or self.told[1] != b.tobytes() or self.track - self.told[0] > SPS * FRAME + 6:     # not for the second copy
                ev.append({"event": "refused", "why": why})
            self.told = (self.track, b.tobytes())
        return not why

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

    # --- HD DATA ---
    def _open(self, h, ev):
        """28 checked header bytes -> self.burst. Returns why not, if not: nothing is kept for a header that contradicts itself."""
        kind, op, flags, m = h[12] & 15, h[13] >> 4, h[13] & 15, h[16:28]
        e = {"event": ("data", "answer", "control")[kind - 1], "src": int.from_bytes(h[6:12], "big"), "dst": int.from_bytes(h[:6], "big"),
             "session": int.from_bytes(h[14:16], "big"), "t": round(self.track / FS, 3)}
        if not e["src"] or not e["dst"]:
            return "an address of zero"
        left = 0
        if kind == 1:
            e.update(mcs=op, block=m[0], block_frames=m[1], size=int.from_bytes(m[2:6], "big"), crc=int.from_bytes(m[6:10], "big"), sent=m[10], frames={})
            if op not in PAYLOAD:
                return f"data rate {op}"
            total = frame_count(e["size"], op)
            if not 0 < total <= WINDOW * MAX_BLOCKS or m[0] * WINDOW >= total or m[1] != min(WINDOW, total - m[0] * WINDOW) or m[10] > m[1]:
                return "a data header that contradicts itself"
            left = m[10]
        elif kind == 2:
            e.update(mcs=op, block=m[0], flags=flags)
            if flags == 0:
                e["got"] = [i for i in range(WINDOW) if m[1 + i // 8] >> (7 - i % 8) & 1]
            elif flags in (COMPLETE, NOT_SEEN):
                e["crc" if flags == COMPLETE else "memory_s"] = int.from_bytes(m[1:5], "big")
            elif flags == REFUSED:
                e["reason"] = m[1]
            else:
                return f"answer flags {flags}"
        else:
            e.update(op=op, block=m[0], crc=int.from_bytes(m[8:12], "big"))
        self.burst = {"event": e, "header": h, "slot": 0, "left": left + 1}      # and the header's second copy
        return None

    def _data(self, name, seen, ev):
        """One 40 ms slot of a burst whose header is known. The clock runs on through a fade, so a missing sync costs nothing but its frame."""
        u = self.burst
        u["slot"] += 1
        L = self._llr(name, seen)
        if name == "header" and L is not None:
            b = self._header(L)
            if b is not None and np.packbits(b[:224]).tobytes() != u["header"]:       # another burst began on top of this one
                return self._begin(b, ev)
            if b is not None or u["slot"] == 1:
                u["left"] -= 1
                return True
        if u["left"] <= 0:
            ev += self._over()
            return False
        u["left"] -= 1
        e = u["event"]
        if L is not None and e["event"] == "data":
            n, k = DATA_INFO[e["mcs"]], PAYLOAD[e["mcs"]]
            full = np.zeros(2 * (n + 6))
            full[KEEP_D[e["mcs"]]] = L
            b = viterbi(full, n + 6)[:n]
            i = _num(b[8:16])
            if crc16(b[:-16]) ^ e["session"] == _num(b[-16:]) and _num(b[:8]) == e["block"] and i < e["block_frames"]:
                e["frames"][i] = np.packbits(b[16:16 + 8 * k]).tobytes()[:e["size"] - (e["block"] * WINDOW + i) * k]
        return True

    def _over(self):
        u, self.burst = self.burst, None
        return [u["event"]] if u else []

    def close(self):
        """No more samples."""
        ev = []
        if self.call is None and self.burst is None:
            self.y = np.concatenate([self.y, np.zeros(2 * SPS * FRAME + 100)])       # a header that was waiting for its other copy
            ev = self._work()
        return ev + self._clean(self._end("lost") + self._over())
