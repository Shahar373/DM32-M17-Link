# SPDX-License-Identifier: MIT
"""Phase 22C: offline reproduction of the radio's Audio Test (HOST / SIMULATION).

Runs a recording, or a synthetic voice, through the same diagnostic engine the firmware links (m17l_adiag.c through
its host shim when it is built, else the Python model), once for each Audio Test mode, with the radio's recording
pool. It writes what the radio's speaker would play: a WAV per mode, plus a JSON report of the levels, warnings and
limits. Nothing here opens an audio device, a serial port or a network connection, and nothing transmits.

A WAV is treated as the microphone: it goes through a bit-exact port of the radio's microphone chain (gain step,
120 Hz high-pass filter, limiter) before the engine, as on the radio, unless chain="none".
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

from . import adiag, corpus, rfdsp, wavio

RADIO_POOL = 8192           # CONFIG_M17LINK_AUDIO_TEST_POOL default (bytes, RAM only, wiped on leave)
FS = 8000
# id, engine kind, what plays, play flags, title
MODES = [
    ("original_pcm16", "pcm16", "original", 0, "Original, 16-bit PCM"),
    ("original_alaw", "original", "original", 0, "Original, A-law 8-bit"),
    ("c3200", "3200", "3200", 0, "Codec 2 3200"),
    ("c1600", "1600", "1600", 0, "Codec 2 1600 (as received)"),
    ("c1600_fix", "1600", "1600", adiag.PF_NEUTRAL_FIRST, "Codec 2 1600, start-up click fix"),
]
VOICES = {
    "male": dict(f0=115.0, seed=31),
    "female": dict(f0=210.0, female=True, seed=32),
}


@dataclass
class ModeResult:
    mode: str
    title: str
    kind: str
    capacity_ms: int            # what this pool holds of this mode (0: the radio refuses, not enough memory)
    recorded_ms: int = 0
    truncated: bool = False     # the input was longer than the pool holds: the radio would stop here too
    err: str = "NONE"
    warnings: list[str] = field(default_factory=list)
    take_rms_dbfs: float | None = None
    take_peak_dbfs: float | None = None
    out_peak_dbfs: float | None = None
    out_clipped_samples: int = 0    # playback samples at full scale (|x| >= 32767): the decoder's output clipped
    out_samples: int = 0
    clipped_input_samples: int = 0
    wav: str = ""


def _db10(v):
    return None if v is None or v <= adiag.DB10_NONE else v / 10.0


def _dbfs(x: np.ndarray):
    if x.size == 0:
        return None
    p = int(np.max(np.abs(x.astype(np.int32))))
    return None if p == 0 else round(20 * np.log10(p / 32768.0), 1)


def source_from_wav(path: str | Path, chain: str = "radio", step: int = rfdsp.MIC_GAIN_UNITY_STEP):
    """(raw, pcm): the WAV at 8 kHz as the microphone, and the encoder's input the radio's chain makes of it."""
    from .resample import resample
    a = wavio.read_wav(path)
    x = resample(a.samples, a.rate, FS) if a.rate != FS else a.samples
    raw = wavio.to_int16(x)
    if chain == "none":
        return raw, raw.copy()
    pcm, _ = rfdsp.m17_tx_chain(raw, rfdsp.m17_gain_q8(step))
    return raw[:pcm.size], pcm


def source_synthetic(voice: str = "male", seconds: float = 3.0, level_db: float = -26.0, dc: int = 0):
    """A synthetic voice as the raw microphone, and the radio chain's output of it."""
    v = VOICES[voice]
    s = corpus.synth_speech(seconds, level_db=level_db, **v)
    raw = np.clip(np.round(s * 32768) + dc, -32768, 32767).astype(np.int16)
    pcm, _ = rfdsp.m17_tx_chain(raw, rfdsp.m17_gain_q8())
    return raw[:pcm.size], pcm


def run_mode(eng, raw: np.ndarray, pcm: np.ndarray, kind: str, what: str, flags: int, pool: int):
    """One take as the radio makes it: record until the input ends or the pool is full, then play it once."""
    eng.init(pool, True)
    rc = eng.record_start(0, kind)
    if rc < 0:
        st = eng.status()
        eng.exit()
        return st, None, np.zeros(0, np.int16)
    n = min(raw.size, pcm.size) // adiag.BLOCK
    for i in range(n):
        if eng.mic_block(raw[i * adiag.BLOCK:(i + 1) * adiag.BLOCK], pcm[i * adiag.BLOCK:(i + 1) * adiag.BLOCK]) <= 0:
            break
    if eng.status().state == "RECORDING":
        eng.record_stop()
    while eng.status().state == "PROCESSING":
        eng.process_step()
    rec = eng.status()
    out = []
    if rec.state == "READY" and eng.play_start(what, flags) == 0:
        while True:
            r, b = eng.play_block()
            if r <= 0:
                break
            out.append(np.asarray(b, dtype=np.int16))
    eng.exit()
    return rec, rec, (np.concatenate(out) if out else np.zeros(0, np.int16))


def reproduce(raw: np.ndarray, pcm: np.ndarray, out_dir: str | Path | None = None, *, pool: int = RADIO_POOL,
              engine: str = "auto", name: str = "take", modes=None) -> dict:
    eng = adiag.make_engine(engine)
    results = []
    for mid, kind, what, flags, title in MODES:
        if modes and mid not in modes:
            continue
        cap = adiag.capacity_ms(pool, kind)
        r = ModeResult(mode=mid, title=title, kind=kind, capacity_ms=cap)
        st, rec, out = run_mode(eng, raw, pcm, kind, what, flags, pool)
        r.err = st.err
        if rec is not None:
            r.recorded_ms = rec.rec_samples // 8
            r.truncated = rec.rec_samples < (min(raw.size, pcm.size) // adiag.BLOCK) * adiag.BLOCK
            r.warnings = list(rec.warnings) if isinstance(rec.warnings, (list, tuple)) else \
                ([str(rec.warnings)] if rec.warnings else [])
            r.take_rms_dbfs = _db10(rec.take_rms_db10)
            r.take_peak_dbfs = _db10(rec.take_peak_db10)
            r.clipped_input_samples = int(rec.clip_samples)
        r.out_samples = int(out.size)
        r.out_peak_dbfs = _dbfs(out)
        r.out_clipped_samples = int(np.count_nonzero(np.abs(out.astype(np.int32)) >= 32767))
        if out.size:
            r.wav = f"{name}_{mid}.wav"
            if out_dir is not None:
                wavio.write_wav(Path(out_dir) / r.wav, out.astype(np.float64) / 32768.0, FS)
        results.append(r)
    report = {"label": "HOST/SIMULATION", "engine": eng.engine, "pool_bytes": pool, "input_ms": int(pcm.size // 8),
              "name": name, "modes": [asdict(r) for r in results],
              "note": "What the radio's speaker would play, from the same engine code. Not measured on a radio."}
    if out_dir is not None:
        Path(out_dir).mkdir(parents=True, exist_ok=True)
        (Path(out_dir) / f"{name}_report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    return report


def summary(report: dict) -> str:
    lines = [f"{report['name']}: {report['input_ms'] / 1000:.1f} s input, pool {report['pool_bytes']} B, "
             f"engine {report['engine']} ({report['label']})"]
    for m in report["modes"]:
        if m["err"] == "NO_MEMORY" or (m["capacity_ms"] == 0 and m["recorded_ms"] == 0):
            lines.append(f"  {m['title']:<34} not available: the pool holds less than 1 s")
            continue
        cut = " (stopped at the pool's limit)" if m["truncated"] else ""
        warn = f" warnings: {', '.join(m['warnings'])}" if m["warnings"] else ""
        pk = "--" if m["out_peak_dbfs"] is None else f"{m['out_peak_dbfs']:.1f}"
        lines.append(f"  {m['title']:<34} {m['recorded_ms'] / 1000:4.1f} s of {m['capacity_ms'] / 1000:4.1f} s{cut}, "
                     f"output peak {pk} dBFS, {m['out_clipped_samples']} clipped{warn}")
    return "\n".join(lines)
