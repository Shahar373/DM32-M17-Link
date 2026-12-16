#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Builds docs/development/ui-previews/phase22b/: the Phase 22B "Audio Test" screens at the radio's 240x320 size, in
English and Hebrew, and the listening examples.

Every figure on a screen comes from the diagnostic engine (the C module m17l_adiag.c through its host shim when it
is built, else the Python model) driven by a SYNTHETIC raw microphone through the radio's own mic chain (bit-exact
port of RadioFoundry's hpf1 + miclimit). Nothing is typed in by hand. The renderer uses RadioFoundry's bitmap fonts
(fetch them with tools/audio-lab/fetch_rf_reference.sh). HOST / SIMULATION: no radio, microphone or speaker is used.
"""
from __future__ import annotations

import html
import json
import os
import shutil
import sys
from pathlib import Path

import numpy as np

LAB = Path(__file__).resolve().parents[1]
ROOT = LAB.parents[1]
sys.path.insert(0, str(LAB))
os.environ["AUDIOLAB_NO_DEVICES"] = "1"
from audiolab import adiag, corpus, radioscreen, rfdsp  # noqa: E402
from audiolab.wavio import write_wav  # noqa: E402

OUT = ROOT / "docs" / "development" / "ui-previews" / "phase22b"
BLOCK = adiag.BLOCK
POOL_RADIO = 6144             # the pool the radio design targets (MEMORY_ANALYSIS.md: within 25 % of daily free RAM)
POOL_ORIGINAL = 8192          # smallest pool with >= 1 s of A-law original
POOL_COMPARE = 16384          # lean-profile style pool for the compare take
CTX_BYTES = 408               # sizeof(m17l_adiag_t) on ck803s (CSKY-BUILD, research/audio-lab/phase22b/results)


def voice(seconds: float, level: str = "normal", step: int = 5, chain: str = "existing", seed: int = 31,
          female: bool = False):
    """(raw, pcm): the synthetic raw mic and what the radio's chain hands to the encoder at a gain step."""
    clean = corpus.synth_speech(seconds, level_db=-20, f0=210 if female else 115, female=female, seed=seed)
    raw = rfdsp.synthetic_raw_mic(clean, rfdsp.RAW_LEVELS[level])
    pcm, _ = rfdsp.apply_chain(chain, raw, rfdsp.m17_gain_q8(step))
    return raw[: pcm.size], pcm


def silence(seconds: float, step: int = 5):
    raw = rfdsp.synthetic_raw_mic(np.zeros(int(seconds * 8000)), -200)
    pcm, _ = rfdsp.apply_chain("existing", raw, rfdsp.m17_gain_q8(step))
    return raw[: pcm.size], pcm


def feed(eng, raw, pcm, upto: int | None = None):
    n = min(raw.size, pcm.size) // BLOCK if upto is None else upto
    for i in range(n):
        if eng.mic_block(raw[i * BLOCK:(i + 1) * BLOCK], pcm[i * BLOCK:(i + 1) * BLOCK]) <= 0:
            break


def loudest_block_status(eng, raw, pcm, start: int, count: int):
    """Feed blocks and return the status right after the loudest block (what the screen shows at a voice peak)."""
    best, st = -10 ** 9, None
    for i in range(start, start + count):
        eng.mic_block(raw[i * BLOCK:(i + 1) * BLOCK], pcm[i * BLOCK:(i + 1) * BLOCK])
        s = eng.status()
        if s.peak_db10 > best:
            best, st = s.peak_db10, s
    return st


def process(eng):
    while eng.status().state == "PROCESSING":
        eng.process_step()


def play_until(eng, what: str, frac: float, want_warning: str | None = None):
    eng.play_start(what)
    st = eng.status()
    total = max(1, st.total)
    while True:
        r, _ = eng.play_block()
        st = eng.status()
        if r <= 0:
            break
        if st.pos >= frac * total and (want_warning is None or want_warning in st.warnings):
            return st
    return st


def scenarios(eng_name: str) -> list[dict]:
    """Every screen as (id, screen, status dict, kwargs, caption). Each builds a fresh engine."""
    out = []

    def add(sid, screen, st, caption, **kw):
        out.append({"id": sid, "screen": screen, "st": st.as_dict() if st is not None else {}, "kw": kw,
                    "caption": caption})

    def new(pool, codec_ok=True):
        e = adiag.make_engine(eng_name)
        e.init(pool, codec_ok)
        return e

    add("01_menu", "menu", None, "Audio Test menu (keypad: up/down, OK selects, Back exits). No transmit entry.")

    raw, pcm = voice(3)
    e = new(POOL_RADIO)
    e.monitor_start()
    st = loudest_block_status(e, raw, pcm, 0, 100)
    add("02_monitor", "monitor", st, "Test microphone: live level of the codec input (after the radio's HPF and "
        "limiter), normal voice at mic step 5. Nothing is stored and the speaker stays muted.")
    e.exit()

    raw, pcm = voice(3, chain="hard_clip", level="loud")
    e = new(POOL_RADIO)
    e.monitor_start()
    st = loudest_block_status(e, raw, pcm, 0, 100)
    add("03_monitor_clip", "monitor", st, "Clipping warning: SYNTHETIC hard-clipped input (gain without the "
        "limiter) to show the warning. The radio's own chain does not clip at the codec input.")
    e.exit()

    raw, pcm = voice(6)
    e = new(POOL_RADIO)
    e.record_start(0, "3200")
    feed(e, raw, pcm, 150)
    add("04_recording_3200", "recording", e.status(), "Recording for the Codec2 3200 test: the take is encoded "
        "live (the same work as transmit encoding) into the 6,144-byte pool; remaining time is computed from it.")
    feed(e, raw[150 * BLOCK:], pcm[150 * BLOCK:], 100)
    e.record_stop()
    process(e)
    add("05_ready_3200", "ready", e.status(), "Take ready (5 s, 3200): levels of the take, then playback.",
        plays=["3200"])
    st = play_until(e, "3200", 0.45)
    add("06_playing_3200", "playing", st, "Playback of the decoded Codec2 3200 take (fixed-point c2fx decoder, "
        "the receive path's decoder). The microphone is not in use during playback.")
    e.cancel()                                  # Back during playback returns to the take (PLAYING -> READY)
    add("13_levels", "levels", e.status(), "Audio levels of the last take.")
    e.exit()

    raw, pcm = voice(6, female=True, seed=32)
    e = new(POOL_RADIO)
    e.record_start(0, "1600")
    feed(e, raw, pcm, 200)
    add("07_recording_1600", "recording", e.status(), "Recording for the Codec2 1600 test (in-tree c2x1600, "
        "4 bytes per 20 ms).")
    e.record_stop()
    process(e)
    st = play_until(e, "1600", 0.3)
    add("08_playing_1600", "playing", st, "Playback of the decoded Codec2 1600 take.")
    e.exit()

    raw, pcm = voice(2)
    e = new(POOL_ORIGINAL)
    e.record_start(0, "original")
    feed(e, raw, pcm)
    e.record_stop()
    process(e)
    add("09_ready_original", "ready", e.status(), "Original playback: the take kept as 8-bit A-law (G.711), "
        "8,192-byte pool, 1 s maximum. Not available in the 6,144-byte radio pool.", plays=["original"])
    e.exit()

    raw, pcm = voice(2)
    e = new(POOL_COMPARE)
    e.record_start(0, "compare")
    feed(e, raw, pcm)
    e.record_stop()
    total = e.status().total
    while e.status().state == "PROCESSING" and e.status().pos < total * 0.6:
        e.process_step()
    add("10_processing", "processing", e.status(), "Compare take (16,384-byte pool, lean-profile style): the "
        "take is encoded with both codecs after recording.")
    process(e)
    add("11_ready_compare", "ready", e.status(), "Compare take ready: original, 3200 and 1600 of the same take.",
        plays=["original", "3200", "1600"], sel=1)
    e.exit()

    raw, pcm = voice(6, level="shout", seed=33)
    e = new(POOL_RADIO)
    e.record_start(0, "3200")
    feed(e, raw, pcm, 250)
    e.record_stop()
    process(e)
    st = play_until(e, "3200", 0.05, want_warning="output_clipping")
    add("12_playing_outclip", "playing", st, "Shouted voice through the existing chain (limiter ceiling 28000): "
        "the radio's 3200 decoder reaches full scale. This is the KI-22A-7 overshoot, measured, not drawn.")
    e.exit()

    raw, pcm = silence(3)
    e = new(POOL_RADIO)
    e.record_start(0, "3200")
    feed(e, raw, pcm)
    e.record_stop()
    process(e)
    add("14_ready_silence", "ready", e.status(), "Silence warning: only the mic's DC offset and floor were "
        "recorded.", plays=["3200"])
    e.exit()

    e = new(POOL_RADIO)
    e.record_start(0, "original")
    add("15_error_memory", "error", e.status(), "Memory unavailable: the original (A-law) test needs at least "
        "1 s of pool; 6,144 bytes hold 0.96 s.", detail="6,144 B < 8,000 B")
    e.exit()

    e = new(POOL_RADIO, codec_ok=False)
    e.record_start(0, "3200")
    add("16_error_codec", "error", e.status(), "Codec initialisation failure (codec memory not lent).")
    e.exit()

    raw, pcm = voice(1)
    e = new(POOL_RADIO)
    e.record_start(0, "3200")
    feed(e, raw, pcm, 10)
    e.record_stop()
    add("17_error_empty", "error", e.status(), "Empty recording: stopped after 0.2 s (minimum 0.3 s).")
    e.exit()

    e = new(POOL_RADIO)
    add("18_levels_empty", "levels", e.status(), "Audio levels before any take.")
    caps = {k: adiag.capacity_ms(POOL_RADIO, k) for k in ("original", "3200", "1600")}
    add("19_diagnostics", "diagnostics", e.status(), "Audio diagnostics: pool, context size (ck803s build), "
        "capacity per test computed by the engine, engine, cycles and last error.",
        diag={"pool": POOL_RADIO, "ctx": CTX_BYTES, "capacity_ms": caps, "engine": eng_name})
    e.exit()
    return out


def audio_examples(eng_name: str) -> list[dict]:
    """Before/after listening examples: existing chain vs the measured candidate (ceiling 16000), both codecs."""
    d = OUT / "audio"
    d.mkdir(parents=True, exist_ok=True)
    rows = []
    for level in ("normal", "shout"):
        for chain in ("existing", "miclimit_16k"):
            raw, pcm = voice(4, level=level, chain=chain)
            t = adiag.run_take(adiag.make_engine(eng_name), raw, pcm, pool_len=adiag.pool_for_ms(5000),
                               kind="compare")
            for what, y in t.outputs.items():
                if chain != "existing" and what == "original":
                    continue
                name = f"{level}_{chain}_{what}.wav"
                write_wav(d / name, y.astype(float) / 32768, 8000)
                a = np.abs(y.astype(np.int32))
                rows.append({"file": name, "raw_level": level, "chain": chain, "playback": what,
                             "engine": t.engine, "peak_dbfs": round(20 * np.log10(max(1, a.max()) / 32768), 2),
                             "full_scale_samples": int(np.sum(a >= 32767)),
                             "rms_dbfs": round(10 * np.log10(max(1e-12, np.mean((y / 32768.0) ** 2))), 2)})
    (d / "manifest.json").write_text(json.dumps({"label": "HOST / SYNTHETIC speech; codec output is genuine "
                                                 f"({t.engine} engine)", "files": rows}, indent=1) + "\n")
    return rows


def page(shots: list[dict], audio: list[dict], eng: str) -> str:
    h = html.escape
    cards = []
    for s in shots:
        cards.append(f"""<figure><figcaption><b>{h(s['id'])}</b> {h(s['caption'])}</figcaption>
<div class="pair"><img src="en/{s['id']}.png" width="240" height="320" alt="{h(s['id'])} English">
<img src="he/{s['id']}.png" width="240" height="320" alt="{h(s['id'])} Hebrew"></div></figure>""")
    arows = "\n".join(
        f"<tr><td>{h(a['raw_level'])}</td><td>{h(a['chain'])}</td><td>{h(a['playback'])}</td>"
        f"<td>{a['peak_dbfs']}</td><td>{a['full_scale_samples']}</td><td>{a['rms_dbfs']}</td>"
        f"<td><audio controls preload=\"none\" src=\"audio/{h(a['file'])}\"></audio></td></tr>" for a in audio)
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Phase 22B Audio Test screens</title>
<style>
body{{font-family:system-ui,sans-serif;margin:24px;background:#f4f4f4;color:#111;max-width:1100px}}
figure{{display:inline-block;margin:10px;vertical-align:top;width:500px;background:#fff;padding:8px;border:1px solid #ccc}}
.pair img{{margin:4px;image-rendering:pixelated;border:1px solid #999}}
figcaption{{font-size:13px;min-height:52px}}
table{{border-collapse:collapse;background:#fff}}td,th{{border:1px solid #bbb;padding:3px 8px;font-size:13px}}
.label{{background:#fff3c4;padding:8px;border:1px solid #d8b800}}
</style></head><body>
<h1>Phase 22B: local Audio Test (self-listen) screens</h1>
<p class="label"><b>HOST / SIMULATION.</b> 240&times;320 renders in English and Hebrew with RadioFoundry's bitmap
fonts. Every figure comes from the diagnostic engine (<code>{h(eng)}</code>) driven by a SYNTHETIC raw microphone
through a bit-exact port of the radio's mic chain. No radio, microphone, speaker or network was used. Not shown on
hardware.</p>
{''.join(cards)}
<h2>Blinded listening test</h2>
<p><a href="listening-test/index.html">Open the offline blinded A/B test</a> (Hebrew first; SYNTHETIC demo items).
Build one from your own Hebrew recordings with <code>tools/audio-lab/scripts/make_listening_test.py --in &lt;folder&gt;</code>
(see docs/phase22b/HEBREW_LISTENING_TEST.md). Nothing is uploaded.</p>
<h2>Listening examples (before / after)</h2>
<p>Same synthetic voice; <i>existing</i> = the radio's chain today (HPF + limiter ceiling 28000);
<i>miclimit_16k</i> = the measured candidate (ceiling 16000). Decoded by the radio's fixed-point decoders through
the diagnostic engine. Full-scale samples = decoder output at &plusmn;32767.</p>
<table><tr><th>voice</th><th>chain</th><th>playback</th><th>peak dBFS</th><th>full-scale samples</th>
<th>RMS dBFS</th><th>listen</th></tr>
{arows}</table>
</body></html>
"""


def main() -> int:
    try:
        radioscreen.fonts()
    except radioscreen.FontsUnavailable as exc:
        print(f"fonts unavailable: {exc}\nrun tools/audio-lab/fetch_rf_reference.sh first", file=sys.stderr)
        return 2
    eng = "native" if adiag.native_path() else "python"
    shots = scenarios(eng)
    for lang in ("en", "he"):
        d = OUT / lang
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True)
        for s in shots:
            (d / f"{s['id']}.png").write_bytes(radioscreen.render(s["screen"], lang, s["st"], **s["kw"]))
    audio = audio_examples(eng)
    (OUT / "screens.json").write_text(json.dumps({"label": "HOST / SIMULATION", "engine": eng, "screens": shots},
                                                 indent=1, default=str) + "\n")
    (OUT / "index.html").write_text(page(shots, audio, eng))
    print(f"wrote {len(shots)} screens x 2 languages and {len(audio)} audio examples to {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
