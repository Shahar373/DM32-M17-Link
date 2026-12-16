#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Phase 27A: the Preview 1 RC1 screen gallery (SIMULATION, SYNTHETIC data).

Every picture is the host simulator's own frame buffer (uiSimRC1, overlay 1500: the same UI sources as the
m17link-preview image, built for the PC), 240x320, English and Hebrew, dark and light. It writes:

  docs/phase27a/gallery/png/<lang>-<theme>-<screen>.png   the frames (2x, nearest neighbour)
  docs/phase27a/gallery/index.html                        an offline gallery with a language/theme/screen selector
  docs/phase27a/gallery/gallery.pdf                       the same frames, one page per language and theme
  docs/phase27a/gallery/NAVIGATION_MAP.md                 the key sequences that reach each screen

Not a photograph of a radio: colours and fonts on the radio's panel can differ. Nothing touches a radio.

    make -C firmware/_work/pr/tests/host uiSimRC1                      # after build_profiles.sh --prepare
    python tools/phase27a/make_gallery.py
"""
from __future__ import annotations

import argparse
import html
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parents[2]
TREE = pathlib.Path(os.environ.get("M17LINK_FW_TREE") or ROOT / "firmware/_work/pr")
HOST = TREE / "tests/host"
OUT = ROOT / "docs/phase27a/gallery"

AT = "ok 8 8"
DD = "ok 8 9"
# (id, English title, Hebrew title, keys from the home screen on an M17 channel, what to check on the radio)
SHOTS = [
    ("home", "Home (E.3)", "מסך הבית (E.3)", "", ""),
    ("m17", "M17 screen (Hub 8)", "מסך M17 (מרכז 8)", "ok 8", "ok 8"),
    ("m17-rows", "M17 screen: Audio Test and Device info rows", "מסך M17: שורות בדיקת שמע ומידע מכשיר",
     "ok 8 down down down down down down down", "ok 8, then Down 7 times"),
    ("atest", "Audio Test menu", "תפריט בדיקת שמע", AT, "ok 8 8"),
    ("atest-meter", "Audio Test: microphone level meter", "בדיקת שמע: מד עוצמת מיקרופון", f"{AT} ok wait:1200",
     "ok 8 8, OK"),
    ("atest-recording", "Audio Test: recording (Codec 2 3200)", "בדיקת שמע: הקלטה (Codec 2 3200)",
     f"{AT} down down ok wait:900", "ok 8 8, Down Down, OK"),
    ("atest-recorded", "Audio Test: recording ready", "בדיקת שמע: ההקלטה מוכנה",
     f"{AT} down down ok wait:2500 ok wait:600", "... OK to stop"),
    ("atest-playing", "Audio Test: playback", "בדיקת שמע: השמעה",
     f"{AT} down down ok wait:2500 ok wait:600 back down down ok wait:800", "Back, Down Down, OK"),
    ("atest-ptt", "Audio Test: stopped by the PTT", "בדיקת שמע: נעצרה בלחיצת PTT",
     f"{AT} down down ok wait:1500 pttdown wait:300 pttup wait:300", "PTT during a recording"),
    ("devinfo", "Device info", "מידע מכשיר", DD, "ok 8 9"),
    ("devinfo-more", "Device info, scrolled", "מידע מכשיר, גלילה", f"{DD} " + " ".join(["down"] * 12),
     "ok 8 9, Down 12 times"),
    ("chats", "Chats (Messenger V2)", "שיחות (Messenger V2)", "ok 8 1", "ok 8 1"),
]
LANGS = {"en": [], "he": ["UI_LANG=he", "UI_LANG_DEFAULT=he"]}
THEMES = ("dark", "light")


def build(lang: str, dest: pathlib.Path) -> pathlib.Path:
    r = subprocess.run(["make", "-s", "-B", "-C", str(HOST), *LANGS[lang], "uiSimRC1"], capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(r.stderr[-2000:])
    exe = dest / f"uiSimRC1_{lang}"
    shutil.copy(HOST / "uiSimRC1", exe)
    return exe


def shoot(exe: pathlib.Path, keys: str, theme: str, png: pathlib.Path) -> None:
    script = f"dlmode:m17 theme:{theme} wait:300 {keys} expect:m17a_sends=0 expect:m17l_armed=0".replace("  ", " ")
    r = subprocess.run([str(exe), "--geom", "240x320", "--map", "D", "--script", script, "--out", str(png)],
                       cwd=HOST, capture_output=True, text=True, timeout=300)
    if r.returncode != 0:
        raise SystemExit(f"{png.name}: {r.stdout[-500:]}{r.stderr[-500:]}")
    im = Image.open(png).convert("RGB")
    im.resize((im.width * 2, im.height * 2), Image.NEAREST).save(png, optimize=True)


def page_html(items: list[dict]) -> str:
    data = json.dumps(items, ensure_ascii=False)
    return f"""<!DOCTYPE html>
<html lang="he" dir="rtl"><head><meta charset="utf-8"><title>M17Link Preview 1 RC1 – גלריית מסכים</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
body{{font-family:system-ui,"Segoe UI",Arial,sans-serif;margin:0;background:#f4f5f7;color:#16181d}}
header{{padding:16px 20px;background:#16181d;color:#fff}} header p{{margin:4px 0 0;opacity:.8;font-size:14px}}
.bar{{display:flex;gap:16px;flex-wrap:wrap;padding:12px 20px;background:#fff;border-bottom:1px solid #ddd;align-items:center}}
label{{font-size:14px}} select{{font-size:15px;padding:4px}}
main{{display:grid;grid-template-columns:repeat(auto-fill,minmax(500px,1fr));gap:16px;padding:20px}}
figure{{margin:0;background:#fff;border:1px solid #ddd;border-radius:8px;padding:12px;text-align:center}}
figure img{{width:480px;max-width:100%;image-rendering:pixelated;border:1px solid #999}}
figcaption{{margin-top:8px;font-size:14px}} code{{direction:ltr;unicode-bidi:embed;background:#eef;padding:1px 4px}}
.note{{padding:0 20px 20px;font-size:13px;color:#555}}
</style></head><body>
<header><h1 style="margin:0;font-size:22px">M17Link Preview 1 RC1 – גלריית מסכים</h1>
<p>SIMULATION: תמונות ממסגרת התצוגה של הסימולטור (uiSimRC1), לא צילום של מכשיר. צבעים וגופנים במכשיר עשויים להיות שונים.</p></header>
<div class="bar">
<label>שפה <select id="lang"><option value="all">הכול</option><option value="en">English</option><option value="he">עברית</option></select></label>
<label>ערכת צבע <select id="theme"><option value="all">הכול</option><option value="dark">כהה</option><option value="light">בהירה</option></select></label>
<label>מסך <select id="screen"><option value="all">הכול</option></select></label>
</div>
<main id="g"></main>
<p class="note">מקשים מתחילים במסך הבית, על ערוץ M17. "ok 8 8" פירושו: OK (מרכז), 8 (M17), 8 (בדיקת שמע). ראו NAVIGATION_MAP.md.</p>
<script>
const items = {data};
const g = document.getElementById("g"), sel = id => document.getElementById(id);
const scr = sel("screen");
[...new Map(items.map(i => [i.id, i])).values()].forEach(i => {{
  const o = document.createElement("option"); o.value = i.id; o.textContent = i.he; scr.appendChild(o); }});
function draw() {{
  const L = sel("lang").value, T = sel("theme").value, S = scr.value;
  g.innerHTML = "";
  items.filter(i => (L == "all" || i.lang == L) && (T == "all" || i.theme == T) && (S == "all" || i.id == S))
    .forEach(i => {{
      const f = document.createElement("figure");
      const im = document.createElement("img"); im.src = i.png; im.alt = i.en; im.loading = "lazy";
      const c = document.createElement("figcaption");
      c.textContent = (i.lang == "he" ? i.he : i.en) + " · " + (i.lang == "he" ? "עברית" : "English") + " · " +
        (i.theme == "dark" ? "כהה" : "בהירה");
      if (i.keys) {{ const k = document.createElement("code"); k.textContent = i.keys; c.append(" · ", k); }}
      f.append(im, c); g.appendChild(f); }});
}}
["lang", "theme", "screen"].forEach(id => sel(id).addEventListener("change", draw)); draw();
</script></body></html>
"""


def nav_map() -> str:
    rows = ["# Preview 1 RC1: navigation map (SIMULATION)", "",
            "Every sequence starts on the home screen of an M17 channel. Keys: **OK** opens the Hub, digits pick a row "
            "by number, **Back** goes one screen back, **held Back** returns to the home from anywhere. Checked by "
            "`tests/preview/test_rc1_sim.py` and the gallery generator (`tools/phase27a/make_gallery.py`).", "",
            "| Screen | Keys from the home | Back | Simulator screen name |", "|---|---|---|---|",
            "| M17 screen | OK 8 | Back → home | `m17p-menu` |",
            "| Audio Test | OK 8 8 | Back → M17 screen (Back ×3 → home) | `m17a-atest` |",
            "| Level meter | OK 8 8, OK | OK stops; Back → Audio Test | `m17a-atest-run` |",
            "| Record, original | OK 8 8, Down, OK | OK stops; PTT stops and wipes | `m17a-atest-run` |",
            "| Record, Codec 2 3200 | OK 8 8, Down ×2, OK | as above | `m17a-atest-run` |",
            "| Record, Codec 2 1600 | OK 8 8, Down ×3, OK | as above | `m17a-atest-run` |",
            "| Play the recording | (after a recording) Back, Down ×2, OK | OK stops; Back | `m17a-atest-run` |",
            "| Statistics | OK 8 8, last rows | Back | `m17a-atest` |",
            "| Device info | OK 8 9 | Back → M17 screen | `m17d-info` |",
            "| Chats | OK 8 1 | Back | Messenger V2 |",
            "| M17 Apps & Link (no Audio Test row in Preview) | OK 8 7 | Back | `m17link` |", "",
            "Leaving the Audio Test in any way (Back, held Back, PTT, a received call) stops it and wipes the recording; "
            "nothing is transmitted by the test. The rows are listed only when the module is linked in the image.", ""]
    return "\n".join(rows)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--no-pdf", action="store_true")
    a = ap.parse_args()
    if not (HOST / "Makefile").is_file():
        raise SystemExit("prepare the RF tree first: firmware/scripts/build_profiles.sh --prepare")
    png_dir = OUT / "png"
    png_dir.mkdir(parents=True, exist_ok=True)
    items = []
    with tempfile.TemporaryDirectory() as td:
        sims = {lang: build(lang, pathlib.Path(td)) for lang in ("he", "en")}
        for lang in ("en", "he"):
            for theme in THEMES:
                for sid, en, he, keys, shown in SHOTS:
                    name = f"{lang}-{theme}-{sid}.png"
                    shoot(sims[lang], keys, theme, png_dir / name)
                    items.append({"id": sid, "en": en, "he": he, "lang": lang, "theme": theme, "png": f"png/{name}",
                                  "keys": shown})
    (OUT / "index.html").write_text(page_html(items), encoding="utf-8")
    (OUT / "NAVIGATION_MAP.md").write_text(nav_map(), encoding="utf-8")
    (OUT / "gallery.json").write_text(json.dumps({"evidence": "SIMULATION", "simulator": "uiSimRC1 (overlay 1500)",
                                                  "items": items}, ensure_ascii=False, indent=1) + "\n",
                                      encoding="utf-8")
    if not a.no_pdf:
        pages = []
        for lang in ("en", "he"):
            for theme in THEMES:
                shots = [Image.open(png_dir / f"{lang}-{theme}-{s[0]}.png").convert("RGB") for s in SHOTS]
                shots = [im.resize((im.width // 2, im.height // 2), Image.NEAREST) for im in shots]	# the 1x frames
                cols, w, h = 4, shots[0].width, shots[0].height
                rows = (len(shots) + cols - 1) // cols
                pg = Image.new("RGB", (cols * (w + 20) + 20, rows * (h + 20) + 20), "white")
                for i, im in enumerate(shots):
                    pg.paste(im, (20 + (i % cols) * (w + 20), 20 + (i // cols) * (h + 20)))
                pages.append(pg)
        pages[0].save(OUT / "gallery.pdf", save_all=True, append_images=pages[1:], resolution=96, quality=70)
    print(f"{len(items)} frames in {png_dir.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
