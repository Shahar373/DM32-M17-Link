# SPDX-License-Identifier: MIT
"""SIMULATION: whole radios on this computer (radio_core.c, libradio.so), each a copy of the library of its own, that hear each other. The air
between them carries the transmitted symbols, with noise or cuts on demand; over_iq gives a transmission to the complete modem chain instead."""
import ctypes as C
import os
import shutil
import tempfile
from pathlib import Path

import numpy as np
from hdlab.native import BUILD

LIB = Path(os.environ.get("M17LINK_RADIO_LIB", Path(BUILD) / "libradio.so"))      # another profile's radio: build_radio.sh, RADIO_PROFILE
STEP, SYMS, PCM = .06, 288, 480                                             # rc_run
PACKET, VOICE, HD = 0, 1, 2                                                 # message routes
STANDARD, LIVE, DATA = 0, 1, 2                                              # modes
C3200, C1600, IMBE = 0, 1, 2                                                # PTT codecs
IDLE, TX, DENIED = 0, 2, 3
LINK = ("none", "waiting", "on_air", "delivered", "unknown", "rejected", "not_sent", "interrupted")
_n = 0


class Radio:
    def __init__(self, call, dst="ALL", fresh=False, flash=b""):
        global _n
        _n += 1
        self.dir = tempfile.TemporaryDirectory()
        so = Path(self.dir.name) / f"radio{_n}.so"                          # the loader shares a library with the same file
        shutil.copy(LIB, so)
        self.L, self.call = C.CDLL(str(so)), call
        self.L.rc_get.restype, self.L.rc_text.restype = C.c_uint32, C.c_char_p
        self.sent, self.spk, self.mic, self.bursts = [], [], np.zeros(PCM, np.int16), []
        self.on, self.hook = 0, None
        if flash:                           # the settings record an earlier start wrote
            self.L.rc_flash(1, flash, len(flash))
        assert self.L.rc_open(call.encode(), dst.encode())
        if not fresh:                       # a new radio of this image starts with TX inhibit on (K19): its operator
            self.key(0)                     # switches it off at the radio's own keys
            self.inhibit(0)

    def __getattr__(self, k):                                              # r.ptt(1), r.mode(2): the library's rc_ ...
        f = getattr(self.L, "rc_" + k)
        return lambda *a: f(*[x.encode() if isinstance(x, str) else x for x in a])

    def get(self, k):
        v = self.L.rc_get(k.encode())
        assert v != 0xFFFFFFFF, k
        return v

    def flash(self):
        b = C.create_string_buffer(256)
        n = self.L.rc_flash(0, b, 0)
        return b.raw[:n]

    def text(self, k):
        return self.L.rc_text(k.encode()).decode()

    def step(self, rx, soft, carrier):
        tx, spk = np.zeros(SYMS, np.uint8), np.zeros(PCM, np.int16)
        on = self.L.rc_run(rx.ctypes.data_as(C.c_char_p), soft.ctypes.data_as(C.c_char_p), tx.ctypes.data_as(C.c_char_p),
                           self.mic.ctypes.data_as(C.c_char_p), spk.ctypes.data_as(C.c_char_p), int(carrier))
        self.spk.append(spk)
        if on & 1 or on & 2:
            part = np.concatenate([tx[:144] if on & 1 else tx[:0], tx[144:] if on & 2 else tx[:0]])
            if self.on:
                self.bursts[-1] = np.concatenate([self.bursts[-1], part])
            else:
                self.bursts.append(part)
        self.on = on
        return on, tx

    def box(self, box):
        out, b = [], C.create_string_buffer(900)
        while self.L.rc_msg(box, len(out), b, len(b)):
            st, via, peer, why, text = b.value.decode().split("|", 4)
            out.append(dict(state=st, via=int(via), peer=int(peer), why=int(why), text=text))
        return out

    def link(self):
        x = (C.c_uint32 * 8)()
        self.L.rc_link(x)
        return dict(zip(("state", "why", "frames", "missing", "bursts", "queries", "answers", "answers_lost"), [LINK[x[0]], *x[1:]], strict=True))

    def report(self, kind, ask=False):
        to = C.c_uint64()
        return self.L.rc_report(kind, int(ask), C.byref(to))

    # the serial line
    def write(self, b):
        self.L.rc_serial_in(b, len(b))

    def read(self):
        b, out = C.create_string_buffer(4096), b""
        while n := self.L.rc_serial_out(b, len(b)):
            out += b.raw[:n]
        return out

    def check(self):
        assert self.get("violations") == 0, "modulated without the transmitter"
        assert self.get("failures") == 0 and self.get("rekeys") == 0


class Air:
    """lose(sender, symbols) may change what the others hear of one 60 ms step; noise: standard deviation on levels of -3 to 3."""

    def __init__(self, *radios, noise=0.0, seed=1):
        self.r, self.noise, self.lose, self.rng, self.t = list(radios), noise, None, np.random.default_rng(seed), 0.0
        self.now = {x: (0, None) for x in self.r}
        self.each = None                                                    # called after every step: a computer on the serial line
        self.run(1)

    def run(self, seconds, until=None):
        for _ in range(int(round(seconds / STEP))):
            heard = []
            for x in self.r:
                lv, any_on = self.rng.normal(0, 1.6, SYMS), False
                for y in self.r:
                    on, tx = self.now[y]
                    for k in (0, 1):
                        if y is not x and on >> k & 1:
                            lv[144 * k:144 * (k + 1)] = LEVEL[tx[144 * k:144 * (k + 1)]] + self.rng.normal(0, self.noise, 144) * bool(self.noise)
                            any_on = True
                heard.append((lv, any_on))
            nxt = {}
            for x, (lv, on) in zip(self.r, heard, strict=True):
                hard = HARD[(lv >= 0).astype(int) * 2 + (np.abs(lv) >= 2)]
                nxt[x] = x.step(hard.astype(np.uint8), np.clip(np.rint(lv * 32), -127, 127).astype(np.int8), on)
            self.now = nxt
            if self.lose:
                self.now = {x: self.lose(x, on, tx) if on else (on, tx) for x, (on, tx) in nxt.items()}
            self.t += STEP
            if self.each:
                self.each()
            if until and until():
                return True
        return until is None

    def talk(self, radio, pcm, tail=.6):
        """PTT down, speech into the microphone, PTT up."""
        radio.ptt(1)
        for i in range(0, len(pcm), PCM):
            radio.mic = np.resize(np.append(pcm[i:i + PCM], np.zeros(PCM, np.int16)), PCM).astype(np.int16)
            self.run(STEP)
        radio.mic = np.zeros(PCM, np.int16)
        radio.ptt(0)
        self.run(tail)

    def done(self):
        for x in self.r:
            x.check()


LEVEL = np.array([1, 3, -1, -3], float)                                     # dibits 0-3
HARD = np.array([2, 3, 0, 1])
