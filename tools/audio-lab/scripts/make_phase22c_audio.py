#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Phase 22C: synthetic Audio Test samples and the offline audio comparison page (HOST / SIMULATION, SYNTHETIC).

Each input is a synthetic voice (or silence) through the radio's microphone chain model. The output of each Audio
Test mode is what the radio's diagnostic engine (m17l_adiag.c, the native build when present) plays back. Nothing
is recorded from a microphone, nothing opens a device, nothing transmits.

Writes docs/development/ui-previews/phase22c/:
  audio/<input>_<mode>.wav     8 kHz 16-bit mono
  audio/results.json           per input and mode: capacity, levels, clipping, warnings
  AUDIO_COMPARISON.html        offline page (relative links to the WAV files, no network)

  python tools/audio-lab/scripts/make_phase22c_audio.py [--check]
--check: regenerate in memory and compare with the committed results.json (exit 1 on a difference).
"""
import html
import json
import sys
from pathlib import Path

LAB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LAB))

import numpy as np  # noqa: E402

from audiolab import adiag, atest_offline as ao, corpus, rfdsp  # noqa: E402

ROOT = LAB.parents[1]
OUT = ROOT / "docs" / "development" / "ui-previews" / "phase22c"
LAB_POOL = 65536            # long enough to keep every mode's whole input, so they can be compared by ear
SECONDS = 2.5
INPUTS = [  # id, title, (voice, level dBFS) or None for silence, note
    ("male_normal", "Male voice, normal level", ("male", -26.0), "The radio's default mic step."),
    ("female_normal", "Female voice, normal level", ("female", -26.0), ""),
    ("male_loud", "Male voice, loud", ("male", -12.0), "Driven into the limiter: watch the decoders' overshoot."),
    ("male_quiet", "Male voice, quiet", ("male", -46.0), ""),
    ("silence", "Silence", None, "Digital silence with the mic's DC offset: the 1600 start-up click stands alone."),
]


def source(spec):
    if spec is None:
        raw = np.full(int(SECONDS * 8000), 2750, dtype=np.int16)        # the DM32-like standing offset, no voice
        pcm, _ = rfdsp.m17_tx_chain(raw, rfdsp.m17_gain_q8())
        return raw[:pcm.size], pcm
    voice, level = spec
    return ao.source_synthetic(voice, SECONDS, level_db=level)


def build(write: bool):
    eng = "native" if adiag.native_path() is not None else "python"
    res = {"label": "HOST/SIMULATION, SYNTHETIC", "engine": eng, "lab_pool_bytes": LAB_POOL,
           "radio_pool_bytes": ao.RADIO_POOL,
           "radio_capacity_ms": {m[0]: adiag.capacity_ms(ao.RADIO_POOL, m[1]) for m in ao.MODES},
           "inputs": []}
    for iid, title, spec, note in INPUTS:
        raw, pcm = source(spec)
        rep = ao.reproduce(raw, pcm, OUT / "audio" if write else None, pool=LAB_POOL, engine=eng, name=iid)
        # the WAV file of the input as the codec sees it (after the radio's mic chain), for reference
        if write:
            from audiolab import wavio
            wavio.write_wav(OUT / "audio" / f"{iid}_input.wav", pcm.astype(np.float64) / 32768.0, 8000)
        res["inputs"].append({"id": iid, "title": title, "note": note, "report": rep})
    return res


def page(res):
    head = ["Mode", "Radio capacity (8 KB pool)"]
    cap = res["radio_capacity_ms"]
    rows = []
    for inp in res["inputs"]:
        cells = [f'<td><b>Input</b> (after the mic chain)<br><audio controls preload="none" '
                 f'src="audio/{inp["id"]}_input.wav"></audio></td>']
        for m in inp["report"]["modes"]:
            pk = "--" if m["out_peak_dbfs"] is None else f'{m["out_peak_dbfs"]:.1f}'
            clip = f'<span class="warn">{m["out_clipped_samples"]} clipped</span>' if m["out_clipped_samples"] \
                else "0 clipped"
            au = f'<audio controls preload="none" src="audio/{m["wav"]}"></audio>' if m["wav"] else "no output"
            cells.append(f'<td><b>{html.escape(m["title"])}</b><br>{au}<br>peak {pk} dBFS, {clip}</td>')
        rows.append(f'<h2>{html.escape(inp["title"])}</h2><p>{html.escape(inp["note"])}</p>'
                    f'<table><tr>{"".join(cells)}</tr></table>')
    caps = "".join(f"<tr><td>{html.escape(t)}</td><td>{cap[i] / 1000:.1f} s" +
                   (" (not available: less than 1 s)" if cap[i] == 0 else "") + "</td></tr>"
                   for i, _, _, _, t in ao.MODES)
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Phase 22C Audio Test, synthetic audio comparison</title>
<style>
body{{font-family:system-ui,sans-serif;margin:24px;max-width:1500px;color:#111}}
table{{border-collapse:collapse;margin-bottom:8px}} td,th{{border:1px solid #bbb;padding:6px;vertical-align:top;
font-size:13px}} audio{{width:210px}} .warn{{color:#a40}}
.banner{{background:#fff3cd;border:1px solid #d6b656;padding:10px;margin-bottom:20px}}
</style></head><body>
<h1>Phase 22C, Audio Test: what each mode plays back</h1>
<div class="banner"><b>HOST / SIMULATION, SYNTHETIC.</b> Synthetic voices through a bit-exact model of the radio's
microphone chain, then the radio's own diagnostic engine (<code>{html.escape(res["engine"])}</code> build of
<code>m17l_adiag.c</code>) for each mode. No microphone, no radio, nothing transmitted. The lab pool here is
{res["lab_pool_bytes"] // 1024} KB so every mode keeps the whole {SECONDS} s input; the radio's default pool is
{res["radio_pool_bytes"] // 1024} KB (table below). Regenerate with
<code>python tools/audio-lab/scripts/make_phase22c_audio.py</code>.</div>
<h2>Recording time on the radio (8 KB pool, CONFIG_M17LINK_AUDIO_TEST_POOL default)</h2>
<table><tr><th>{head[0]}</th><th>{head[1]}</th></tr>{caps}</table>
<p>Listen with headphones at a moderate volume. "Clipped" counts playback samples at full scale; with the radio's
limiter they come from the Codec 2 decoders overshooting (see docs/phase22c/LIMITER_STUDY.md), not from the
input.</p>
{''.join(rows)}
</body></html>
"""


def main():
    if "--check" in sys.argv:
        new = build(False)
        old = json.loads((OUT / "audio" / "results.json").read_text(encoding="utf-8"))
        strip = lambda r: json.dumps(r, sort_keys=True)  # noqa: E731
        if strip(new) != strip(old):
            print("results.json differs from the generator", file=sys.stderr)
            return 1
        print("phase 22C audio results match")
        return 0
    (OUT / "audio").mkdir(parents=True, exist_ok=True)
    for p in (OUT / "audio").glob("*.wav"):
        p.unlink()
    res = build(True)
    for p in (OUT / "audio").glob("*_report.json"):     # results.json holds them all
        p.unlink()
    (OUT / "audio" / "results.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    (OUT / "AUDIO_COMPARISON.html").write_text(page(res), encoding="utf-8")
    n = len(list((OUT / "audio").glob("*.wav")))
    print(f"{n} WAV files, results.json and AUDIO_COMPARISON.html -> {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
