#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""The one consolidated FP2.1 evaluation (HOST; DM32 transmit chain SIMULATED; no radio involved).

For each of the 16 clips (fetch_corpus.py): every condition is rendered at 8 kHz, then
  * STOI and ESTOI against the clean source (pystoi), after envelope alignment;
  * word and character error rate of a speech recogniser (Whisper large-v3-turbo, language given) against the
    FLEURS transcript: a machine listener, NOT a person, but it fails when words get lost;
  * full-scale samples of the decoder output.
Outputs: results/metrics.json, results/tables.md and the blind listening set listening/.
  python research/fp21-audio-quality/evaluate.py [--no-asr] [--listen-only]"""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import re
import sys
import time
import unicodedata
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tools" / "audio-lab"))
from fp21 import FS, c2bits, enhance, page, vocoders  # noqa: E402
from fp21.cli import align, f, i16, load_audio, simulate_tx  # noqa: E402

WORK = HERE / "_work"
SNR_DB = 10.0
LISTEN_CLIPS = 2            # per language
# The committed blind set: the conditions a listener has to judge
LISTEN = ["source", "current", "float_encoder", "post_eq_warm", "post_rnnoise", "codec2_1600", "mbe_2400",
          "imbe_4400"]


def render(x: np.ndarray, noisy: np.ndarray) -> dict[str, np.ndarray]:
    """x: the clean 8 kHz source. noisy: the same with babble at the microphone."""
    pcm = simulate_tx(x)
    n = pcm.size
    fx = vocoders.c2_encode(pcm, 3200, "fx")
    ref = vocoders.c2_encode(pcm, 3200, "ref")
    cur = f(vocoders.c2_decode(fx, 3200, "ref"))
    out = {"source": x[:n], "tx_no_codec": f(pcm), "current": cur,
           "float_encoder": f(vocoders.c2_decode(ref, 3200, "ref")),
           "dm32_to_dm32": f(vocoders.c2_decode(fx, 3200, "fx")),
           "pf_off": f(vocoders.c2_decode(fx, 3200, "ref", "off")),
           "pf_strong": f(vocoders.c2_decode(fx, 3200, "ref", "strong")),
           "codec2_1600": f(vocoders.c2_decode(vocoders.c2_encode(pcm, 1600, "fx"), 1600, "ref")),
           "codec2_1600_float": f(vocoders.c2_decode(vocoders.c2_encode(pcm, 1600, "ref"), 1600, "ref")),
           "mbe_2400": f(vocoders.mbe_roundtrip(pcm, 2400)),
           "imbe_4400": f(vocoders.mbe_roundtrip(pcm, 4400)),
           "opus_6k": f(vocoders.opus_roundtrip(pcm, 6000)[0]),
           "opus_12k": f(vocoders.opus_roundtrip(pcm, 12000)[0])}
    for name, (fn, _) in enhance.candidates().items():
        out["post_" + name] = fn(cur)
    for name in ("eq_presence", "rnnoise", "denoise"):        # before the encoder
        if name in enhance.candidates():
            y = i16(np.clip(enhance.CANDIDATES[name][0](f(pcm)), -1, 1))
            out["pre_" + name] = f(vocoders.c2_decode(vocoders.c2_encode(y, 3200, "fx"), 3200, "ref"))
    # babble at the microphone
    npcm = simulate_tx(noisy)
    ncur = f(vocoders.c2_decode(vocoders.c2_encode(npcm, 3200, "fx"), 3200, "ref"))
    out.update(noisy_current=ncur,
               noisy_float_encoder=f(vocoders.c2_decode(vocoders.c2_encode(npcm, 3200, "ref"), 3200, "ref")),
               noisy_mbe_2400=f(vocoders.mbe_roundtrip(npcm, 2400)))
    for name in ("rnnoise", "denoise"):
        if name in enhance.candidates():
            fn = enhance.CANDIDATES[name][0]
            out["noisy_post_" + name] = fn(ncur)
            y = i16(np.clip(fn(f(npcm)), -1, 1))
            out["noisy_pre_" + name] = f(vocoders.c2_decode(vocoders.c2_encode(y, 3200, "fx"), 3200, "ref"))
    ref_x = out["source"]
    return {k: (v if k == "source" else align(ref_x, v)) for k, v in out.items()}


def norm_text(s: str) -> str:
    s = "".join(c for c in unicodedata.normalize("NFKD", s.lower()) if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w\s]|_", " ", s).split())


def edits(a, b) -> int:
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[-1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


# level-only changes: the recogniser gets every version at one level, so these would repeat "current"
ASR_SKIP = {"post_normalize", "post_limiter"}


def asr_counts(model, x: np.ndarray, lang: str, text: str) -> dict:
    from audiolab.resample import resample
    y = resample(x * 10 ** (-24 / 20) / max(np.sqrt(np.mean(x ** 2)), 1e-6), FS, 16000).astype(np.float32)
    segs, _ = model.transcribe(np.clip(y, -1, 1), language=lang, beam_size=5, temperature=0.0,
                               condition_on_previous_text=False)
    hyp = norm_text(" ".join(s.text for s in segs))
    ref = norm_text(text)
    rc, hc = ref.replace(" ", ""), hyp.replace(" ", "")
    return {"we": edits(ref.split(), hyp.split()), "wn": len(ref.split()), "ce": edits(rc, hc), "cn": len(rc)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-asr", action="store_true")
    ap.add_argument("--listen-only", action="store_true")
    ap.add_argument("--threads", type=int, default=4)
    a = ap.parse_args()
    from pystoi import stoi
    clips = json.loads((HERE / "clips.json").read_text(encoding="utf-8"))
    audio = {c["id"]: load_audio(WORK / "corpus" / f"{c['id']}.wav") for c in clips}
    model = None
    if not (a.no_asr or a.listen_only):
        from faster_whisper import WhisperModel
        model = WhisperModel("large-v3-turbo", device="cpu", compute_type="int8", cpu_threads=a.threads,
                             download_root=str(WORK / "models"))
    rows, items = [], []
    pitch = {"he": [0, 0], "en": [0, 0]}
    t_start = time.time()
    cache_path = WORK / "asr_cache.jsonl"       # a long recogniser run can be interrupted and resumed
    cache = {}
    if cache_path.exists():
        for ln in cache_path.read_text(encoding="utf-8").splitlines():
            r = json.loads(ln)
            cache[r.pop("key")] = r
    for idx, c in enumerate(clips):
        x = audio[c["id"]]
        others = [audio[o["id"]] for o in clips if o["id"] != c["id"]]
        babble = sum(np.resize(np.roll(others[(idx + 2 * k) % len(others)], 7000 * k), x.size) for k in range(6))
        babble *= np.sqrt(np.mean(x ** 2) / np.mean(babble ** 2)) * 10 ** (-SNR_DB / 20)
        # two clips per language; where both genders exist, one of each
        same = [o for o in clips if o["lang"] == c["lang"]]
        females = [o for o in same if o["gender"] == "female"]
        males = [o for o in same if o["gender"] == "male"]
        pick = (females[:1] + males[:1]) if females else males[:LISTEN_CLIPS]
        listen = c in pick
        if a.listen_only and not listen:
            continue
        out = render(x, x + babble)
        if listen:
            items.append({"id": c["id"], "title": f"{c['lang'].upper()} {c['gender']} ({c['id']})", "text": c["text"],
                          "signals": {k: out[k] for k in LISTEN if k in out}})
        if a.listen_only:
            continue
        pcm = simulate_tx(x)
        e, n = c2bits.pitch_disagreement(vocoders.c2_encode(pcm, 3200, "fx"), vocoders.c2_encode(pcm, 3200, "ref"))
        pitch[c["lang"]][0] += int(e)
        pitch[c["lang"]][1] += n
        for name, y in out.items():
            row = {"clip": c["id"], "lang": c["lang"], "condition": name,
                   "full_scale": int(np.sum(np.abs(y) >= 32760 / 32768))}
            if name != "source":
                row["stoi"] = float(stoi(out["source"], y, FS))
                row["estoi"] = float(stoi(out["source"], y, FS, extended=True))
            if model is not None and name not in ASR_SKIP:
                key = f"{c['id']}|{name}|" + hashlib.sha256(i16(np.clip(y, -1, 1)).tobytes()).hexdigest()[:16]
                if key not in cache:
                    cache[key] = asr_counts(model, y, c["lang"], c["text"])
                    with cache_path.open("a", encoding="utf-8") as fh:
                        fh.write(json.dumps({"key": key} | cache[key]) + "\n")
                row.update(cache[key])
            rows.append(row)
        print(f"[{idx + 1}/{len(clips)}] {c['id']}  {time.time() - t_start:.0f} s", flush=True)
    if items:
        out_dir = HERE / "listening"
        import shutil
        shutil.rmtree(out_dir, ignore_errors=True)
        page.build(items, out_dir, "FP2.1 blind listening set", seed=21)
        (out_dir / "ATTRIBUTION.md").write_text(
            "Speech: Google FLEURS dev split (he_il, en_us), CC BY 4.0, https://huggingface.co/datasets/google/fleurs. "
            "Changed: resampled to 8 kHz, processed by the codecs and filters named in key.json, level matched.\n",
            encoding="utf-8")
    if a.listen_only:
        return 0
    (HERE / "results").mkdir(exist_ok=True)
    (HERE / "results" / "metrics.json").write_text(json.dumps(
        {"host": platform.machine(), "asr": None if model is None else "faster-whisper large-v3-turbo int8",
         "snr_db_noisy": SNR_DB, "gross_pitch_errors_fx_vs_float": pitch, "rows": rows}, ensure_ascii=False),
        encoding="utf-8")
    write_tables(rows, pitch)
    return 0


def write_tables(rows: list[dict], pitch: dict) -> None:
    names = list(dict.fromkeys(r["condition"] for r in rows))
    out = ["# FP2.1 evaluation tables", "",
           "Generated by `evaluate.py`. HOST, DM32 transmit chain SIMULATED. 8 Hebrew and 8 English clips (FLEURS dev).",
           "WER / CER: Whisper large-v3-turbo, pooled over the clips of a language (lower is better). It is a machine "
           "listener, not a person.", "",
           "| condition | STOI | ESTOI | WER he | CER he | WER en | CER en | full-scale samples |",
           "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for n in names:
        rs = [r for r in rows if r["condition"] == n]
        m = lambda k: f"{np.mean([r[k] for r in rs]):.3f}" if k in rs[0] else "-"  # noqa: E731
        cells = [n, m("stoi"), m("estoi")]
        for lang in ("he", "en"):
            sub = [r for r in rs if r["lang"] == lang and "we" in r]
            for e, t in (("we", "wn"), ("ce", "cn")):
                cells.append(f"{100 * sum(r[e] for r in sub) / sum(r[t] for r in sub):.1f} %" if sub else "-")
        cells.append(str(sum(r["full_scale"] for r in rs)))
        out.append("| " + " | ".join(cells) + " |")
    out += ["", "Gross pitch errors (more than 20 %) of the c2fx encoder against the float encoder on voiced frames: " +
            ", ".join(f"{k}: {e}/{n} ({100 * e / max(n, 1):.1f} %)" for k, (e, n) in pitch.items()) + "."]
    (HERE / "results" / "tables.md").write_text("\n".join(out) + "\n", encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
