#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Builds docs/development/ui-previews/phase22a/: genuine screenshots of the running lab (headless Chromium via
Playwright for Node) and listening examples produced by the lab's own codec pipeline from the synthetic demo voice.
Never uses a real microphone or speaker."""
from __future__ import annotations

import html
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

LAB = Path(__file__).resolve().parents[1]
ROOT = LAB.parents[1]
sys.path.insert(0, str(LAB))
os.environ["AUDIOLAB_NO_DEVICES"] = "1"
os.environ["AUDIOLAB_NO_GUI"] = "1"
from audiolab import corpus, pipeline  # noqa: E402
from audiolab.resample import resample  # noqa: E402
from audiolab.server import make_server  # noqa: E402
from audiolab.wavio import Audio, write_wav  # noqa: E402

OUT = ROOT / "docs" / "development" / "ui-previews" / "phase22a"


def audio_examples() -> list[dict]:
    d = OUT / "audio"
    d.mkdir(parents=True, exist_ok=True)
    x = corpus.generate("demo_male")
    ex = []
    for backend, suffix in (("reference", ""), ("radio-fx", "_radio_fixed_point")):
        an = pipeline.analyze(Audio(samples=x, rate=8000, name="demo_male.wav"), backend=backend, ui=False)
        if not suffix:
            write_wav(d / "original.wav", an.tracks["original"].samples, 8000)
            ex.append({"file": "original.wav", "what": "Original (synthetic demo voice, 8 kHz)",
                       "he": "מקור (קול הדגמה סינתטי, 8 kHz)"})
        for m in (3200, 1600):
            f = f"codec2_{m}{suffix}.wav"
            write_wav(d / f, an.tracks[f"c{m}"].samples, 8000)
            lab = an.report["tracks"][f"c{m}"]["codec"]["label"]
            ex.append({"file": f, "what": lab, "he": f"Codec 2 {m} – " + ("מימוש נקודה קבועה של מכשיר הקשר"
                                                                          if suffix else "מימוש ייחוס")})
    return ex


def main():
    node = shutil.which("node")
    env = dict(os.environ)
    env["NODE_PATH"] = subprocess.run(["npm", "root", "-g"], capture_output=True, text=True).stdout.strip()
    OUT.mkdir(parents=True, exist_ok=True)
    ex = audio_examples()
    with tempfile.TemporaryDirectory() as td:
        stereo = resample(corpus.generate("female"), 8000, 44100)
        import numpy as np
        wav = Path(td) / "הקלטה לדוגמה.wav"
        from audiolab.wavio import to_int16
        import struct
        pcm = np.repeat(to_int16(stereo)[:, None], 2, axis=1).tobytes()
        wav.write_bytes(b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVEfmt " +
                        struct.pack("<IHHIIHH", 16, 1, 2, 44100, 44100 * 4, 4, 16) + b"data" +
                        struct.pack("<I", len(pcm)) + pcm)
        bad = Path(td) / "not really a wav.wav"
        bad.write_bytes(b"ID3\x03\x00\x00\x00" + b"\x00" * 200)
        s = make_server(0, Path(td) / "results")
        threading.Thread(target=s.serve_forever, daemon=True).start()
        try:
            r = subprocess.run([node, str(LAB / "scripts" / "capture_gallery.js"),
                                f"http://127.0.0.1:{s.server_address[1]}/", str(OUT), str(wav), str(bad)],
                               env=env, capture_output=True, text=True, timeout=600)
            if r.returncode:
                raise SystemExit(r.stderr)
            shots = json.loads(r.stdout.strip().splitlines()[-1])
        finally:
            s.shutdown()
            s.server_close()
    figs = "".join(
        f'<figure><a href="{html.escape(s["file"])}"><img src="{html.escape(s["file"])}" loading="lazy" '
        f'alt="{html.escape(s["caption"])}"></a><figcaption>{html.escape(s["caption"])}<br>'
        f'<span dir="rtl" lang="he">{html.escape(s["captionHe"])}</span></figcaption></figure>' for s in shots)
    auds = "".join(f'<tr><td>{html.escape(e["what"])}<br><span dir="rtl" lang="he">{html.escape(e["he"])}</span></td>'
                   f'<td><audio controls preload="none" src="audio/{e["file"]}"></audio></td>'
                   f'<td><a href="audio/{e["file"]}">{e["file"]}</a></td></tr>' for e in ex)
    page = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Phase 22A audio lab gallery</title>
<style>body{{background:#0d1117;color:#e6edf3;font:14px system-ui,"Segoe UI",sans-serif;margin:24px;max-width:1500px}}
h1{{font-size:20px}}.note{{color:#8b949e}}figure{{margin:0 0 28px}}img{{max-width:100%;border:1px solid #30363d;border-radius:6px}}
figcaption{{color:#c9d1d9;margin-top:6px}}table{{border-collapse:collapse}}td{{border-bottom:1px solid #30363d;padding:6px 10px}}
a{{color:#4fc3f7}}</style></head><body>
<h1>M17Link Phase 22A: offline audio lab — gallery</h1>
<p class="note">Genuine screenshots of the implemented application (tools/audio-lab), captured automatically in headless
Chromium by tools/audio-lab/scripts/make_gallery.py. Evidence: HOST. Inputs are synthetic (generated, no real voice);
the live-loopback shots use Chromium's synthetic fake capture device, not a microphone. Nothing here involves a radio or RF.</p>
<h2>Listening examples (actual codec output of the lab's pipeline)</h2>
<p class="note">Source: the synthetic demonstration voice <code>demo_male</code> (source-filter vowel synthesiser, MIT, no
recording of a person). Each file is the decoded output of the named Codec 2 implementation, aligned to the original.
Synthetic vowels are not words: record your own voice in the lab to hear speech.</p>
<table>{auds}</table>
<h2>Screens</h2>{figs}</body></html>"""
    (OUT / "index.html").write_text(page, encoding="utf-8")
    print(f"gallery: {len(shots)} screenshots, {len(ex)} audio files -> {OUT}")


if __name__ == "__main__":
    main()
