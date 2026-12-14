# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Builds docs/development/ui-previews/phase12-4/index.html (offline, no scripts, no external files) and
manifest.json from the screenshots already in that folder. Every image is a grab of running software fed
simulated data: uiSim (the radio UI compiled for the host, 240x320) and Studio (offscreen Qt, SYNTHETIC IQ).

  python tools/ui_previews/phase12_4_gallery.py
"""
import hashlib
import html
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
G = ROOT / "docs/development/ui-previews/phase12-4"

SOURCES = {
    "radio/before_": "uiSim built from the 5be7a85 sources (before Phase 12.2), same send sequence, m17apps:refuse",
    "radio/": "uiSim from the Phase 12.2 tree, tests/host target run-m17l-reasons (each image passed its expect: checks)",
    "studio/before_": "Studio SDR monitor before Phase 12.4, tools/ui_previews/phase12_4_studio.py, SYNTHETIC dataset IQ",
    "studio/after_": "Studio SDR monitor after Phase 12.4, tools/ui_previews/phase12_4_studio.py, SYNTHETIC dataset IQ",
    "telegram/": "output of: python -m m17link_sdr telegram-preview (SYNTHETIC fixtures, nothing sent)",
}


def source_of(rel: str) -> str:
    for k in sorted(SOURCES, key=len, reverse=True):
        if rel.startswith(k):
            return SOURCES[k]
    return ""


def main() -> int:
    files = sorted(p for p in G.rglob("*") if p.is_file() and p.suffix in (".png", ".txt"))
    man = {"label": "SIMULATION (no hardware, no RF, no Telegram)", "files": []}
    for p in files:
        rel = p.relative_to(G).as_posix()
        man["files"].append({"file": rel, "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
                             "source": source_of(rel)})
    (G / "manifest.json").write_text(json.dumps(man, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

    def figs(prefix, filt=lambda r: True):
        out = []
        for f in man["files"]:
            r = f["file"]
            if r.startswith(prefix) and r.endswith(".png") and filt(r):
                out.append(f'<figure><img src="{html.escape(r)}" alt="{html.escape(r)}">'
                           f'<figcaption>{html.escape(r)}</figcaption></figure>')
        return "\n".join(out)

    pairs = [("before_en_refuse.png", "en_refuse_plain.png"), ("before_en_refuse.png", "en_refuse_inhibit.png"), ("before_he_refuse.png", "he_refuse_inhibit.png"), ("before_he_refuse.png", "he_refuse_not_now.png"),
             ("before_en_detail_failed.png", "en_detail_busy.png"),
             ("before_he_detail_failed.png", "he_detail_busy.png"),
             ("before_en_detail_broadcast.png", "en_detail_broadcast.png"),
             ("before_he_detail_broadcast.png", "he_detail_broadcast.png"),
             ("before_en_sent_list_failed.png", "en_sent_list_busy.png")]
    ba = "\n".join(f'<div class="pair"><figure><img src="radio/{a}"><figcaption>before: {a}</figcaption></figure>'
                   f'<figure><img src="radio/{b}"><figcaption>after: {b}</figcaption></figure></div>' for a, b in pairs)
    tg = "\n".join(f"<h3>{n}</h3><pre>{html.escape((G / 'telegram' / f'{n}.txt').read_text('utf-8'))}</pre>"
                   for n in ("compact", "detailed"))
    doc = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Phase 12.4 UI previews (simulation)</title>
<style>body{{font-family:sans-serif;margin:16px;background:#f4f5f7}}figure{{display:inline-block;margin:6px;
vertical-align:top;background:#fff;padding:4px}}img{{max-width:100%;image-rendering:pixelated}}
.radio img{{width:240px}}.pair{{display:inline-block;border:1px solid #bbb;margin:6px}}
figcaption{{font-size:11px;color:#444}}pre{{background:#fff;padding:8px;white-space:pre-wrap}}
.warn{{background:#fff3cd;padding:8px}}</style></head><body>
<h1>Phase 12.4 UI previews</h1>
<p class="warn">Every image is a screenshot of running software fed simulated data: the radio UI compiled for the
host (uiSim, 240x320) and M17Link Studio (offscreen Qt, SYNTHETIC IQ). None is a photo of a radio, none is a
physical RF capture, and nothing here was hardware-verified. manifest.json lists each file, its SHA-256 and how it
was made.</p>
<h2>Messenger send results: before and after (Phase 12.2)</h2>
<p>Before, every refusal read the same. After, the screen names the reason the simulated radio gave: a plain refusal, TX inhibited, or channel busy. Where the after image uses another reason than the before image, its file name says which. The old Hebrew refusal toast was cut at two lines; the after images show the shorter hint that fits.</p><div class="radio">{ba}</div>
<h2>All reason screens, English</h2><div class="radio">{figs("radio/en_")}</div>
<h2>All reason screens, Hebrew</h2><div class="radio">{figs("radio/he_")}</div>
<h2>Studio SDR monitor: before</h2>{figs("studio/before_")}
<h2>Studio SDR monitor: after (candidates apart from validated, session summary)</h2>{figs("studio/after_")}
<h2>Telegram formats (preview only, nothing sent)</h2>{tg}
</body></html>
"""
    (G / "index.html").write_text(doc, encoding="utf-8")
    print(f"{len(man['files'])} files, index.html and manifest.json written")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
