# SPDX-License-Identifier: MIT
"""Signals for the joint runs, at phase 1's 24 kHz: real HD DATA bursts and M17 transmissions, made by candidate 4's own host code (hddata/, research/m17link-hd-voice-data/), and LRD bursts.
M17LINK_FP31=<checkout of candidate 4>, HD_NATIVE_OUT=<where its native/build.sh put libhdlab.so>. SYNTHETIC"""
import ctypes as C
import functools
import os
import sys
import zlib
from pathlib import Path

from sim4 import B, FORMATS, P4, R, np, run, save, show, wave  # noqa: F401
from scipy import signal

sys.path[:0] = [str(P4 / "native")]
FP31 = Path(os.environ.get("M17LINK_FP31", "."))
for q in ("sdr", "hddata", "host/sdk/python", "research/m17link-hd-voice-data"):
    sys.path.append(str(FP31 / q))
from m17link_hd import wire as W  # noqa: E402
from hdlab.wave import Wave, modulate  # noqa: E402
import joint as J  # noqa: E402

HD = Wave("hd", 4800, 4, 2400, "rrc", .2, osr=10)
M17 = Wave("m17", 4800, 4, 2400, "rrc", .5, osr=10)


def _z(symbols, w):
    return signal.resample_poly(modulate(symbols, w), 1, 2)                                # 48 -> 24 kHz


def hd(r, frames, mcs=2, dst=J.OWN):
    """One HD DATA burst with that many data frames (40 ms each) -> samples"""
    n = W.MCS[mcs]
    b = r.integers(0, 256, n * frames - int(r.integers(0, n - 1))).astype(np.uint8).tobytes()
    return _z(W.symbols(W.encode(W.Data(0x12F34AB, dst, int(r.integers(1, 255)), mcs, 0, frames, len(b), zlib.crc32(b), {i: b[k:k + n] for i, k in enumerate(range(0, len(b), n))}))), HD)


def text(r, chars=40):
    """An ordinary HD DATA message to this station, one that it can deliver"""
    from m17link_hd import objects as O
    b = O.text("".join(r.choice(list("abcdefghijklmnop "), chars)), object_id=int(r.integers(1, 1 << 16))).pack()
    n = W.MCS[2]
    f = {i: b[k:k + n] for i, k in enumerate(range(0, len(b), n))}
    return _z(W.symbols(W.encode(W.Data(0x12F34AB, J.OWN, int(r.integers(1, 255)), 2, 0, len(f), len(b), zlib.crc32(b), f))), HD)


@functools.cache
def _lib():
    x = C.CDLL(str(Path(os.environ["HD_NATIVE_OUT"]) / "libhdlab.so"))
    x.hd_pipe_m17.argtypes = [C.c_uint64, C.c_uint64, C.c_int, C.c_char_p, C.c_uint, C.c_char_p, C.c_uint]
    return x


def m17(r, seconds=0., size=60):
    """Standard M17 by RadioFoundry's own engine: a voice stream of that length, or one packet"""
    b = r.integers(0, 256, int(seconds / .04) * 16 if seconds else size).astype(np.uint8)
    if not seconds:
        b[0] = 5                                                                        # SMS
    out = C.create_string_buffer(192 * 400)
    n = _lib().hd_pipe_m17(0x2222, 0x12F34AB, int(not seconds), b.tobytes() + bytes(64), len(b), out, len(out))
    assert n
    return _z(np.array([1, 3, -1, -3])[np.frombuffer(out.raw[:n], np.uint8)], M17)


def lrd(r, fmt=3, tones=None):
    """-> samples, information bits, number of the message (to this station)"""
    info, msg = r.integers(0, 2, FORMATS4[fmt][1] - 24).astype(np.uint8), int(r.integers(8)) * 32
    msg += int("".join(map(str, info[3:8])), 2)
    return wave(B.tones(FORMATS4, fmt, info, J.PAIR, msg)[:tones]), info, msg


FORMATS4 = [(440, 96), (690, 176), (0, 0), (1040, 448)]                                  # the port's own


def mix(parts, seconds, cn0, r, spread=300.):
    """parts: (samples, start in s, dB-Hz, carrier offset or None). One FM receiver hears their sum with noise -> int16 at 8 kHz. cn0: of a part of amplitude one"""
    z = np.zeros(int(seconds * R.FS), complex)
    for y, at, level, off in parts:
        i = int(at * R.FS)
        y = y[:max(0, z.size - i)]
        off = float(r.uniform(-spread, spread)) if off is None else off
        z[i:i + y.size] += 10 ** ((level - cn0) / 20) * y * np.exp(2j * np.pi * (off * np.arange(y.size) / R.FS + r.uniform()))
    x = R.dm32(R.Channel(cn0).apply(z, r, 0., 0.), phase=float(r.uniform()))
    return x[:x.size // 256 * 256]
