# SPDX-License-Identifier: MIT
"""SYNTHETIC HD and M17 transmissions as IQ arrays, for tests/sdr/test_hd_reception.py and hd_sweep.py. Offline samples only: nothing here reaches a radio.

The bits come from the two independent transmitters (hddata/m17link_hd/wire.py; hdlab/hdproto.py, which needs scipy) or from the golden vectors."""
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
for p in ("sdr", "host/sdk/python", "hddata", "research/m17link-hd-voice-data"):
    if str(ROOT / p) not in sys.path:
        sys.path.append(str(ROOT / p))
from m17link_sdr import synth  # noqa: E402

END = np.array([3, -3, -3, 3, 3, 3, 3, 3.0])          # 0x7D55


def _rrc(a=.2, sps=10, span=8):
    t = np.arange(-span * sps, span * sps + 1) / sps + 1e-9
    h = (np.sin(np.pi * t * (1 - a)) + 4 * a * t * np.cos(np.pi * t * (1 + a))) / (np.pi * t * (1 - (4 * a * t) ** 2))
    return h / h.sum() * sps


def baseband(sym):
    """Symbols (+-1, +-3) -> FM deviation in Hz at 48 kHz: 800 Hz a level, root raised cosine 0.2."""
    x = np.zeros(10 * len(sym))
    x[5::10] = sym
    return (np.convolve(x, _rrc()) * 800).astype(np.float32)


def dibits(b: bytes):
    x = np.unpackbits(np.frombuffer(b, np.uint8))
    return np.array([1., 3., -1., -3.])[x[0::2] * 2 + x[1::2]]


def framed(frames):
    """Coded frames with their sync words -> one transmission."""
    return np.concatenate([np.tile([3., -3.], 96), *frames, np.tile(END, 6)])


def data(m):
    from m17link_hd import wire
    return wire.symbols(wire.encode(m))


def transfer(obj: bytes, mcs=2, src=0x112233, dst=0xAABBCC, session=0x1234, crc=None, only=None, size=None):
    """An object as its bursts, one a block. only: the frames (counted over the whole object) that are sent."""
    import zlib

    from m17link_hd import wire as W
    k = W.MCS[mcs]
    total = W.frame_count(len(obj), mcs)
    out = []
    for b in range(-(-total // 88)):
        n = range(b * 88, min(total, b * 88 + 88))
        f = {i - b * 88: obj[i * k:i * k + k] for i in n if only is None or i in only}
        if f:
            out.append(data(W.Data(src, dst, session, mcs, b, len(n), size or len(obj), zlib.crc32(obj) if crc is None else crc, f)))
    return out


def voice(n, seed=3, src=0x112233, dst=0xAABBCC, codec=1):
    """(symbols, the codec frames in them): random bits, no speech."""
    from hdlab import hdproto as H
    b = np.random.default_rng(seed).integers(0, 2, (n, 176)).astype(np.uint8)
    return H.voice_burst(dst, src, codec, list(b), 7), [[np.packbits(x[:88]).tobytes(), np.packbits(x[88:]).tobytes()] for x in b]


def air(parts, rate=48000, offset=0., cn0=None, cfo=0., seed=1, gap=.15, amplitude=.3):
    """parts: symbols, an M17 item for synth.baseband (dict) or seconds of silence. cn0 in dB-Hz over the full rate; None: very little noise."""
    quiet = np.zeros(int(gap * rate), np.complex64)
    z = [quiet]
    for p in parts:
        if isinstance(p, (int, float)):
            z.append(np.zeros(int(p * rate), np.complex64))
            continue
        bb = synth.baseband(p.get("kind", "sms"), p["text"], p.get("src", "4Z5ABC")) if isinstance(p, dict) else baseband(p)
        z += [synth.to_iq(bb, float(rate), offset + cfo) * np.float32(amplitude), quiet]
    z = np.concatenate(z)
    sd = amplitude * np.sqrt(rate / 10 ** ((90 if cn0 is None else cn0) / 10) / 2)
    g = np.random.default_rng(seed)
    return (z + g.normal(0, sd, z.size) + 1j * g.normal(0, sd, z.size)).astype(np.complex64)
