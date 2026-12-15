# SPDX-License-Identifier: MIT
"""Codec 2 backends for the lab. Every backend runs in this process, on local memory only.

  reference   libcodec2 1.2 (float) bundled in the pycodec2 wheel: installs with pip on Windows 11 x64 and Linux,
              no compiler. The default.
  system      a system libcodec2 through ctypes (Linux packages: libcodec2-1.2), when pycodec2 is missing.
  radio-fx    the fixed-point code the M17Link firmware compiles: c2fx 1.0.0 (3200) and c2x1600 (1600). Optional:
              built locally by build_native.sh from the pinned sources (tools/audio-lab/build/native).
  ref-pinned  the reference Codec 2 at the repository's pinned commit c7d739e, from the same native build.

Desktop results are HOST results. They do not show how the radio sounds over the air or how fast it runs.
"""
from __future__ import annotations

import ctypes
import ctypes.util
import os
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import CODEC_RATE

MODES = (3200, 1600)
FRAME_SAMPLES = {3200: 160, 1600: 320}
BYTES_PER_FRAME = 8
_LIBC2_MODE = {3200: 0, 1600: 2}
# Decoder output lag behind the encoder input, in samples at 8 kHz, measured on isolated voiced bursts (Phase 22A,
# docs/phase22a/AUDIO_ARCHITECTURE.md) and, for c2fx 3200, equal to the 320 samples c2fx.h documents. Used to line
# outputs up with the original so A/B switching lands on the same syllable. Not transport latency.
NOMINAL_DELAY = {("ref", 3200): 160, ("ref", 1600): 160, ("fx", 3200): 320, ("fx", 1600): 480}


def nominal_delay(backend: str, mode: int) -> int:
    return NOMINAL_DELAY[("fx" if backend == "radio-fx" else "ref", mode)]
HERE = Path(__file__).resolve().parent
LAB = HERE.parent


class CodecUnavailable(RuntimeError):
    """A backend that cannot be used here; the message says why and how to fix it."""


class CodecError(RuntimeError):
    pass


# ------------------------------------------------------------------------------------------------ backend sessions
class _Session:
    backend = ""
    label = ""
    mode = 3200

    @property
    def spf(self) -> int:
        return FRAME_SAMPLES[self.mode]

    def encode(self, pcm: np.ndarray) -> bytes:
        raise NotImplementedError

    def decode(self, bits: bytes | None) -> np.ndarray:
        raise NotImplementedError

    def flush(self) -> np.ndarray:
        return np.zeros(0, dtype=np.int16)

    def close(self) -> None:
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


class _PyCodec2(_Session):
    backend = "reference"

    def __init__(self, mode: int):
        try:
            import pycodec2  # type: ignore
        except Exception as e:  # pragma: no cover - depends on the install
            raise CodecUnavailable(f"pycodec2 is not installed ({e}). Run INSTALL_AUDIO_LAB") from e
        self.mode = mode
        try:
            self._c = pycodec2.Codec2(mode)
        except Exception as e:
            raise CodecError(f"Codec 2 {mode} failed to initialise: {e}") from e
        if self._c.samples_per_frame() != self.spf or self._c.bytes_per_frame() != BYTES_PER_FRAME:
            raise CodecError("pycodec2 reports an unexpected frame size")
        self.label = f"Reference Codec 2 {mode} (libcodec2 1.2, float, pycodec2)"

    def encode(self, pcm):
        return bytes(self._c.encode(np.ascontiguousarray(pcm, dtype=np.int16)))

    def decode(self, bits):
        if bits is None:
            return np.zeros(self.spf, dtype=np.int16)
        return np.asarray(self._c.decode(bits), dtype=np.int16)

    def close(self):
        self._c = None


def _find_system_libcodec2() -> str | None:
    env = os.environ.get("AUDIOLAB_LIBCODEC2")
    if env and Path(env).exists():
        return env
    name = ctypes.util.find_library("codec2")
    if name:
        return name
    for cand in ("/usr/lib/x86_64-linux-gnu/libcodec2.so.1.2", "/usr/lib/libcodec2.so.1.2",
                 "/usr/local/lib/libcodec2.so"):
        if Path(cand).exists():
            return cand
    return None


class _SystemLib(_Session):
    backend = "system"
    _lib = None

    def __init__(self, mode: int):
        path = _find_system_libcodec2()
        if not path:
            raise CodecUnavailable("No system libcodec2 found (Linux: apt install libcodec2-1.2)")
        if _SystemLib._lib is None:
            lib = ctypes.CDLL(path)
            lib.codec2_create.restype = ctypes.c_void_p
            lib.codec2_create.argtypes = [ctypes.c_int]
            lib.codec2_destroy.argtypes = [ctypes.c_void_p]
            lib.codec2_encode.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_void_p]
            lib.codec2_decode.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_char_p]
            lib.codec2_samples_per_frame.argtypes = [ctypes.c_void_p]
            lib.codec2_bytes_per_frame.argtypes = [ctypes.c_void_p]
            _SystemLib._lib = lib
        self.mode = mode
        self._h = _SystemLib._lib.codec2_create(_LIBC2_MODE[mode])
        if not self._h:
            raise CodecError(f"codec2_create({mode}) failed")
        self.label = f"Reference Codec 2 {mode} (system libcodec2, float)"

    def encode(self, pcm):
        buf = ctypes.create_string_buffer(BYTES_PER_FRAME)
        p = np.ascontiguousarray(pcm, dtype=np.int16)
        self._lib.codec2_encode(self._h, buf, p.ctypes.data)
        return buf.raw

    def decode(self, bits):
        out = np.zeros(self.spf, dtype=np.int16)
        if bits is not None:
            self._lib.codec2_decode(self._h, out.ctypes.data, bits)
        return out

    def close(self):
        if getattr(self, "_h", None):
            self._lib.codec2_destroy(self._h)
            self._h = None


def native_library_path() -> Path | None:
    env = os.environ.get("AUDIOLAB_NATIVE")
    if env:
        return Path(env) if Path(env).exists() else None
    names = ["libaudiolab_native.so", "libaudiolab_native.dylib", "libaudiolab_native.dll", "audiolab_native.dll"]
    for d in (LAB / "build" / "native", LAB / "build" / "native" / "Release"):
        for n in names:
            if (d / n).exists():
                return d / n
    return None


class _Native:
    lib = None
    path = None

    @classmethod
    def load(cls):
        if cls.lib is not None:
            return cls.lib
        p = native_library_path()
        if p is None:
            raise CodecUnavailable("The radio fixed-point backend is not built (optional). Developers: run "
                                   "tools/audio-lab/build_native.sh (needs CMake and a C compiler)")
        lib = ctypes.CDLL(str(p))
        lib.al_abi_version.restype = ctypes.c_int
        if lib.al_abi_version() != 1:
            raise CodecUnavailable("Native backend ABI mismatch; rebuild with build_native.sh")
        lib.al_open.restype = ctypes.c_void_p
        lib.al_open.argtypes = [ctypes.c_int, ctypes.c_int]
        lib.al_close.argtypes = [ctypes.c_void_p]
        lib.al_reset.argtypes = [ctypes.c_void_p]
        lib.al_encode.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_char_p]
        lib.al_decode.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_void_p]
        lib.al_flush.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        lib.al_fx_version.restype = ctypes.c_char_p
        lib.al_state_bytes.argtypes = [ctypes.c_int, ctypes.c_int]
        cls.lib, cls.path = lib, p
        return lib


class _NativeSession(_Session):
    impl = 0

    def __init__(self, mode: int):
        self._lib = _Native.load()
        if self.impl == 1 and not self._lib.al_has_ref():
            raise CodecUnavailable("The native build has no pinned reference (built with AL_NO_REF=1)")
        self.mode = mode
        self._h = self._lib.al_open(self.impl, mode)
        if not self._h:
            raise CodecError(f"native al_open({self.impl}, {mode}) failed")

    def encode(self, pcm):
        buf = ctypes.create_string_buffer(BYTES_PER_FRAME)
        p = np.ascontiguousarray(pcm, dtype=np.int16)
        if self._lib.al_encode(self._h, p.ctypes.data, buf) != 0:
            raise CodecError("encode failed")
        return buf.raw

    def decode(self, bits):
        out = np.zeros(self.spf, dtype=np.int16)
        if self._lib.al_decode(self._h, bits, out.ctypes.data) < 0:
            raise CodecError("decode failed")
        return out

    def flush(self):
        out = np.zeros(self.spf, dtype=np.int16)
        n = self._lib.al_flush(self._h, out.ctypes.data)
        return out[:max(n, 0)]

    def close(self):
        if getattr(self, "_h", None):
            self._lib.al_close(self._h)
            self._h = None


class _RadioFx(_NativeSession):
    backend = "radio-fx"
    impl = 0

    def __init__(self, mode):
        super().__init__(mode)
        v = self._lib.al_fx_version().decode()
        self.label = (f"Radio fixed-point {mode} (c2fx {v})" if mode == 3200
                      else f"Radio fixed-point {mode} (c2x1600 on c2fx {v})")


class _RefPinned(_NativeSession):
    backend = "ref-pinned"
    impl = 1

    def __init__(self, mode):
        super().__init__(mode)
        self.label = f"Reference Codec 2 {mode} (pinned c7d739e, float)"


BACKENDS = {"reference": _PyCodec2, "system": _SystemLib, "radio-fx": _RadioFx, "ref-pinned": _RefPinned}
BACKEND_LABELS = {
    "reference": "Reference libcodec2 1.2 (pycodec2)",
    "system": "Reference libcodec2 (system library)",
    "radio-fx": "Radio fixed-point (c2fx / c2x1600)",
    "ref-pinned": "Reference pinned c7d739e (native build)",
}


def open_session(mode: int, backend: str = "auto") -> _Session:
    if mode not in MODES:
        raise ValueError(f"Unsupported Codec 2 mode {mode}; the lab supports 3200 and 1600")
    if backend == "auto":
        errors = []
        for b in ("reference", "system"):
            try:
                return BACKENDS[b](mode)
            except CodecUnavailable as e:
                errors.append(str(e))
        raise CodecUnavailable("No Codec 2 backend is available: " + " | ".join(errors))
    if backend not in BACKENDS:
        raise ValueError(f"Unknown backend {backend!r}; choose one of {', '.join(BACKENDS)}")
    return BACKENDS[backend](mode)


def available_backends() -> dict[str, dict]:
    out = {}
    for name, cls in BACKENDS.items():
        try:
            s = cls(3200)
            label = s.label
            s.close()
            out[name] = {"available": True, "label": BACKEND_LABELS[name], "detail": label}
        except Exception as e:  # noqa: BLE001 - reported to the user, never raised
            out[name] = {"available": False, "label": BACKEND_LABELS[name], "detail": str(e)}
    return out


# ------------------------------------------------------------------------------------------------ whole-signal runs
@dataclass
class CodecRun:
    mode: int
    backend: str
    label: str
    decoded: np.ndarray            # float64, aligned to the input and the same length
    raw_decoded: np.ndarray        # int16, as the decoder produced it (not aligned)
    bits: bytes
    frames: int
    pad_samples: int               # zeros added to complete the last frame
    delay_samples: int             # decoder output lag used for alignment
    init_ms: float
    encode_ns: np.ndarray
    decode_ns: np.ndarray
    decode_failures: int = 0
    measured_delay: int = -1       # envelope cross-correlation estimate (information only)
    warnings: list[str] = field(default_factory=list)

    @property
    def bitrate(self) -> float:
        return self.frames * BYTES_PER_FRAME * 8 / (self.frames * FRAME_SAMPLES[self.mode] / CODEC_RATE) \
            if self.frames else 0.0


def estimate_delay(ref: np.ndarray, out: np.ndarray, max_lag: int = 1200) -> int:
    """Lag of `out` against `ref`, from cross-correlating smoothed energy envelopes (a parametric codec does not
    preserve the waveform, so a waveform cross-correlation is unreliable)."""
    n = min(ref.size, out.size)
    if n < 400:
        return 0
    k = np.ones(80) / 80.0
    a = np.convolve(ref[:n] ** 2, k, mode="same")
    b = np.convolve(out[:n] ** 2, k, mode="same")
    a = a - a.mean()
    b = b - b.mean()
    if not np.any(a) or not np.any(b):
        return 0
    best, lag = -np.inf, 0
    for L in range(0, min(max_lag, n // 2) + 1, 4):
        c = float(np.dot(a[:n - L], b[L:n]))
        if c > best:
            best, lag = c, L
    lo, hi = max(0, lag - 4), lag + 4
    for L in range(lo, min(hi, n // 2) + 1):
        c = float(np.dot(a[:n - L], b[L:n]))
        if c > best:
            best, lag = c, L
    return lag


def run_codec(x8k: np.ndarray, mode: int, backend: str = "auto", *, lost_frames: set[int] | None = None,
              align: bool = True, delay_override: int | None = None) -> CodecRun:
    """Encode and decode a whole 8 kHz signal (float, [-1, 1]); returns decoded audio aligned with the input."""
    from .wavio import to_int16

    x = np.asarray(x8k, dtype=np.float64)
    t0 = time.perf_counter()
    sess = open_session(mode, backend)
    init_ms = (time.perf_counter() - t0) * 1e3
    try:
        spf = sess.spf
        pcm = to_int16(x)
        frames_in = int(np.ceil(pcm.size / spf)) if pcm.size else 0
        pad = frames_in * spf - pcm.size
        tail = 2  # extra silent frames push the encoder look-ahead and decoder overlap out
        work = np.concatenate([pcm, np.zeros(pad + tail * spf, dtype=np.int16)])
        n = work.size // spf
        enc_ns = np.zeros(n, dtype=np.int64)
        dec_ns = np.zeros(n, dtype=np.int64)
        bits = bytearray()
        out = []
        failures = 0
        for i in range(n):
            fr = work[i * spf:(i + 1) * spf]
            a = time.perf_counter_ns()
            b = sess.encode(fr)
            enc_ns[i] = time.perf_counter_ns() - a
            bits += b
            a = time.perf_counter_ns()
            try:
                y = sess.decode(None if lost_frames and i in lost_frames else b)
                if y.size != spf:
                    raise CodecError("wrong output length")
            except CodecError:
                failures += 1
                y = np.zeros(spf, dtype=np.int16)
            dec_ns[i] = time.perf_counter_ns() - a
            out.append(y)
        tailpcm = sess.flush()
        if tailpcm.size:
            out.append(tailpcm)
        label = sess.label
        bname = sess.backend
    finally:
        sess.close()
    raw = np.concatenate(out) if out else np.zeros(0, dtype=np.int16)
    y = raw.astype(np.float64) / 32768.0
    measured = estimate_delay(x, y) if align and x.size >= 400 else -1
    if delay_override is not None:
        delay = delay_override
    elif align:
        delay = nominal_delay(bname, mode)
    else:
        delay = 0
    aligned = y[delay:delay + x.size]
    if aligned.size < x.size:
        aligned = np.concatenate([aligned, np.zeros(x.size - aligned.size)])
    return CodecRun(mode=mode, backend=bname, label=label, decoded=aligned, raw_decoded=raw, bits=bytes(bits),
                    frames=frames_in, pad_samples=pad, delay_samples=int(delay), init_ms=init_ms, encode_ns=enc_ns,
                    decode_ns=dec_ns, decode_failures=failures,
                   measured_delay=int(measured))


def platform_summary() -> dict:
    import platform
    return {"python": sys.version.split()[0], "platform": platform.platform(), "machine": platform.machine(),
            "processor": platform.processor() or "unknown", "numpy": np.__version__}
