# SPDX-License-Identifier: MIT
"""RadioFoundry's microphone chain for M17, ported bit for bit, and the Phase 22B limiter candidates (Phase 22B.4).

The radio's M17 transmit path (RadioFoundry PR 1593 at the pinned 56417e3e, core/m17/m17Voice.c tx_block()):

    raw mic (8 kHz int16, 20 ms blocks) -> hpf1 at 120 Hz -> miclimit at gain G -> c2fx_encode

    G = miclimit_add_db(radio_mic_pcm_q8(), M17_VOICE_CODEC_DB = 9)
    radio_mic_pcm_q8() = miclimit_db_q8(board.mic_pcm_db + step offset)   (DM-32UV: mic_pcm_db = 24, step 5 = 0 dB,
                                                                          2 dB a step from -10 to +10)

so at the default step the mic PCM gets +33 dB through a block peak limiter whose ceiling is 28000 (-1.37 dBFS).
hpf1() and miclimit_block() below follow core/dsp/hpf1.h and core/dsp/miclimit.h (MIT, The RadioFoundry Authors)
operation for operation, including C's truncating division; tests compare them against the C headers when a
RadioFoundry tree is present (librfdsp_ref, built by build_native.sh). Nothing here changes the radio.

Candidates (lab only, never production): a static soft-knee limiter, a lower miclimit ceiling, a look-ahead peak
limiter, plain hard clipping (the reference for "what clipping does"), and gain variants.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

BLOCK = 160
MICLIMIT_UNITY = 256
MICLIMIT_CEILING = 28000
MICLIMIT_RELEASE_Q8 = 271
DM32_MIC_PCM_DB = 24             # boards/dm32/radio_dm32.c MIC_PCM_DB (provisional upstream, "pending a bench sweep")
M17_VOICE_CODEC_DB = 9           # core/m17/m17Voice.h
MIC_GAIN_UNITY_STEP = 5
_DB_Q8 = [64, 72, 81, 91, 102, 114, 128, 144, 162, 181, 203, 228,
          256, 287, 322, 362, 406, 455, 511, 573, 643, 722, 810, 908,
          1019, 1144, 1283, 1440, 1615, 1812, 2033, 2282, 2560, 2872, 3223, 3616,
          4057, 4552, 5108, 5731, 6430, 7215, 8095, 9083, 10192, 11435,
          12830, 14396, 16153, 18123, 20335, 22816, 25600, 28724, 32228,
          36161, 40573, 45524, 51079, 57311, 64304]
DB_MIN, DB_MAX = -12, 48


def hpf1_k12(hz: int, rate: int = 8000) -> int:
    return (hz * 25736 + rate // 2) // rate


def _cdiv(a: int, b: int) -> int:
    """C integer division (truncates toward zero)."""
    q = abs(a) // abs(b)
    return q if (a >= 0) == (b > 0) else -q


def db_q8(db: int) -> int:
    return _DB_Q8[min(max(db, DB_MIN), DB_MAX) - DB_MIN]


def add_db(q8: int, db: int) -> int:
    return min((q8 * db_q8(db) + 128) // 256, db_q8(DB_MAX))


def m17_gain_q8(step: int = MIC_GAIN_UNITY_STEP, board_db: int = DM32_MIC_PCM_DB) -> int:
    """The Q8 gain the M17 encoder's limiter is set to on a DM-32UV at a mic gain step (0..10)."""
    step = min(max(step, 0), 10)
    return add_db(db_q8(board_db + (step - MIC_GAIN_UNITY_STEP) * 2), M17_VOICE_CODEC_DB)


def q8_db(q8: int) -> float:
    return 20 * math.log10(q8 / 256) if q8 > 0 else -math.inf


class Hpf1:
    """core/dsp/hpf1.h: one-pole high-pass, state y in Q4."""

    def __init__(self, x0: int = 0, k12: int | None = None):
        self.y = 0
        self.x1 = int(x0)
        self.k = hpf1_k12(120) if k12 is None else k12

    def block(self, x: np.ndarray) -> np.ndarray:
        y, k, x1 = self.y, self.k, self.x1
        out = np.empty(len(x), dtype=np.int16)
        for i, v in enumerate(x.tolist()):
            d = v - x1
            y = y - ((y * k + (4095 if y > 0 else 0)) >> 12) + d * 16 - ((d * k) >> 9)
            x1 = v
            o = (y + 8) >> 4
            out[i] = 32767 if o > 32767 else (-32768 if o < -32768 else o)
        self.y, self.x1 = y, x1
        return out


@dataclass
class MicLimit:
    """core/dsp/miclimit.h with a configurable ceiling (28000 upstream)."""
    set_q8: int
    ceiling: int = MICLIMIT_CEILING

    def __post_init__(self):
        self.gain_q8 = self.set_q8
        self.low_q8 = self.set_q8
        self.peak_in = 0
        self.peak_out = 0
        self.limited = 0

    def block(self, x: np.ndarray) -> np.ndarray:
        n = len(x)
        xs = x.tolist()
        peak = max((abs(v) for v in xs), default=0)
        self.peak_in = max(self.peak_in, min(peak, 0xFFFF))
        prev = self.gain_q8
        target = (prev * MICLIMIT_RELEASE_Q8) // 256
        if target <= prev:
            target = prev + 1
        target = min(target, self.set_q8)
        if peak > 0:
            target = min(target, (self.ceiling * 256) // peak)
        out = np.empty(n, dtype=np.int16)
        op = 0
        if target < prev or n == 0:
            for i, v in enumerate(xs):
                o = _cdiv(v * target, 256)
                op = max(op, abs(o))
                out[i] = o
        else:
            span = target - prev
            for i, v in enumerate(xs):
                g = prev + _cdiv(span * (i + 1), n)
                o = _cdiv(v * g, 256)
                op = max(op, abs(o))
                out[i] = o
        self.peak_out = max(self.peak_out, op)
        if target < self.set_q8:
            self.limited += 1
        self.low_q8 = min(self.low_q8, target)
        self.gain_q8 = target
        return out


def m17_tx_chain(raw: np.ndarray, set_q8: int, *, hpf: bool = True, ceiling: int = MICLIMIT_CEILING) -> tuple[np.ndarray, dict]:
    """The radio's M17 mic chain over whole 20 ms blocks (a partial last block is dropped, as the radio never has one)."""
    x = np.asarray(raw, dtype=np.int16)
    n = x.size // BLOCK * BLOCK
    out = np.zeros(n, dtype=np.int16)
    f = Hpf1(int(x[0]) if n else 0)
    lim = MicLimit(set_q8, ceiling)
    for i in range(0, n, BLOCK):
        b = f.block(x[i:i + BLOCK]) if hpf else x[i:i + BLOCK].copy()
        if set_q8 != MICLIMIT_UNITY:
            b = lim.block(b)
        out[i:i + BLOCK] = b
    return out, {"low_q8": lim.low_q8, "low_gain_db": round(q8_db(lim.low_q8), 2), "set_gain_db": round(q8_db(set_q8), 2),
                 "limited_blocks": lim.limited, "blocks": n // BLOCK, "peak_out": lim.peak_out}


# ------------------------------------------------------------------------------------------------ candidates
def gain_hard_clip(x: np.ndarray, set_q8: int) -> np.ndarray:
    """Gain then saturation at int16: what the encoder would get with no limiter at all (reference only)."""
    y = (np.asarray(x, dtype=np.int64) * set_q8) // 256
    return np.clip(y, -32768, 32767).astype(np.int16)


def soft_knee_table(knee: int = 16384, ceiling: int = 26000, n: int = 257) -> np.ndarray:
    """A 257-entry table of a static soft knee over |x| in [knee, 4 x full scale]: identity under the knee, a tanh
    curve to the ceiling above it. Integer output; a firmware version would be the same table in flash (514 B)."""
    span = ceiling - knee
    xs = knee + (np.arange(n) / (n - 1)) * (4 * 32768 - knee)
    ys = knee + span * np.tanh((xs - knee) / span)
    return np.round(ys).astype(np.int32)


_KNEE_CACHE: dict = {}


def soft_knee(x: np.ndarray, knee: int = 16384, ceiling: int = 26000) -> np.ndarray:
    """Per-sample soft limiter on int32 samples (may be over full scale after a gain): zero latency, no state."""
    key = (knee, ceiling)
    if key not in _KNEE_CACHE:
        _KNEE_CACHE[key] = soft_knee_table(knee, ceiling)
    tab = _KNEE_CACHE[key]
    v = np.asarray(x, dtype=np.int64)
    a = np.abs(v)
    over = a > knee
    pos = (a[over] - knee) * (tab.size - 1) / (4 * 32768 - knee)
    i = np.minimum(pos.astype(np.int64), tab.size - 2)
    fr = pos - i
    y = a.astype(np.float64)
    y[over] = tab[i] + (tab[i + 1] - tab[i]) * fr
    out = np.sign(v) * np.minimum(np.round(y), ceiling if np.any(over) else 32767)
    out = np.where(over, out, v)
    return np.clip(out, -32768, 32767).astype(np.int16)


def lookahead_limit(x: np.ndarray, ceiling: int = 26000, look: int = 16, release_ms: float = 60.0) -> np.ndarray:
    """A sample-accurate look-ahead peak limiter (2 ms at 16 samples): the gain reaches its value before the peak, so
    nothing passes the ceiling; it adds `look` samples of delay."""
    v = np.asarray(x, dtype=np.float64)
    need = np.minimum(1.0, ceiling / np.maximum(np.abs(v), 1.0))
    # output j is input j - look; its gain is the smallest need over inputs j - look .. j, so the gain is already down
    # when the peak arrives and the peak itself is covered
    pad = np.concatenate([np.ones(look), need])
    win = np.lib.stride_tricks.sliding_window_view(pad, look + 1).min(axis=1)       # win[j]: inputs j-look..j
    rel = math.exp(-1.0 / (release_ms * 8.0))
    g = np.empty_like(win)
    cur = 1.0
    for i, w in enumerate(win.tolist()):
        cur = w if w < cur else min(w, 1 - (1 - cur) * rel)
        g[i] = cur
    delayed = np.concatenate([np.zeros(look), v])[: v.size]
    y = delayed * g[: v.size]
    return np.clip(np.round(y), -ceiling, ceiling).astype(np.int16)


@dataclass(frozen=True)
class Chain:
    id: str
    title: str
    title_he: str
    latency_samples: int = 0
    ops_per_sample: int = 0     # rough integer operations per sample (an estimate, not a measurement)
    state_bytes: int = 0        # RAM a firmware version would keep
    production: bool = False


CHAINS = [
    Chain("none", "No processing (raw mic to the codec)", "ללא עיבוד", 0, 0, 0),
    Chain("existing", "Existing radio chain: HPF 120 Hz + miclimit (ceiling 28000)",
          "השרשרת הקיימת: מסנן 120 הרץ + מגביל", 0, 14, 16, True),
    Chain("hpf_only", "Existing HPF only, gain without limiter, clipped at int16",
          "מסנן בלבד, הגבר ללא מגביל (קיטום)", 0, 8, 8),
    Chain("hard_clip", "Gain + hard clipping, no HPF (reference)", "הגבר + קיטום קשה (ייחוס)", 0, 3, 0),
    Chain("miclimit_24k", "HPF + miclimit with ceiling 24000 (-2.7 dBFS)", "מסנן + מגביל, תקרה 24000", 0, 14, 16),
    Chain("miclimit_20k", "HPF + miclimit with ceiling 20000 (-4.3 dBFS)", "מסנן + מגביל, תקרה 20000", 0, 14, 16),
    Chain("miclimit_16k", "HPF + miclimit with ceiling 16000 (-6.2 dBFS)", "מסנן + מגביל, תקרה 16000", 0, 14, 16),
    Chain("existing_soft", "Existing chain + soft knee (knee 16384, ceiling 26000)",
          "שרשרת קיימת + ברך רכה", 0, 20, 16),
    Chain("hpf_soft", "HPF + soft knee only (no miclimit)", "מסנן + ברך רכה בלבד", 0, 14, 8),
    Chain("hpf_lookahead", "HPF + 2 ms look-ahead limiter (ceiling 26000)", "מסנן + מגביל צופה 2ms", 16, 30, 80),
]
CHAIN_IDS = [c.id for c in CHAINS]


def apply_chain(chain: str, raw: np.ndarray, set_q8: int) -> tuple[np.ndarray, dict]:
    """Run one chain over int16 raw mic samples; returns the codec input (int16) and chain statistics."""
    x = np.asarray(raw, dtype=np.int16)
    n = x.size // BLOCK * BLOCK
    x = x[:n]
    info: dict = {}
    if chain == "none":
        y = x.copy()
    elif chain == "existing":
        y, info = m17_tx_chain(x, set_q8)
    elif chain == "miclimit_24k":
        y, info = m17_tx_chain(x, set_q8, ceiling=24000)
    elif chain == "miclimit_20k":
        y, info = m17_tx_chain(x, set_q8, ceiling=20000)
    elif chain == "miclimit_16k":
        y, info = m17_tx_chain(x, set_q8, ceiling=16000)
    elif chain == "hpf_only":
        h, _ = m17_tx_chain(x, MICLIMIT_UNITY)
        y = gain_hard_clip(h, set_q8)
    elif chain == "hard_clip":
        y = gain_hard_clip(x, set_q8)
    elif chain == "existing_soft":
        y, info = m17_tx_chain(x, set_q8)
        y = soft_knee(y)
    elif chain == "hpf_soft":
        h, _ = m17_tx_chain(x, MICLIMIT_UNITY)
        y = soft_knee(np.asarray(h, dtype=np.int64) * set_q8 // 256)
    elif chain == "hpf_lookahead":
        h, _ = m17_tx_chain(x, MICLIMIT_UNITY)
        y = lookahead_limit(np.asarray(h, dtype=np.int64) * set_q8 // 256)
    else:
        raise ValueError(f"unknown chain {chain!r}; choose one of {', '.join(CHAIN_IDS)}")
    return y.astype(np.int16), info


# ------------------------------------------------------------------------------------------------ synthetic raw mic
RAW_LEVELS = {"quiet": -68.0, "normal": -58.0, "loud": -48.0, "shout": -42.0}   # active speech RMS, dBFS, before gain
RAW_DC = 2750                 # boards/dm32/radio_dm32.c: "the standing offset (about 2750)"
RAW_FLOOR_DB = -84.0


def active_rms(x: np.ndarray) -> float:
    fr = np.asarray(x, dtype=np.float64)[: x.size // BLOCK * BLOCK].reshape(-1, BLOCK)
    e = np.sqrt(np.mean(fr ** 2, axis=1))
    act = e[e > np.median(e)]
    return float(np.sqrt(np.mean(act ** 2))) if act.size else 0.0


def synthetic_raw_mic(clean: np.ndarray, level_db: float, seed: int = 1, dc: int = RAW_DC,
                      floor_db: float = RAW_FLOOR_DB) -> np.ndarray:
    """A SYNTHETIC DM-32UV-like raw mic (int16): speech at an active level, the standing DC offset, a white floor.
    Pass clean = zeros for the silence case (only the offset and the floor remain)."""
    clean = np.asarray(clean, dtype=np.float64)
    r = active_rms(clean)
    g = 10 ** (level_db / 20) / r if r > 1e-12 else 0.0
    rng = np.random.default_rng(seed)
    x = clean * g * 32768 + dc + rng.standard_normal(clean.size) * (10 ** (floor_db / 20) * 32768)
    return np.clip(np.round(x), -32768, 32767).astype(np.int16)
