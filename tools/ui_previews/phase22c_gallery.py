#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Phase 22C gallery: the Audio Test screens drawn by the radio's own UI code in uiSim (SIMULATION, SYNTHETIC).

Every picture is 240x320 with the DM32 key map. The firmware UI is compiled for the host (tests/host of the
RadioFoundry tree with the overlays applied) with the Audio Test's simulator stand-in (tests/host/sim/m17l_atest_sim.c):
the "microphone" is a synthetic vowel, the audio task runs from the UI tick, nothing opens a device, and nothing is
transmitted or saved. Each shot carries expect: checks, so a screen that is not the one named fails the run.

Writes docs/development/ui-previews/phase22c/:
  png/<lang>_<theme>_<id>.png   native 240x320
  sheets/<lang>_<theme>.png     one contact sheet per language and theme
  manifest.json                 id, language, theme, title, script, fixture, build, sha256
  GALLERY.html                  offline gallery (images inline, no network)
  GALLERY.pdf                   every sheet

  tools/ui_previews/phase22c_gallery.py [RF_TREE]   default firmware/_work/pr (prepared with build_profiles --prepare)
"""
import base64
import hashlib
import html
import json
import os
import shlex
import shutil
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
RF = os.path.abspath(_ARGS[0]) if _ARGS else os.path.join(ROOT, "firmware", "_work", "pr")
HOST = os.path.join(RF, "tests", "host")
OUT = os.path.join(ROOT, "docs", "development", "ui-previews", "phase22c")
BIN = os.path.join(HOST, "out", "p22c")

HE = "UI_LANG=he UI_LANG_DEFAULT=he"
BUILDS = {  # name: (make target, variables)
    "l3_en": ("uiSimAtest", ""), "l3_he": ("uiSimAtest", HE),
    "l3s_en": ("uiSimAtest", "ATEST_POOL=4096"), "l3s_he": ("uiSimAtest", f"ATEST_POOL=4096 {HE}"),
    "l1_en": ("uiSimAtest1", ""), "l1_he": ("uiSimAtest1", HE),
}

N = "dlmode:m17 ok 6 0 down down down down ok"     # Tools > M17 Apps & Link > Audio Test (an M17 channel)
D2 = "down down"
# id, English title, Hebrew title, build, fixture (M17L_ATEST_SIM), script, note
STATES = [
    ("01_menu", "Audio Test menu", "תפריט בדיקת שמע", "l3", "", f"{N} wait:300 expect:screen=m17a-atest", ""),
    ("02_meter", "Microphone level", "עוצמת המיקרופון", "l3", "",
     f"{N} ok wait:1500 expect:screen=m17a-atest-run", "Synthetic vowel at about -20 dBFS."),
    ("03_meter_loud", "Microphone level, too loud", "עוצמה, חזקה מדי", "l3", "loud",
     f"{N} ok wait:1500 expect:screen=m17a-atest-run", "The synthetic voice is driven past full scale."),
    ("04_meter_quiet", "Microphone level, quiet", "עוצמה, שקטה", "l3", "quiet",
     f"{N} ok wait:1500 expect:screen=m17a-atest-run", "About -46 dBFS."),
    ("05_meter_silent", "Microphone level, silence", "עוצמה, שקט", "l3", "silent",
     f"{N} ok wait:1500 expect:screen=m17a-atest-run", "Digital silence: no level, never a guess."),
    ("06_rec_orig", "Recording, original (A-law)", "הקלטה, מקורית (A-law)", "l3", "",
     f"{N} down ok wait:700 expect:screen=m17a-atest-run", "8 KB pool: A-law, 1.0 s at most."),
    ("07_rec_3200", "Recording, Codec 2 3200", "הקלטה, Codec 2 3200", "l3", "",
     f"{N} {D2} ok wait:2700 expect:screen=m17a-atest-run", ""),
    ("08_rec_1600", "Recording, Codec 2 1600", "הקלטה, Codec 2 1600", "l3", "",
     f"{N} {D2} down ok wait:2700 expect:screen=m17a-atest-run", ""),
    ("09_recorded", "Recording complete", "ההקלטה הושלמה", "l3", "",
     f"{N} {D2} ok wait:2700 ok wait:600 expect:screen=m17a-atest-run", "OK stopped the recording at 2.6 s."),
    ("10_playing", "Playback", "השמעה", "l3", "",
     f"{N} {D2} ok wait:2700 ok wait:600 back down down ok wait:1100 expect:screen=m17a-atest-run",
     "Plays to the speaker only; the microphone route is off."),
    ("11_played", "Playback complete", "ההשמעה הסתיימה", "l3", "",
     f"{N} {D2} ok wait:2700 ok wait:600 back down down ok wait:3500 expect:screen=m17a-atest-run", ""),
    ("12_menu_take", "Menu with a recording", "תפריט עם הקלטה", "l3", "",
     f"{N} {D2} ok wait:2700 ok wait:600 back wait:300 expect:screen=m17a-atest", ""),
    ("13_stats", "Audio statistics", "סטטיסטיקת שמע", "l3", "",
     f"{N} {D2} ok wait:2700 ok wait:600 back down down ok wait:3500 back down ok wait:300 "
     "expect:screen=m17a-atest-stats", "After one recording and one playback."),
    ("14_no_memory", "Not enough memory", "אין די זיכרון", "l3s", "",
     f"{N} down ok wait:200 expect:screen=m17a-atest", "A 4 KB pool cannot hold 1 s of the original."),
    ("15_busy", "Audio path busy", "נתיב השמע תפוס", "l3", "busy",
     f"{N} ok wait:200 expect:screen=m17a-atest", "A call or another owner holds the audio path."),
    ("16_no_session", "Not on an M17 channel", "לא בערוץ M17", "l3", "",
     "ok 6 0 down down down down ok ok wait:200 expect:screen=m17a-atest", ""),
    ("17_preempted", "Stopped by PTT", "נעצר בגלל PTT", "l3", "",
     f"{N} {D2} ok wait:1500 pttdown wait:300 pttup wait:300 expect:screen=m17a-atest-run",
     "The simulator's PTT; no RF. The test gives the audio path back at once."),
    ("18_safe_exit", "Back after leaving (wiped)", "חזרה אחרי יציאה (נמחק)", "l3", "",
     f"{N} {D2} ok wait:2700 ok wait:600 back back wait:200 ok wait:300 expect:screen=m17a-atest "
     "expect:shows=No_recording", "Leaving the Audio Test wiped the recording."),
    ("19_no_mic", "No local microphone route", "אין נתיב מיקרופון מקומי", "l3", "nomic",
     f"{N} ok wait:1500 expect:screen=m17a-atest-run",
     "Without a microphone route the input is the built-in test signal, so the meter still works."),
    ("20_fix_on", "1600 start-up click fix on", "תיקון נקישה ב-1600 פעיל", "l3", "",
     f"{N} down down down down down down down down ok wait:200 expect:screen=m17a-atest", ""),
    ("21_level1", "Level 1 build (meter only)", "בנייה ברמה 1 (מד בלבד)", "l1", "",
     f"{N} wait:300 expect:screen=m17a-atest expect:hides=3200", "CONFIG_M17LINK_AUDIO_TEST=1"),
]


def run(cmd, cwd, env=None):
    r = subprocess.run(cmd, cwd=cwd, shell=True, capture_output=True, text=True, env=env)
    if r.returncode != 0:
        raise SystemExit(f"{cmd}: {r.stdout}{r.stderr}")
    return r.stdout


def build_all():
    os.makedirs(BIN, exist_ok=True)
    for name, (target, var) in BUILDS.items():
        run(f"make -s -B {target} {var}", HOST)
        shutil.move(os.path.join(HOST, target), os.path.join(BIN, name))


def sha(p):
    with open(p, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


SHOTS = []


def shot(sid, en, he, build, fixture, script, note, lang, theme):
    pid = f"{lang}_{theme}_{sid}"
    full = (f"theme:{theme} " if theme != "dark" else "") + script
    if lang == "he":    # the Hebrew build shows the Hebrew text (M17AT_VALUE_NO_REC)
        full = full.replace("expect:shows=No_recording", "expect:shows=אין_הקלטה")
    png = os.path.join(OUT, "png", pid + ".png")
    env = dict(os.environ)
    env.pop("M17L_ATEST_SIM", None)
    if fixture:
        env["M17L_ATEST_SIM"] = fixture
    run(f"{BIN}/{build}_{lang} --geom 240x320 --map D --scale 1 --script {shlex.quote(full)} --out {png}", HOST, env)
    target, var = BUILDS[f"{build}_{lang}"]
    SHOTS.append({"id": pid, "state": sid, "lang": lang, "theme": theme, "title_en": en, "title_he": he,
                  "fixture": fixture, "script": full, "note": note, "make": f"make {target} {var}".strip(),
                  "sha256": sha(png)})


def font(size):
    for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/dejavu/DejaVuSans.ttf"):
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def sheet(lang, theme):
    shots = [s for s in SHOTS if s["lang"] == lang and s["theme"] == theme]
    cols, cw, ch, pad = 6, 240, 320, 14
    rows = (len(shots) + cols - 1) // cols
    W, H = cols * (cw + pad) + pad, rows * (ch + 40 + pad) + 60
    im = Image.new("RGB", (W, H), (236, 236, 236))
    d = ImageDraw.Draw(im)
    d.text((pad, 14), f"Phase 22C Audio Test, {'Hebrew' if lang == 'he' else 'English'}, {theme} "
           "(SIMULATION: uiSim, synthetic audio)", fill=(20, 20, 20), font=font(22))
    for i, s in enumerate(shots):
        x, y = pad + (i % cols) * (cw + pad), 60 + (i // cols) * (ch + 40 + pad)
        im.paste(Image.open(os.path.join(OUT, "png", s["id"] + ".png")).convert("RGB"), (x, y + 34))
        d.text((x, y + 4), f"{s['state'][:2]} {s['title_en']}"[:34], fill=(20, 20, 20), font=font(15))
    p = os.path.join(OUT, "sheets", f"{lang}_{theme}.png")
    im.save(p)
    return p


def page():
    def img(p):
        with open(os.path.join(OUT, "png", p + ".png"), "rb") as f:
            return "data:image/png;base64," + base64.b64encode(f.read()).decode()
    rows = []
    for sid, en, he, _, fixture, _, note in STATES:
        cells = "".join(f'<figure><img src="{img(f"{lang}_{theme}_{sid}")}" alt="{html.escape(en)} {lang} {theme}">'
                        f"<figcaption>{lang.upper()} {theme}</figcaption></figure>"
                        for lang in ("en", "he") for theme in ("dark", "light"))
        fx = f" Fixture <code>M17L_ATEST_SIM={fixture}</code>." if fixture else ""
        rows.append(f'<section><h2>{sid[:2]}. {html.escape(en)} <span dir="rtl" lang="he">{html.escape(he)}</span>'
                    f'</h2><p>{html.escape(note)}{fx}</p><div class="row">{cells}</div></section>')
    doc = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Phase 22C Audio Test gallery</title>
<style>
body{{font-family:system-ui,sans-serif;margin:24px;background:#f4f4f4;color:#111}}
.row{{display:flex;gap:14px;flex-wrap:wrap}} figure{{margin:0;text-align:center}}
img{{width:240px;height:320px;image-rendering:pixelated;border:1px solid #888;background:#000}}
figcaption{{font-size:12px;color:#444}} section{{margin-bottom:28px}} h2{{font-size:18px}}
.banner{{background:#fff3cd;border:1px solid #d6b656;padding:10px;margin-bottom:20px}}
</style></head><body>
<h1>Phase 22C, on-device Audio Test: screens</h1>
<div class="banner"><b>SIMULATION.</b> Drawn by the radio's own UI code compiled for the host (uiSim, 240x320, DM32
key map) with a synthetic microphone. Nothing was recorded from a microphone, nothing was transmitted or saved, and
no radio was used. Reproduce with <code>tools/ui_previews/phase22c_gallery.py</code>; scripts and SHA-256 are in
<code>manifest.json</code>.</div>
{''.join(rows)}
</body></html>
"""
    with open(os.path.join(OUT, "GALLERY.html"), "w", encoding="utf-8") as f:
        f.write(doc)


def main():
    if "--no-build" not in sys.argv:
        build_all()
    for d in ("png", "sheets"):
        shutil.rmtree(os.path.join(OUT, d), ignore_errors=True)
        os.makedirs(os.path.join(OUT, d))
    for sid, en, he, build, fixture, script, note in STATES:
        for lang in ("en", "he"):
            for theme in ("dark", "light"):
                shot(sid, en, he, build, fixture, script, note, lang, theme)
    sheets = [sheet(lang, theme) for lang in ("en", "he") for theme in ("dark", "light")]
    imgs = [Image.open(p).convert("RGB") for p in sheets]
    imgs[0].save(os.path.join(OUT, "GALLERY.pdf"), save_all=True, append_images=imgs[1:], resolution=110)
    page()
    with open(os.path.join(OUT, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump({"label": "SIMULATION", "tree": RF.replace(ROOT, "."), "shots": SHOTS}, f, ensure_ascii=False,
                  indent=1)
    print(f"{len(SHOTS)} shots, {len(sheets)} sheets -> {OUT}")


if __name__ == "__main__":
    main()
