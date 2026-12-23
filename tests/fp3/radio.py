# SPDX-License-Identifier: MIT
"""The FP3 laboratory firmware's own receive chain on this computer: soft modem, framer, standard M17, HD voice, HD DATA, the mailbox and the raw
frame port, as compiled into the image (research/m17link-hd-voice-data/native, libhdlab.so). SIMULATION: no radio, no timing."""
import ctypes as C

import numpy as np
from air import HD, M17, air  # noqa: F401
from hdlab import pipe as P
from hdlab.native import BUILD
from m17link_hd import wire as W

LIB = BUILD / "libhdlab.so"
STATS = ("bursts", "header_fail", "others", "frames", "delivered", "repeats", "damaged", "refused", "full", "withheld", "raw_dropped")
_lib = None


def lib():
    global _lib
    if _lib is None:
        _lib = C.CDLL(str(LIB))
        _lib.hd_pipe_rx_stats.restype = _lib.hd_pipe_voice_stats.restype = _lib.hd_pipe_data_stats.restype = C.c_void_p
        _lib.hd_pipe_m17.argtypes = [C.c_uint64, C.c_uint64, C.c_int, C.c_char_p, C.c_uint, C.c_char_p, C.c_uint]
    return _lib


class Radio(P.Radio):
    """me: this station's address, None: HD DATA off (HD voice stays on)."""

    def __init__(self, me=None, hd=True):
        self.L = lib()
        self.L.hd_pipe_data(int(me is not None), C.c_uint64(me or 0))
        while self.mail():
            pass
        self.d0, self.v0 = self._data(), self.voice()
        assert self.L.hd_pipe_open(int(hd), 0)
        self.t0 = None

    def _data(self):
        return self._s(self.L.hd_pipe_data_stats(), STATS)

    def data(self):
        return {k: v - self.d0[k] for k, v in self._data().items()}

    def heard(self):
        return {k: v - self.v0[k] for k, v in self.voice().items()}

    def mail(self):
        s, o = C.create_string_buffer(6), C.create_string_buffer(400)
        n = self.L.hd_pipe_mail(s, o)
        return (int.from_bytes(s.raw, "big"), o.raw[:n]) if n else None

    def mails(self):
        out = []
        while m := self.mail():
            out.append(m)
        return out

    def play(self, *signals):
        return np.concatenate([self.run(P.tap(z)) for z in signals])

    def done(self):
        """Closes everything and checks what must hold after any input."""
        self.close()
        self.L.hd_pipe_data(0, C.c_uint64(0))
        assert self.L.hd_pipe_lab(2) == 1, "written outside the lent block"
        assert self.info(3) == 1, "written outside the shared codec memory"
        assert self.info(0) == self.info(1), "the codec claim was not given back"

    # the serial link, port 3
    def host(self, payload):
        self.L.hd_pipe_raw_feed(payload, len(payload))

    def out(self):
        b, x = C.create_string_buffer(404), b""
        while n := self.L.hd_pipe_raw_next(b, len(b)):
            x += b.raw[:n]
        return x


def signal(*parts, cn0=60, **k):
    """Bursts of HD DATA messages (wire.Data ...) or ready (symbols, wave) pairs, with silence between."""
    out = []
    for p in parts:
        out += [p if isinstance(p, tuple | int) else (W.symbols(W.encode(p)), HD), 4800]
    return air(out, cn0=cn0, **k)
