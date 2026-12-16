#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Phase 22B.6: builds an offline, blinded listening test (works from file://, no server, no network).

Each item is played in five variants under random letters:
  original         the recording at 8 kHz (the reference)
  3200 / 1600      the recording placed at a raw-mic level, through the radio's EXISTING mic chain (HPF 120 Hz +
                   miclimit ceiling 28000, gain step 5), then the radio's fixed-point Codec 2 encoder and decoder
  processed_3200 / processed_1600
                   the same, through the Phase 22B CANDIDATE chain (HPF + miclimit ceiling 16000)
All variants are loudness-matched (active RMS -26 dBFS, peak-safe) so the listener judges quality, not level.

  python scripts/make_listening_test.py --demo                 # synthetic items (published in the repo gallery)
  python scripts/make_listening_test.py --in my_hebrew_wavs    # your own recordings -> listening-local/ (ignored)

Your recordings never leave this computer: the output folder is local, the page has no network code and the
ratings stay in the browser until you download them yourself.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import shutil
import sys
from pathlib import Path

import numpy as np

LAB = Path(__file__).resolve().parents[1]
ROOT = LAB.parents[1]
sys.path.insert(0, str(LAB))
os.environ["AUDIOLAB_NO_DEVICES"] = "1"
from audiolab import codecs, corpus, rfdsp  # noqa: E402
from audiolab.resample import resample  # noqa: E402
from audiolab.wavio import read_wav, write_wav  # noqa: E402

TEMPLATE = LAB / "listening_test"
DEMO_OUT = ROOT / "docs" / "development" / "ui-previews" / "phase22b" / "listening-test"
LOCAL_OUT = LAB / "listening-local"
VARIANTS = {"original": None, "3200": ("existing", 3200), "1600": ("existing", 1600),
            "processed_3200": ("miclimit_16k", 3200), "processed_1600": ("miclimit_16k", 1600)}
TARGET_DB = -26.0
MAX_SECONDS = 30


def loudness_match(y: np.ndarray, target_db: float = TARGET_DB) -> np.ndarray:
    r = rfdsp.active_rms(np.asarray(y, dtype=np.float64))
    if r <= 1e-9:
        return y
    g = 10 ** (target_db / 20) / r
    pk = float(np.max(np.abs(y))) or 1.0
    g = min(g, 0.97 / pk)                                     # never clip the WAV itself
    return y * g


def variants(x8k: np.ndarray, level: str = "normal", step: int = 5, backend: str = "radio-fx") -> dict:
    """x8k: float [-1, 1] at 8 kHz. Returns float signals per variant (before loudness matching)."""
    raw = rfdsp.synthetic_raw_mic(x8k, rfdsp.RAW_LEVELS[level])
    q8 = rfdsp.m17_gain_q8(step)
    out, stats = {"original": x8k[: raw.size // 160 * 160]}, {}
    for v, spec in VARIANTS.items():
        if spec is None:
            continue
        chain, mode = spec
        pcm, info = rfdsp.apply_chain(chain, raw, q8)
        run = codecs.run_codec(pcm.astype(np.float64) / 32768, mode, backend, align=True)
        y = np.asarray(run.decoded, dtype=np.float64)[: pcm.size]
        a = np.abs(np.asarray(run.raw_decoded, dtype=np.int32))
        stats[v] = {"chain": chain, "mode": mode, "backend": run.backend,
                    "decoder_full_scale_samples": int(np.sum(a >= 32767)),
                    "codec_input_peak_dbfs": round(20 * np.log10(max(1, int(np.max(np.abs(pcm.astype(np.int32)))))
                                                                 / 32768), 2)}
        out[v] = y
    return {"signals": out, "stats": stats}


def demo_items() -> list[tuple[str, np.ndarray, str]]:
    items = []
    for name, kw in (("synthetic_male", dict(f0=115, seed=31)), ("synthetic_female", dict(f0=210, female=True,
                                                                                            seed=32))):
        items.append((name, corpus.synth_speech(6, level_db=-20, **kw), "SYNTHETIC (not speech, not Hebrew)"))
    return items


def user_items(folder: Path) -> list[tuple[str, np.ndarray, str]]:
    items = []
    for p in sorted(folder.glob("*.wav")):
        a = read_wav(p)
        x = a.samples if a.rate == 8000 else resample(a.samples, a.rate, 8000)
        x = np.asarray(x, dtype=np.float64)[: MAX_SECONDS * 8000]
        if x.size < 8000:
            print(f"skip {p.name}: shorter than 1 s")
            continue
        items.append((p.stem, x, "HOST (your local recording)"))
    return items


def build(items, out: Path, level: str, step: int, seed: int | None) -> dict:
    if out.exists():
        shutil.rmtree(out)
    (out / "audio").mkdir(parents=True)
    for f in ("index.html", "test.js", "test.css"):
        shutil.copy2(TEMPLATE / f, out / f)
    rng = random.Random(seed)
    manifest = {"label": "", "level": level, "step": step, "target_db": TARGET_DB, "items": []}
    labels = set()
    backend = "radio-fx" if codecs.available_backends().get("radio-fx", {}).get("available") else "reference"
    for i, (name, x, label) in enumerate(items):
        labels.add(label)
        v = variants(x, level, step, backend)
        letters = list("ABCDE")
        rng.shuffle(letters)
        trial = {"id": f"t{i + 1:02d}", "title": name, "label": label, "clips": []}
        for (vname, y), letter in zip(v["signals"].items(), letters):
            # file names carry no variant name; the key is in the manifest (blinding is at the page, see the docs)
            fname = hashlib.sha256(f"{seed}-{name}-{vname}".encode()).hexdigest()[:12] + ".wav"
            write_wav(out / "audio" / fname, loudness_match(y), 8000)
            trial["clips"].append({"letter": letter, "file": f"audio/{fname}", "variant": vname,
                                   "stats": v["stats"].get(vname, {})})
        trial["clips"].sort(key=lambda c: c["letter"])
        manifest["items"].append(trial)
    manifest["label"] = " + ".join(sorted(labels))
    manifest["backend"] = backend
    (out / "manifest.js").write_text("window.LT_MANIFEST = " + json.dumps(manifest, ensure_ascii=False, indent=1)
                                     + ";\n", encoding="utf-8")
    return manifest


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--demo", action="store_true", help="synthetic items (no recordings needed)")
    g.add_argument("--in", dest="inp", type=Path, help="folder of your WAV recordings")
    p.add_argument("--out", type=Path)
    p.add_argument("--level", default=None, choices=list(rfdsp.RAW_LEVELS),
                   help="raw-mic speaking level (default: normal; shout for --demo, where the limiters differ)")
    p.add_argument("--step", type=int, default=5)
    p.add_argument("--seed", type=int, default=None, help="fixed shuffle (default: random)")
    a = p.parse_args(argv)
    items = demo_items() if a.demo else user_items(a.inp)
    if not items:
        print("no usable WAV files")
        return 2
    out = a.out or (DEMO_OUT if a.demo else LOCAL_OUT)
    level = a.level or ("shout" if a.demo else "normal")
    m = build(items, out, level, a.step, 22 if (a.demo and a.seed is None) else a.seed)
    print(f"wrote {len(m['items'])} trials x {len(VARIANTS)} variants to {out}\nopen {out / 'index.html'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
