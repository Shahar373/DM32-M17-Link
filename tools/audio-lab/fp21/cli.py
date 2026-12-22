# SPDX-License-Identifier: MIT
"""python -m fp21 process FILES_OR_FOLDERS... : compare the FP2.1 candidates on your own recordings, offline.

  .c2                the gateway's copy of a received call: the exact bits the DM32 sent. Decoded with several
                     decoders and post filters, and analysed (silence frames, pitch jumps).
  .wav / .ogg        audio that already went through a codec (kind "received", the default): post-processing only.
  .wav --kind source a CLEAN microphone recording (phone, PC): the whole chain is simulated (DM32 mic filter and
                     gain, encoder, decoder), and STOI against your recording is computed.

Originals are opened read-only and checked (SHA-256) afterwards. Everything is written into a new output folder.
Nothing is sent anywhere."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np

from audiolab import rfdsp
from audiolab.resample import resample
from audiolab.wavio import read_wav

from . import FS, c2bits, enhance, page, vocoders

SUFFIXES = (".c2", ".wav", ".ogg")
MAX_SECONDS = 60


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def load_audio(p: Path) -> np.ndarray:
    """float 8 kHz mono."""
    if p.suffix.lower() == ".ogg":
        return vocoders.decode_any_audio(p).astype(np.float64) / 32768
    a = read_wav(p)
    x = a.samples if a.rate == FS else resample(a.samples, a.rate, FS)
    return np.asarray(x, np.float64)


def i16(x: np.ndarray) -> np.ndarray:
    return np.clip(np.round(x * 32768), -32768, 32767).astype(np.int16)


def f(x: np.ndarray) -> np.ndarray:
    return x.astype(np.float64) / 32768


def describe(x: np.ndarray) -> dict:
    a = np.abs(x)
    return {"seconds": round(x.size / FS, 2), "peak_dbfs": round(20 * np.log10(max(float(a.max()), 1e-9)), 1),
            "active_rms_dbfs": round(20 * np.log10(max(rfdsp.active_rms(x), 1e-9)), 1),
            "full_scale_samples": int(np.sum(a >= 32760 / 32768))}


def post_variants(x: np.ndarray, timing: dict) -> dict:
    out = {}
    for name, (fn, latency) in enhance.candidates().items():
        t0 = time.process_time()
        out["post_" + name] = fn(x)
        timing["post_" + name] = {"cpu_ms_per_audio_s": round((time.process_time() - t0) * 1000 / (x.size / FS), 2),
                                  "algorithmic_latency_ms": latency}
    return out


def align(ref: np.ndarray, y: np.ndarray, max_ms: int = 100) -> np.ndarray:
    """Shift y so its 1 ms energy envelope lines up with ref's (vocoders do not keep the waveform)."""
    def env(z):
        k = np.ones(64) / 64
        e = np.sqrt(np.convolve(z ** 2, k, mode="same"))
        return e - e.mean()
    n = min(ref.size, y.size)
    a, b = env(ref[:n]), env(y[:n])
    lags = range(0, max_ms * FS // 1000 + 1, 4)
    best = max(lags, key=lambda d: float(np.dot(a[: n - d], b[d:n])))
    return np.pad(y[best:], (0, max(0, ref.size - (y.size - best))))[: ref.size]


def simulate_tx(x: np.ndarray, raw_level_db: float = rfdsp.RAW_LEVELS["normal"], step: int = 5) -> np.ndarray:
    """A clean recording as the DM32 would hand it to its encoder: simulated raw mic (DC offset, floor), then the
    bit-exact port of the radio's 120 Hz high-pass, gain and limiter."""
    raw = rfdsp.synthetic_raw_mic(x, raw_level_db)
    pcm, _ = rfdsp.apply_chain("existing", raw, rfdsp.m17_gain_q8(step))
    return pcm


def process_c2(p: Path, timing: dict) -> tuple[dict, dict]:
    bits = p.read_bytes()[: MAX_SECONDS * 400]
    if len(bits) < 8 * 25:
        raise ValueError("shorter than 0.5 s")
    current = f(vocoders.c2_decode(bits, 3200, "ref"))
    signals = {"current_pi_decode": current,
               "decoder_no_postfilter": f(vocoders.c2_decode(bits, 3200, "ref", "off")),
               "decoder_strong_postfilter": f(vocoders.c2_decode(bits, 3200, "ref", "strong")),
               "decoder_fixed_point_dm32": f(vocoders.c2_decode(bits, 3200, "fx"))}
    signals.update(post_variants(current, timing))
    return signals, {"type": "codec2-3200 bits", "bitstream": c2bits.analyse(bits)}


def process_received(p: Path, timing: dict) -> tuple[dict, dict]:
    x = load_audio(p)[: MAX_SECONDS * FS]
    signals = {"as_received": x}
    signals.update(post_variants(x, timing))
    return signals, {"type": "audio that already went through a codec",
                     "note": "no clean reference: no intelligibility figure can be computed for it"}


def process_source(p: Path, timing: dict) -> tuple[dict, dict]:
    x = load_audio(p)[: MAX_SECONDS * FS]
    pcm = simulate_tx(x)
    fx = vocoders.c2_encode(pcm, 3200, "fx")
    ref = vocoders.c2_encode(pcm, 3200, "ref")
    current = f(vocoders.c2_decode(fx, 3200, "ref"))
    signals = {"source": x[: pcm.size], "current_dm32_to_pi": current,
               "float_encoder_to_pi": f(vocoders.c2_decode(ref, 3200, "ref")),
               "codec2_1600": f(vocoders.c2_decode(vocoders.c2_encode(pcm, 1600, "fx"), 1600, "ref")),
               "mbe_2400": f(vocoders.mbe_roundtrip(pcm, 2400)),
               "imbe_4400_needs_new_mode": f(vocoders.mbe_roundtrip(pcm, 4400))}
    if vocoders.ffmpeg_available():
        signals["opus_6k_file"] = f(vocoders.opus_roundtrip(pcm, 6000)[0])
    signals.update(post_variants(current, timing))
    signals = {k: (v if k == "source" else align(x[: pcm.size], v)) for k, v in signals.items()}
    info = {"type": "clean source, DM32 transmit chain simulated", "bitstream": c2bits.analyse(fx)}
    err, n = c2bits.pitch_disagreement(fx, ref)
    info["gross_pitch_errors_vs_float_encoder"] = {"frames": err, "voiced_frames": n}
    try:
        from pystoi import stoi
        info["stoi_vs_source"] = {k: round(float(stoi(x[: pcm.size], v, FS)), 3)
                                  for k, v in signals.items() if k != "source"}
    except ImportError:
        info["stoi_vs_source"] = "pystoi not installed"
    return signals, info


def collect(paths: list[str]) -> list[Path]:
    out = []
    for s in paths:
        p = Path(s).expanduser()
        if p.is_dir():
            out += sorted(q for q in p.iterdir() if q.suffix.lower() in SUFFIXES and q.is_file())
        elif p.is_file() and p.suffix.lower() in SUFFIXES:
            out.append(p)
        else:
            raise SystemExit(f"not a .c2/.wav/.ogg file or a folder: {s}")
    return out


def process(files: list[Path], out: Path, kind: str, seed: int | None = None) -> dict:
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"{out} is not empty; choose a new folder (nothing is overwritten)")
    out.mkdir(parents=True, exist_ok=True)
    report, items = {"kind": kind, "files": []}, []
    for i, p in enumerate(files):
        before, timing = sha(p), {}
        try:
            if p.suffix.lower() == ".c2":
                signals, info = process_c2(p, timing)
            elif kind == "source":
                signals, info = process_source(p, timing)
            else:
                signals, info = process_received(p, timing)
        except (ValueError, OSError, RuntimeError) as e:
            report["files"].append({"file": p.name, "error": str(e)})
            print(f"{p.name}: skipped: {e}", file=sys.stderr)
            continue
        assert sha(p) == before, f"{p} changed while it was read"
        info.update(file=p.name, sha256=before, timing_this_computer=timing,
                    levels={k: describe(v) for k, v in signals.items()})
        report["files"].append(info)
        items.append({"id": f"r{i + 1:02d}", "title": f"Recording {i + 1}: {p.name}", "signals": signals})
        print(f"{p.name}: {len(signals)} versions")
    if items:
        page.build(items, out, "FP2.1 blind comparison (your recordings)", seed)
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="fp21", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("process")
    p.add_argument("inputs", nargs="+")
    p.add_argument("--kind", choices=["received", "source"], default="received", help="what the .wav files are")
    p.add_argument("--out", type=Path, help="new output folder (default ./fp21-results/<time>)")
    p.add_argument("--seed", type=int)
    a = ap.parse_args(argv)
    files = collect(a.inputs)
    if not files:
        print("no .c2, .wav or .ogg files found", file=sys.stderr)
        return 2
    out = a.out or Path("fp21-results") / time.strftime("%Y%m%d-%H%M%S")
    r = process(files, out, a.kind, a.seed)
    ok = sum("error" not in x for x in r["files"])
    print(f"\n{ok} of {len(files)} recordings processed.\nListen: {out / 'index.html'}\nNumbers: {out / 'report.json'}")
    return 0 if ok else 1
