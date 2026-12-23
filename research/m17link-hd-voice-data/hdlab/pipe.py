# SPDX-License-Identifier: MIT
"""ctypes view of native/hd_pipe.c: the firmware's receive chain (soft modem, framer, M17, HD, IMBE) fed with discriminator samples (SIMULATION)."""
from __future__ import annotations

import ctypes as C

import numpy as np
from scipy import signal

from . import wave
from .native import BUILD, STATS, b6, _sym, lib  # noqa: F401

KIND = {1: "m17_start", 2: "m17_lsf", 3: "m17_voice", 4: "m17_bad", 5: "m17_lost", 6: "m17_end", 7: "m17_packet", 20: "hd_start", 21: "hd_late", 22: "hd_end"}
VOICE = ("calls", "frames", "concealed", "underruns", "dropped", "busy", "late", "dec_n", "dec_max", "dec_avg16")
FS = 48000


class Event(C.Structure):
    _fields_ = [("kind", C.c_int32), ("arg", C.c_int32), ("data", C.c_uint8 * 56)]


def L():
    x = lib("libhdpipe.so")
    x.hd_pipe_rx_stats.restype = x.hd_pipe_voice_stats.restype = C.c_void_p
    return x


def available():
    return (BUILD / "libhdpipe.so").exists()


def tap(z, counts=5.8, phase=0.0, channel=12.5):
    """Complex baseband at 48 kHz -> the DM32's 8 kHz discriminator copy as int16 (the path hdlab/wave.py describes)."""
    d = wave.disc(wave._chan(np.asarray(z, np.complex64), FS, wave.DM32_IF_HZ[channel]), FS)
    d = signal.fftconvolve(d, wave._tap_fir(FS), "same")
    t = np.arange(int(d.size / 6) - 2) * 6 + phase * 6
    return np.clip(np.round(np.interp(t, np.arange(d.size), d) * counts), -32768, 32767).astype(np.int16)


def m17(dst, src, data: bytes, packet=False):
    """A standard M17 transmission by RadioFoundry's own engine: symbols."""
    out = C.create_string_buffer(192 * 400)
    n = L().hd_pipe_m17(C.c_uint64(dst), C.c_uint64(src), int(packet), data, len(data), out, len(out))
    assert n
    return _sym(out.raw[:n])


class Radio:
    def __init__(self, hd=True):
        self.L = L()
        assert self.L.hd_pipe_open(int(hd), 0)

    def run(self, x):
        x = np.ascontiguousarray(x, np.int16)
        out = np.zeros(x.size // 160 * 160, np.int16)
        self.L.hd_pipe_run(x.ctypes.data_as(C.c_void_p), x.size, out.ctypes.data_as(C.c_void_p))
        return out

    def close(self):
        self.L.hd_pipe_close()

    def retune(self):
        self.L.hd_pipe_retune()

    def m17_playing(self, on):
        self.L.hd_pipe_m17_playing(int(on))

    def events(self):
        e = (Event * 20000)()
        n = self.L.hd_pipe_events(e, len(e))
        return [(KIND[x.kind], x.arg, bytes(x.data)) for x in e[:n]]

    def _s(self, p, names):
        return dict(zip(names, C.cast(C.c_void_p(p), C.POINTER(C.c_uint32 * len(names))).contents))

    def rx(self):
        return self._s(self.L.hd_pipe_rx_stats(), STATS)

    def voice(self):
        return self._s(self.L.hd_pipe_voice_stats(), VOICE)

    def info(self, i):
        return self.L.hd_pipe_info(i)


def imbe(pcm):
    pcm = np.ascontiguousarray(pcm, np.int16)
    n = pcm.size // 160
    bits, out = C.create_string_buffer(11 * n), np.zeros(160 * n, np.int16)
    L().hd_pipe_imbe(pcm.ctypes.data_as(C.c_void_p), n, bits, out.ctypes.data_as(C.c_void_p))
    return bits.raw, out


def bench():
    o = (C.c_uint32 * 3)()
    L().hd_pipe_bench(o)
    return tuple(o)
