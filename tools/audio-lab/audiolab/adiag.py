# SPDX-License-Identifier: MIT
"""Local self-listen diagnostic ("Audio Test") simulator, Phase 22B.2.

Two engines with one interface:

  native   the firmware candidate itself, tools/audio-lab/native/adiag/m17l_adiag.c (built with M17L_AUDIO_DIAG=1)
           through its host shim (libadiag_native, built by build_native.sh). Codec 2 is the radio's own c2fx 3200
           and c2x1600 1600. This is the code a future firmware session would integrate.
  python   a line-by-line Python model of the same state machine, for machines without the native build (Windows
           without a compiler). Its codec is whatever backend the lab has (default: reference libcodec2 via pycodec2),
           so its 3200/1600 sound is the reference decoder's, not the radio's; the state machine, pool arithmetic,
           A-law, levels and warnings are identical and are cross-checked against the C by the tests.

Neither engine touches a device: microphone blocks come from the caller (synthetic in tests; a WAV or a browser
recording made by explicit user action in the lab) and output blocks go back to the caller. Neither has any transmit,
PTT, modem or network operation.
"""
from __future__ import annotations

import ctypes
import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

BLOCK = 160
RATE = 8000
BYTES_PER_BLOCK = 172
POOL_OVERHEAD = 16
MAX_MS = 10000
MIN_MS = 1000
MIN_REC_MS = 300
CLIP = 32000
SILENT_DB10 = -500
DB10_NONE = -999

STATES = ["OFF", "IDLE", "MONITOR", "RECORDING", "PROCESSING", "READY", "PLAYING", "ERROR"]
OFF, IDLE, MONITOR, RECORDING, PROCESSING, READY, PLAYING, ERROR = range(8)
ERRORS = ["NONE", "NO_MEMORY", "CODEC", "EMPTY", "STATE", "ARG"]
E_NONE, E_NO_MEMORY, E_CODEC, E_EMPTY, E_STATE, E_ARG = range(6)
PLAY = {"original": 0, "3200": 1, "1600": 2}
KINDS = {"compare": 0, "original": 1, "3200": 2, "1600": 3, "pcm16": 4}   # pcm16: Phase 22C
KIND_NAMES = {v: k for k, v in KINDS.items()}
KIND_PLAYS = {0: ("original", "3200", "1600"), 1: ("original",), 2: ("3200",), 3: ("1600",), 4: ("original",)}
PF_SKIP_FIRST = 0x01                   # Phase 22C play option (1600): frame 0 played as silence
PF_NEUTRAL_FIRST = 0x02                # Phase 22C play option (1600): frame 0 decoded as the warm silence frame
NEUTRAL_1600 = bytes.fromhex("000000002575ddf2")
W_CLIP, W_SILENCE, W_FULL, W_OUT_CLIP = 1, 2, 4, 8
WARNINGS = {W_CLIP: "clipping", W_SILENCE: "silence", W_FULL: "full", W_OUT_CLIP: "output_clipping"}

LOG2_FRAC = [round(math.log2(1 + i / 256) * 256) for i in range(256)]


def _has(kind: int):
    return kind in (0, 1), kind in (0, 2), kind in (0, 3)          # A-law, 3200, 1600


def _orig_bytes(kind: int) -> int:
    """Bytes of the uncoded copy a block: A-law 160, PCM16 320 (Phase 22C), none 0."""
    return BLOCK if kind in (0, 1) else 2 * BLOCK if kind == 4 else 0


def _per8_over(kind: int):
    a, b, c = _has(kind)
    return _orig_bytes(kind) * 8 + (64 if b else 0) + (32 if c else 0), (8 if b else 0) + (8 if c else 0)


def pool_for_ms(ms: int, kind: str = "compare") -> int:
    """Smallest pool for a take of ms milliseconds (whole 40 ms) of a kind."""
    per8, over = _per8_over(KINDS[kind])
    blocks = ((ms + 39) // 40) * 2
    return (blocks * per8 + 7) // 8 + over


def cap_blocks_for(pool_len: int, kind: int = 0) -> int:
    per8, over = _per8_over(kind)
    if kind not in KIND_NAMES or pool_len < over:
        return 0
    r = pool_len - over
    b = (r // per8) * 8 + ((r % per8) * 8) // per8
    b &= ~1
    return min(b, (MAX_MS // 20) & ~1)


def capacity_ms(pool_len: int, kind: str = "compare") -> int:
    ms = cap_blocks_for(pool_len, KINDS[kind]) * 20
    return 0 if ms < MIN_MS else ms


def db10(e: int) -> int:
    """m17l_adiag_db10: tenths of dBFS of a mean (|x| >> 4)^2 energy, integer only."""
    if e <= 0:
        return DB10_NONE
    e = min(e, 1 << 22)
    n = e.bit_length() - 1
    f = (e >> (n - 8)) & 255 if n >= 8 else (e << (8 - n)) & 255
    rel = 22 * 256 - (n * 256 + LOG2_FRAC[f])
    d = (rel * 30103 + 128000) // 256000
    return -998 if d > 998 else -d


def peak_db10(p: int) -> int:
    return db10((p * p) >> 8)


_SEG_END = (0x1F, 0x3F, 0x7F, 0xFF, 0x1FF, 0x3FF, 0x7FF, 0xFFF)


def alaw_enc1(x: int) -> int:
    v = x >> 3
    if v >= 0:
        mask = 0xD5
    else:
        mask = 0x55
        v = -v - 1
    seg = 0
    while seg < 8 and v > _SEG_END[seg]:
        seg += 1
    if seg >= 8:
        return 0x7F ^ mask
    a = seg << 4
    a |= (v >> 1) & 0x0F if seg < 2 else (v >> seg) & 0x0F
    return a ^ mask


def alaw_dec1(a: int) -> int:
    a ^= 0x55
    t = (a & 0x0F) << 4
    seg = (a & 0x70) >> 4
    if seg == 0:
        t += 8
    elif seg == 1:
        t += 0x108
    else:
        t = (t + 0x108) << (seg - 1)
    return t if a & 0x80 else -t


ALAW_ENC = np.array([alaw_enc1(x) for x in range(-32768, 32768)], dtype=np.uint8)   # index x + 32768
ALAW_DEC = np.array([alaw_dec1(a) for a in range(256)], dtype=np.int16)


def alaw_encode(pcm: np.ndarray) -> np.ndarray:
    return ALAW_ENC[np.asarray(pcm, dtype=np.int32) + 32768]


def alaw_decode(b: np.ndarray) -> np.ndarray:
    return ALAW_DEC[np.asarray(b, dtype=np.uint8)]


@dataclass
class Status:
    state: str
    err: str
    play: str
    kind: str
    warnings: list[str]
    rec_samples: int
    cap_samples: int
    pos: int
    total: int
    clip_samples: int
    raw_clip_samples: int
    out_clip_samples: int
    take_rms_db10: int
    take_peak_db10: int
    out_peak_db10: int
    peak_db10: int
    rms_db10: int
    raw_peak_db10: int
    hold_db10: int
    cycles: int

    @property
    def remaining_ms(self) -> int:
        return max(0, self.cap_samples - self.rec_samples) * 1000 // RATE

    def as_dict(self) -> dict:
        d = dict(self.__dict__)
        d["remaining_ms"] = self.remaining_ms
        d["rec_ms"] = self.rec_samples * 1000 // RATE
        d["cap_ms"] = self.cap_samples * 1000 // RATE
        return d


def _status_from(state, err, play, kind, warn, rec, cap, pos, total, clip, rclip, oclip, trms, tpk, opk, pk, rms, rpk, hold,
                 cycles) -> Status:
    return Status(STATES[state], ERRORS[err], [k for k, v in PLAY.items() if v == play][0], KIND_NAMES.get(kind, "?"),
                  [n for b, n in WARNINGS.items() if warn & b], rec, cap, pos, total, clip, rclip, oclip, trms, tpk,
                  opk, pk, rms, rpk, hold, cycles)


# ------------------------------------------------------------------------------------------------ Python model
class PyAdiag:
    """The m17l_adiag state machine in Python; codec sessions from audiolab.codecs."""

    engine = "python"

    def __init__(self, backend: str = "auto"):
        self.backend = backend
        self.state = OFF
        self.cycles = 0
        self._reset_fields()
        self.pool: bytearray | None = None
        self.codec_ok = False

    def _reset_fields(self):
        self.err = E_NONE
        self.play = 0
        self.kind = 0
        self.warn = 0
        self.cap_blocks = self.rec_blocks = 0
        self.pos = self.total = 0
        self.clip = self.raw_clip = self.out_clip = 0
        self.e_sum = 0
        self.peak = self.hold = self.out_peak = 0
        self.lv = [DB10_NONE] * 4                       # peak, rms, raw_peak, hold
        self._sess = None
        self._out = None

    # --- lifetime
    def init(self, pool_len: int | None, codec_ok: bool = True) -> int:
        if self.state != OFF:
            self.exit()
        self._reset_fields()
        self.pool = bytearray(pool_len) if pool_len else None
        self.codec_ok = codec_ok
        self.state = IDLE
        return 0

    def exit(self) -> None:
        if self.pool is not None:
            self.pool[:] = bytes(len(self.pool))
        self._close()
        self._reset_fields()
        self.pool = None
        self.codec_ok = False
        self.state = OFF

    def _close(self):
        if self._sess is not None:
            for s in self._sess.values():
                s.close()
            self._sess = None

    @property
    def pool_len(self) -> int:
        return len(self.pool) if self.pool is not None else 0

    def _fail(self, e):
        self.state, self.err = ERROR, e
        return -e

    def _off3200(self):
        return self.cap_blocks * _orig_bytes(self.kind)

    def _off1600(self):
        return self._off3200() + ((self.cap_blocks + 1) * 8 if _has(self.kind)[1] else 0)

    def _used(self):
        return self._off1600() + ((self.cap_blocks // 2 + 1) * 8 if _has(self.kind)[2] else 0)

    def _clear_take(self):
        if self.pool is not None and self.cap_blocks:
            end = self._used()
            self.pool[:end] = bytes(end)
        self._close()
        self.cap_blocks = self.rec_blocks = 0
        self.pos = self.total = 0
        self.clip = self.raw_clip = self.out_clip = 0
        self.e_sum = 0
        self.peak = self.out_peak = 0
        self.warn = 0
        self.lv = [DB10_NONE] * 4
        self.hold = 0

    # --- actions
    def monitor_start(self) -> int:
        if self.state not in (IDLE, READY, ERROR):
            return -E_STATE
        self._clear_take()
        self.err = E_NONE
        self.state = MONITOR
        return 0

    def record_start(self, max_ms: int = 0, kind: str = "compare") -> int:
        if kind not in KINDS:
            return -E_ARG
        if self.state not in (IDLE, READY, ERROR):
            return -E_STATE
        self._clear_take()
        self.err = E_NONE
        self.kind = KINDS[kind]
        cap = cap_blocks_for(self.pool_len, self.kind)
        if self.pool is None or cap * 20 < MIN_MS:
            return self._fail(E_NO_MEMORY)
        if not self.codec_ok and self.kind not in (KINDS["original"], KINDS["pcm16"]):
            return self._fail(E_CODEC)
        if max_ms:
            cap = min(cap, ((max_ms + 39) // 40) * 2)
        self.cap_blocks = cap
        if self.kind in (2, 3):
            from .codecs import open_session
            try:
                mode = 3200 if self.kind == 2 else 1600
                self._sess = {mode: open_session(mode, self.backend)}
            except Exception:  # noqa: BLE001
                self._close()
                return self._fail(E_CODEC)
            self._pend1600 = np.zeros(0, dtype=np.int16)
        self.state = RECORDING
        return 0

    def _live(self, k: int, pcm: np.ndarray):
        """C3200 / C1600: encode one block where the radio's encoder would run."""
        if self.kind == 2:
            o = self._off3200() + k * 8
            self.pool[o:o + 8] = self._sess[3200].encode(pcm)
        elif k % 2 == 0:
            self._pend1600 = pcm
        else:
            o = self._off1600() + (k // 2) * 8
            self.pool[o:o + 8] = self._sess[1600].encode(np.concatenate([self._pend1600, pcm]))

    @staticmethod
    def _block_peak(x):
        a = np.abs(np.asarray(x, dtype=np.int32))
        return int(min(a.max(), 32767)), int(np.sum(a >= CLIP))

    def mic_block(self, raw, pcm) -> int:
        if pcm is None:
            return -E_ARG
        if self.state not in (RECORDING, MONITOR):
            return -E_STATE
        pcm = np.asarray(pcm, dtype=np.int16)
        p, clipped = self._block_peak(pcm)
        m = np.abs(pcm.astype(np.int32)) >> 4
        e = int(np.sum(m * m)) // BLOCK
        self.lv[0] = peak_db10(p)
        self.lv[1] = db10(e)
        raw_clipped = 0
        if raw is not None:
            rp, raw_clipped = self._block_peak(raw)
            self.lv[2] = peak_db10(rp)
        if p > self.hold:
            self.hold = p
            self.lv[3] = self.lv[0]
        self.clip += clipped
        self.raw_clip += raw_clipped
        if clipped or raw_clipped:
            self.warn |= W_CLIP
        if self.state == MONITOR:
            return 1
        k = self.rec_blocks
        if _has(self.kind)[0]:
            self.pool[k * BLOCK:(k + 1) * BLOCK] = alaw_encode(pcm).tobytes()
        elif self.kind == 4:
            self.pool[k * 2 * BLOCK:(k + 1) * 2 * BLOCK] = pcm.astype("<i2").tobytes()
        else:
            self._live(k, pcm)
        self.e_sum += e
        self.peak = max(self.peak, p)
        self.rec_blocks += 1
        if self.rec_blocks >= self.cap_blocks:
            self.warn |= W_FULL
            self.record_stop()
            return 0
        return 1

    def record_stop(self) -> int:
        if self.state == MONITOR:
            self.state = IDLE
            return 0
        if self.state != RECORDING:
            return -E_STATE
        if self.rec_blocks * 20 < MIN_REC_MS:
            self._clear_take()
            return self._fail(E_EMPTY)
        if db10(self.e_sum // max(self.rec_blocks, 1)) < SILENT_DB10:
            self.warn |= W_SILENCE
        self.pos = 0
        if self.kind == 2:
            self.total = 1
        elif self.kind == 3:
            self.total = 2 + (self.rec_blocks & 1)
        else:
            if self.rec_blocks & 1:
                self.rec_blocks -= 1
                ob = _orig_bytes(self.kind)
                o = self.rec_blocks * ob
                self.pool[o:o + ob] = bytes(ob)
            if self.kind in (1, 4):
                self.total = 0
                self.state = READY
                return 0
            from .codecs import open_session
            self._close()
            try:
                self._sess = {3200: open_session(3200, self.backend), 1600: open_session(1600, self.backend)}
            except Exception:  # noqa: BLE001 - reported as the codec failure state
                self._close()
                self._clear_take()
                return self._fail(E_CODEC)
            self._pend1600 = np.zeros(0, dtype=np.int16)
            self.total = 2 * (self.rec_blocks + 2)
        self.state = PROCESSING
        return 0

    def process_step(self) -> int:
        if self.state != PROCESSING:
            return -E_STATE
        if self.kind in (2, 3):
            self._live(self.rec_blocks + self.pos, np.zeros(BLOCK, dtype=np.int16))
            self.pos += 1
            if self.pos < self.total:
                return 1
            if self.kind == 3:
                self.rec_blocks += self.rec_blocks & 1
            self.state = READY
            self.pos = self.total = 0
            self._close()
            return 0
        span = self.rec_blocks + 2
        pass2 = self.pos >= span
        k = self.pos - span if pass2 else self.pos
        if k < self.rec_blocks:
            pcm = alaw_decode(np.frombuffer(bytes(self.pool[k * BLOCK:(k + 1) * BLOCK]), dtype=np.uint8))
        else:
            pcm = np.zeros(BLOCK, dtype=np.int16)
        if not pass2:
            if k <= self.rec_blocks:
                o = self._off3200() + k * 8
                self.pool[o:o + 8] = self._sess[3200].encode(pcm)
        # 1600: the reference has no half-frame API, so a frame is encoded when both halves are in. The radio's
        # c2x1600_encode_half writes at half 0 (one frame of encoder delay); the frame count is the same.
        elif k % 2 == 0:
            self._pend1600 = pcm
        else:
            o = self._off1600() + (k // 2) * 8
            self.pool[o:o + 8] = self._sess[1600].encode(np.concatenate([self._pend1600, pcm]))
        self.pos += 1
        if self.pos < self.total:
            return 1
        self.state = READY
        self.pos = self.total = 0
        self._close()
        return 0

    def play_start(self, what: str, flags: int = 0) -> int:
        if what not in PLAY or flags & ~(PF_SKIP_FIRST | PF_NEUTRAL_FIRST) or flags == PF_SKIP_FIRST | PF_NEUTRAL_FIRST:
            return -E_ARG
        if self.state != READY:
            return -E_STATE
        if what not in KIND_PLAYS[self.kind]:
            return -E_ARG
        self.play = PLAY[what]
        skip = what == "1600" and bool(flags & PF_SKIP_FIRST)
        neutral = what == "1600" and bool(flags & PF_NEUTRAL_FIRST)
        self.pos = 0
        self.out_peak = 0
        self.out_clip = 0
        self.warn &= ~W_OUT_CLIP
        if what == "original" and self.kind == 4:
            self.total = self.rec_blocks * BLOCK
            self._out = np.frombuffer(bytes(self.pool[:2 * self.total]), dtype="<i2").astype(np.int16)
        elif what == "original":
            self.total = self.rec_blocks * BLOCK
            self._out = alaw_decode(np.frombuffer(bytes(self.pool[:self.total]), dtype=np.uint8))
        else:
            from .codecs import open_session
            mode = int(what)
            try:
                s = open_session(mode, self.backend)
            except Exception:  # noqa: BLE001
                return self._fail(E_CODEC)
            if mode == 3200:
                frames = [bytes(self.pool[self._off3200() + i * 8:self._off3200() + i * 8 + 8])
                          for i in range(self.rec_blocks + 1)]
            else:
                frames = [bytes(self.pool[self._off1600() + i * 8:self._off1600() + i * 8 + 8])
                          for i in range(self.rec_blocks // 2 + 1)]
            if neutral and frames:
                frames[0] = NEUTRAL_1600
            if skip:   # frame 0 (the start-up placeholder) is not decoded: 40 ms of silence instead
                parts = [np.zeros(2 * BLOCK, dtype=np.int16)] + [s.decode(f) for f in frames[1:]]
            else:
                parts = [s.decode(f) for f in frames]
            tail = s.flush()
            s.close()
            parts.append(tail if tail.size else np.zeros(BLOCK, dtype=np.int16))
            out = np.concatenate(parts).astype(np.int16)
            self.total = (self.rec_blocks + 2 + (1 if mode == 1600 else 0)) * BLOCK
            out = np.concatenate([out, np.zeros(max(0, self.total - out.size), dtype=np.int16)])[:self.total]
            self._out = out
        self.state = PLAYING
        return 0

    def play_block(self, out: np.ndarray | None = None):
        if self.state != PLAYING:
            return (0 if self.state == READY else -E_STATE), np.zeros(BLOCK, dtype=np.int16)
        if self.pos >= self.total:
            self.state = READY
            self.cycles += 1
            self._out = None
            return 0, np.zeros(BLOCK, dtype=np.int16)
        b = self._out[self.pos:self.pos + BLOCK]
        p, _ = self._block_peak(b)
        self.out_clip += int(np.sum((b == 32767) | (b <= -32767)))
        self.out_peak = max(self.out_peak, p)
        if self.out_clip:
            self.warn |= W_OUT_CLIP
        self.lv[0] = peak_db10(p)
        self.pos += BLOCK
        return 1, b.copy()

    def cancel(self) -> None:
        if self.state == OFF:
            return
        if self.state == PLAYING:
            self.state = READY
            self.pos = self.total = 0
            self._out = None
            return
        if self.state in (READY, IDLE):
            return
        self._clear_take()
        self.state = IDLE
        self.err = E_NONE

    def status(self) -> Status:
        r = self.rec_blocks
        return _status_from(self.state, self.err, self.play, self.kind, self.warn, r * BLOCK, self.cap_blocks * BLOCK, self.pos,
                            self.total, self.clip, self.raw_clip, self.out_clip,
                            db10(self.e_sum // r) if r else DB10_NONE, peak_db10(self.peak) if r else DB10_NONE,
                            peak_db10(self.out_peak) if self.out_peak else DB10_NONE, *self.lv, self.cycles)

    def pool_bytes(self) -> bytes:
        return bytes(self.pool) if self.pool is not None else b""


# ------------------------------------------------------------------------------------------------ native engine
class _CStatus(ctypes.Structure):
    _fields_ = [("state", ctypes.c_uint8), ("err", ctypes.c_uint8), ("play", ctypes.c_uint8), ("warn", ctypes.c_uint8),
                ("kind", ctypes.c_uint8), ("pad8", ctypes.c_uint8 * 3),
                ("rec_samples", ctypes.c_uint32), ("cap_samples", ctypes.c_uint32), ("pos", ctypes.c_uint32),
                ("total", ctypes.c_uint32), ("clip_samples", ctypes.c_uint32), ("raw_clip_samples", ctypes.c_uint32),
                ("out_clip_samples", ctypes.c_uint32), ("take_rms_db10", ctypes.c_int16),
                ("take_peak_db10", ctypes.c_int16), ("out_peak_db10", ctypes.c_int16), ("pad", ctypes.c_int16),
                ("peak_db10", ctypes.c_int16), ("rms_db10", ctypes.c_int16), ("raw_peak_db10", ctypes.c_int16),
                ("hold_db10", ctypes.c_int16), ("cycles", ctypes.c_uint32)]


def native_path() -> Path | None:
    from .codecs import native_library_path
    p = native_library_path()
    if p is None:
        return None
    for n in ("libadiag_native.so", "libadiag_native.dylib", "libadiag_native.dll", "adiag_native.dll"):
        if (p.parent / n).exists():
            return p.parent / n
    return None


_LIB = None


def _lib():
    global _LIB
    if _LIB is not None:
        return _LIB
    from .codecs import CodecUnavailable
    p = native_path()
    if p is None:
        raise CodecUnavailable("The native diagnostic engine is not built; run tools/audio-lab/build_native.sh")
    lib = ctypes.CDLL(str(p))
    if lib.ah_abi_version() != 3 or lib.ah_status_bytes() != ctypes.sizeof(_CStatus):
        raise CodecUnavailable("Native diagnostic ABI mismatch; rebuild with build_native.sh")
    vp, i16p = ctypes.c_void_p, ctypes.c_void_p
    lib.ah_new.restype = vp
    lib.ah_free.argtypes = [vp]
    lib.ah_init.argtypes = [vp, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int]
    lib.ah_exit.argtypes = [vp]
    lib.ah_capacity_ms.argtypes = [ctypes.c_uint32, ctypes.c_int]
    lib.ah_capacity_ms.restype = ctypes.c_uint32
    lib.ah_monitor_start.argtypes = [vp]
    lib.ah_record_start.argtypes = [vp, ctypes.c_uint32, ctypes.c_int]
    lib.ah_mic_block.argtypes = [vp, i16p, i16p]
    lib.ah_record_stop.argtypes = [vp]
    lib.ah_process_step.argtypes = [vp]
    lib.ah_play_start.argtypes = [vp, ctypes.c_int]
    lib.ah_play_start_opt.argtypes = [vp, ctypes.c_int, ctypes.c_uint]
    lib.ah_play_block.argtypes = [vp, i16p]
    lib.ah_cancel.argtypes = [vp]
    lib.ah_status.argtypes = [vp, ctypes.POINTER(_CStatus)]
    lib.ah_alaw_enc.argtypes = [ctypes.c_int16]
    lib.ah_alaw_enc.restype = ctypes.c_uint8
    lib.ah_alaw_dec.argtypes = [ctypes.c_uint8]
    lib.ah_alaw_dec.restype = ctypes.c_int16
    lib.ah_db10.argtypes = [ctypes.c_uint32]
    lib.ah_db10.restype = ctypes.c_int16
    _LIB = lib
    return lib


class NativeAdiag:
    """The C candidate (m17l_adiag.c) with the radio's fixed-point codecs."""

    engine = "native"
    backend = "radio-fx"

    def __init__(self, backend: str = "radio-fx"):
        self._l = _lib()
        self._h = self._l.ah_new()
        if not self._h:
            raise MemoryError("ah_new")
        self._pool = None

    def __del__(self):
        try:
            if getattr(self, "_h", None):
                self._l.ah_free(self._h)
                self._h = None
        except Exception:  # noqa: BLE001
            pass

    def init(self, pool_len: int | None, codec_ok: bool = True) -> int:
        self._pool = (ctypes.c_uint8 * pool_len)() if pool_len else None
        return self._l.ah_init(self._h, self._pool, pool_len or 0, 1 if codec_ok else 0)

    def exit(self) -> None:
        self._l.ah_exit(self._h)

    def monitor_start(self) -> int:
        return self._l.ah_monitor_start(self._h)

    def record_start(self, max_ms: int = 0, kind: str = "compare") -> int:
        if kind not in KINDS:
            return -E_ARG
        return self._l.ah_record_start(self._h, max_ms, KINDS[kind])

    def mic_block(self, raw, pcm) -> int:
        p = np.ascontiguousarray(pcm, dtype=np.int16)
        r = None if raw is None else np.ascontiguousarray(raw, dtype=np.int16)
        if p.size != BLOCK or (r is not None and r.size != BLOCK):
            return -E_ARG
        return self._l.ah_mic_block(self._h, None if r is None else r.ctypes.data, p.ctypes.data)

    def record_stop(self) -> int:
        return self._l.ah_record_stop(self._h)

    def process_step(self) -> int:
        return self._l.ah_process_step(self._h)

    def play_start(self, what: str, flags: int = 0) -> int:
        if what not in PLAY:
            return -E_ARG
        if flags:
            return self._l.ah_play_start_opt(self._h, PLAY[what], flags)
        return self._l.ah_play_start(self._h, PLAY[what])

    def play_block(self, out=None):
        b = np.zeros(BLOCK, dtype=np.int16)
        r = self._l.ah_play_block(self._h, b.ctypes.data)
        return r, b

    def cancel(self) -> None:
        self._l.ah_cancel(self._h)

    def status(self) -> Status:
        s = _CStatus()
        self._l.ah_status(self._h, ctypes.byref(s))
        return _status_from(s.state, s.err, s.play, s.kind, s.warn, s.rec_samples, s.cap_samples, s.pos, s.total,
                            s.clip_samples, s.raw_clip_samples, s.out_clip_samples, s.take_rms_db10,
                            s.take_peak_db10, s.out_peak_db10, s.peak_db10, s.rms_db10, s.raw_peak_db10, s.hold_db10,
                            s.cycles)

    def pool_bytes(self) -> bytes:
        return bytes(self._pool) if self._pool is not None else b""


def make_engine(engine: str = "auto", backend: str = "auto"):
    if engine in ("auto", "native"):
        try:
            return NativeAdiag()
        except Exception:  # noqa: BLE001
            if engine == "native":
                raise
    return PyAdiag(backend)


# ------------------------------------------------------------------------------------------------ helpers
@dataclass
class Take:
    """Result of a full record-process-play run (used by tests, the CLI, the gallery and the server)."""
    engine: str
    statuses: list = field(default_factory=list)       # status snapshots after each step (subsampled)
    outputs: dict = field(default_factory=dict)        # "original" / "3200" / "1600" -> int16 arrays
    final: Status | None = None


def run_take(eng, raw: np.ndarray, pcm: np.ndarray, *, pool_len: int = pool_for_ms(5000), max_ms: int = 0,
             plays=None, codec_ok: bool = True, keep_every: int = 25, exit_after: bool = True,
             kind: str = "compare") -> Take:
    """Record pcm (int16, the encoder's input) with raw for levels, process, play each variant; returns everything."""
    t = Take(engine=eng.engine)
    eng.init(pool_len, codec_ok)
    plays = KIND_PLAYS[KINDS[kind]] if plays is None else plays
    rc = eng.record_start(max_ms, kind)
    t.statuses.append(("record_start", eng.status()))
    if rc < 0:
        t.final = eng.status()
        if exit_after:
            eng.exit()
        return t
    n = min(raw.size, pcm.size) // BLOCK
    for i in range(n):
        r = eng.mic_block(raw[i * BLOCK:(i + 1) * BLOCK], pcm[i * BLOCK:(i + 1) * BLOCK])
        if i % keep_every == 0:
            t.statuses.append(("recording", eng.status()))
        if r <= 0:
            break
    if eng.status().state == "RECORDING":
        eng.record_stop()
    t.statuses.append(("stopped", eng.status()))
    while eng.status().state == "PROCESSING":
        eng.process_step()
    t.statuses.append(("processed", eng.status()))
    if eng.status().state == "READY":
        for what in plays:
            eng.play_start(what)
            blocks = []
            j = 0
            while True:
                r, b = eng.play_block()
                if r <= 0:
                    break
                blocks.append(b)
                if j % keep_every == 0:
                    t.statuses.append((f"play_{what}", eng.status()))
                j += 1
            t.statuses.append((f"played_{what}", eng.status()))
            t.outputs[what] = np.concatenate(blocks) if blocks else np.zeros(0, dtype=np.int16)
    t.final = eng.status()
    if exit_after:
        eng.exit()
    return t
