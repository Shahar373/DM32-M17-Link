#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Session 3 cycle 2 visual review package: real uiSim screenshots of the DM32 radio UI.

Builds the host simulator in several configurations (make variables of RadioFoundry's tests/host/Makefile, with the
overlays applied), drives it with key scripts and writes to docs/development/ui-previews/session3/review/:
  *.png                  one screenshot each (240x320, scale 1, the DM32 key map)
  manifest.json          for each: the build's make variables, the key script and what it shows
  home_comparison.png    home designs side by side (RadioFoundry's own, A, B, C, D) on M17, FM and DMR, same state
  RADIO_UI_REVIEW.pdf    the comparison sheet and a contact sheet per group
and docs/development/ui-previews/session3/RADIO_UI_REVIEW.html: one self-contained page (images embedded), which
opens without a server.

Every picture is drawn by the radio's own UI code; none is drawn by hand. The data is simulated (stations,
messages, a link-quality fixture that exists only in the simulator): see each shot's note.
  tools/radio_ui/session3_review.py [RF_TREE]      default firmware/_work/pr
"""
import base64
import html
import json
import os
import shutil
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
RF = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(ROOT, "firmware", "_work", "pr")
HOST = os.path.join(RF, "tests", "host")
OUT_DIR = os.path.join(ROOT, "docs", "development", "ui-previews", "session3")
OUT = os.path.join(OUT_DIR, "review")
BIN = os.path.join(HOST, "out", "s3review")
# The page's title and heading; tools/radio_ui/phase9_review.py reuses this module with its own
HTML_TITLE = "DM32-M17-Link radio UI review, Session 3 cycle 2"
HTML_H1 = "סקירה חזותית של ממשק המכשיר — Session 3, מחזור 2"

# Builds: name -> (make target, make variables). "c" is the default sim build of the overlays (home C, menus,
# Hebrew text, keypad editor, Messages additions); the others change one thing
BUILDS = {
    "original": ("uiSimDM32", "M17L_MENU=0 M17L_HOME=0 M17L_HEBREW=0 M17L_SPLASH=0 M17L_INPUT=0 M17L_EXTRAS=0"),
    "rf": ("uiSimDM32", "M17L_HOME=0"),
    "a": ("uiSimDM32", "M17L_HOME=1"),
    "b": ("uiSimDM32", "M17L_HOME=2"),
    "c": ("uiSimDM32", ""),
    "d": ("uiSimDM32", "M17L_HOME=4"),
    "he": ("uiSimDM32", "UI_LANG=he UI_LANG_DEFAULT=he"),
    "he_d": ("uiSimDM32", "UI_LANG=he UI_LANG_DEFAULT=he M17L_HOME=4"),
    "he_en": ("uiSimDM32", "UI_LANG=he"),
    "keypad_b": ("uiSimDM32", "M17L_LAYOUT=1"),
}
COMMON = ("uiSimDM32: the DM32 daily feature set (M17L_DM32) with overlays 0200-0206; defaults M17L_HEBREW=1 "
          "M17L_MENU=1 M17L_SPLASH=1 M17L_INPUT=1 M17L_LAYOUT=0 M17L_EXTRAS=1 M17L_HOME=3; --geom 240x320 --map D")

M17 = "m17 dlmode:m17 m17tx:3,M17-M17_A"
MSGS = ("m17apps:msg,4X1ABC,הגעתי_לנקודה,_ממתין_ליד_השער m17apps:sms,4Z5XYZ,Meeting_at_08:30_(גבעה_3) "
        "m17apps:msg,4X1ABC,סוללה_85%_ומיקום_נשלח m17apps:report,4X1ABC")
STATE = f"{M17} m17lq:full {MSGS} wait:4000"       # the one radio state every home design is shown in
FM_STATE = f"down m17lq:full {MSGS} wait:4000"
DMR_STATE = f"m17lq:full {MSGS} wait:4000"
REPLY = f"{M17} m17apps:msg,N0PEER,בדיקת_קשר back back ok 8 down down down down down ok down ok 1 down down down down ok"

# (id, group, Hebrew title, build, script, note)
SHOTS = []


def shot(i, group, title, build, script, note=""):
    SHOTS.append((i, group, title, build, script, note))


HOMES = [("rf", "RadioFoundry's own"), ("a", "A minimal"), ("b", "B technical"), ("c", "C balanced (current)"),
         ("d", "D communication first")]
for b, name in HOMES:
    shot(f"home_{b}_m17", "home", f"בית {name}, ערוץ M17", b, STATE, "Same state for every design: M17 channel, "
         "three messages (two unread), 4X1ABC heard with a report.")
    shot(f"home_{b}_fm", "home", f"בית {name}, ערוץ FM", b, FM_STATE, "")
    shot(f"home_{b}_dmr", "home", f"בית {name}, ערוץ DMR", b, DMR_STATE, "")

shot("inbox", "messages", "תיבת הודעות M17", "c", f"{MSGS} ok 8", "Messages list: inbox rows after the fixed rows.")
shot("read_he", "messages", "הודעה בעברית", "c", f"{MSGS} ok 8 down down down down down down ok",
     "A Hebrew message: right to left, wrapped at spaces.")
shot("read_mixed", "messages", "הודעה מעורבת עברית/אנגלית", "c", f"{MSGS} ok 8 down down down down down down down ok",
     "Mixed Latin and Hebrew with numbers and brackets (UAX #9).")
shot("sent", "messages", "יוצאות", "c", f"{REPLY} wait:2000 long:back ok 8 down down ok",
     "After a quick reply to N0PEER; the simulated peer answered with a receipt, so it reads delivered.")
shot("quick", "messages", "תשובות מהירות", "c", "ok 8 down ok", "Ten built-in Hebrew replies, then the radio's own.")
shot("quick_actions", "messages", "פעולות על תשובה מהירה", "c",
     "ok 8 down ok down down down down down down down down down down ctx", "# on one of my replies.")
shot("quick_edit", "messages", "עריכת תשובה מהירה", "c",
     "ok 8 down ok down down down down down down down down down down ctx ok", "The editor with the reply's 24-byte limit.")
shot("write", "messages", "מסך כתיבה", "c", "ok 8 ok 8 8 8 wait:1100 5 5 5 wait:1100 3 3 3 wait:1100 6 wait:1100 ok",
     "Write after typing שלום on keypad A (the final ם is set at the word end): To, Text, Deliver, Send.")
shot("all", "messages", "כל ההודעות: M17 ו-DMR", "c",
     "m17apps:msg,4X1ABC,הגעתי_לנקודה msg:4251234,Net_check_at_20:00 wait:2000 m17apps:sms,4Z5XYZ,Meeting_at_08:30 "
     "back back back ok 8 up ok", "The optional combined list (CONFIG_M17LINK_INBOX_ALL): each row tagged; # filters.")
shot("all_dmr", "messages", "כל ההודעות, מסנן DMR", "c",
     "m17apps:msg,4X1ABC,הגעתי_לנקודה msg:4251234,Net_check_at_20:00 wait:2000 back back back ok 8 up ok ctx ctx",
     "The DMR filter; OK opens RadioFoundry's own DMR message screen.")

shot("hub", "menus", "תפריט ראשי (Hub)", "c", "ok", "")
shot("tools", "menus", "כלים", "c", "ok 6", "")
shot("settings", "menus", "הגדרות", "c", "ok down down down down down down ok", "")
shot("m17apps", "menus", "יישומי M17 וקישור", "c", "ok 6 0", "")
shot("msg_settings", "menus", "הגדרות הודעות", "c", "ok 8 down down down down ok",
     "Sharing and receipts, the keypad layout, final letters, notifications.")

shot("ntf_incoming", "notifications", "התראה: הודעה נכנסת", "c", f"{M17} wait:500 m17apps:msg,4X1ABC,הגעתי_לנקודה",
     "The pop-up on Home when a message arrives.")
shot("ntf_delivered", "notifications", "התראה: אישור מסירה", "c", f"{REPLY} wait:100",
     "Shown only after the peer's receipt arrived (the simulated N0PEER answers receipts).")
shot("ntf_list", "notifications", "מרכז ההתראות", "c",
     f"m17host:host {MSGS} m17host:xfer {REPLY} wait:2000 long:back ok 8 up up up ok",
     "Bounded list (8), newest first, de-duplicated; the live line uses Session 2's host-stream getters.")
shot("linkq", "link", "איכות קישור: תחנות", "c", f"m17lq:full {MSGS} ok 8 up up ok",
     "Simulator fixture (m17lq:full). On the radio the values come from m17l_lq (m17l_rf_glue.c); the "
     "fixture is never linked into an image.")
shot("linkq_station", "link", "איכות קישור: פרטי תחנה", "c", f"m17lq:full {MSGS} ok 8 up up ok ok", "")
shot("linkq_partial", "link", "איכות קישור: חלק מהערכים", "c", f"m17lq:partial {MSGS} ok 8 up up ok down ok",
     "Only RSSI valid: the rest says 'not reported'.")
shot("linkq_none", "link", "איכות קישור: אין נתונים", "c", f"{MSGS} ok 8 up up ok ok",
     "A station with nothing measured: nothing is estimated.")

shot("splash", "boot", "מסך פתיחה ולוגו", "c", "splash", "Placeholder logo (overlay 0203).")

shot("he_hub", "hebrew", "תפריט ראשי בעברית", "he", "ok", "CONFIG_LANG_HE, Hebrew chosen: lists mirrored.")
shot("he_settings", "hebrew", "הגדרות בעברית", "he", "ok down down down down down down ok", "")
shot("he_display", "hebrew", "תצוגה ושפה בעברית", "he", "ok down down down down down down ok down ok", "")
shot("he_msgs", "hebrew", "הודעות בעברית", "he", f"{MSGS} ok 8", "")
shot("he_quick", "hebrew", "תשובות מהירות בעברית", "he", "ok 8 down ok", "")
shot("he_notices", "hebrew", "התראות בעברית", "he", f"m17host:host {MSGS} ok 8 up up up ok", "")
shot("he_linkq", "hebrew", "איכות קישור בעברית", "he", f"m17lq:full {MSGS} ok 8 up up ok ok", "")
shot("he_home_c", "hebrew", "בית C בעברית", "he", STATE, "")
shot("he_home_d", "hebrew", "בית D בעברית", "he_d", STATE, "")
shot("he_picker", "hebrew", "בחירת שפה (ברירת מחדל אנגלית)", "he_en", "ok down down down down down down ok down ok up ok",
     "English stays the default; Settings > Display > Language lists עברית.")

shot("orig_hub", "original", "המקור: תפריט ראשי", "original", "ok", "The same build with every Session 3 switch off.")
shot("orig_msgs", "original", "המקור: הודעות M17", "original", f"{MSGS} ok 6 0 ok", "")
shot("orig_home_m17", "original", "המקור: בית M17", "original", f"{M17} {MSGS} wait:4000",
     "The same state (no link-quality fixture in that build).")

GROUPS = [
    ("home", "מסכי בית: מקור RadioFoundry, A, B, C, D — אותו מצב מכשיר"),
    ("messages", "הודעות"),
    ("editor", "כתיבה במקלדת (מקלדת A ו-B)"),
    ("menus", "תפריטים"),
    ("notifications", "התראות"),
    ("link", "איכות קישור"),
    ("boot", "לוגו פתיחה"),
    ("hebrew", "תפריטים בעברית (אופציונלי)"),
    ("original", "המקור, לפני Session 3"),
]


def run(cmd, cwd):
    r = subprocess.run(cmd, cwd=cwd, shell=True, capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f"{cmd}: {r.stdout}{r.stderr}")
    return r.stdout


def build_all():
    os.makedirs(BIN, exist_ok=True)
    for name, (target, var) in BUILDS.items():
        run(f"make -s -B {target} {var}", HOST)
        shutil.move(os.path.join(HOST, target), os.path.join(BIN, name))
    for lay in (0, 1):
        run(f"make -s -B m17lInputTest M17L_LAYOUT={lay}", HOST)
        shutil.move(os.path.join(HOST, "m17lInputTest"), os.path.join(BIN, f"input{lay}"))


def take_all():
    shutil.rmtree(OUT, ignore_errors=True)
    os.makedirs(OUT)
    manifest = []
    for i, group, title, build, script, note in SHOTS:
        png = os.path.join(OUT, i + ".png")
        run(f"{BIN}/{build} --geom 240x320 --map D --scale 1 --script {sh(script)} --out {png}", HOST)
        manifest.append({"id": i, "group": group, "title": title, "build": build, "make": BUILDS[build][1],
                         "script": script, "note": note})
    # The keypad editor: m17lInputTest types each test sentence and saves the editor before OK
    for lay in (0, 1):
        d = os.path.join(BIN, f"shots{lay}")
        shutil.rmtree(d, ignore_errors=True)
        os.makedirs(d)
        res = run(f"{BIN}/input{lay} --layout {lay} --shots {d}", HOST)
        with open(os.path.join(OUT, f"keypad_{'ab'[lay]}_results.txt"), "w", encoding="utf-8") as f:
            f.write(res)
        for k, (n, text) in enumerate([(0, "שלום עולם"), (3, "מה המצב?"), (6, "התקבל מ-RADIO A"), (7, "סוללה 85%"),
                                       (8, "נפגש בשעה 18:30")]):
            if lay == 1 and k > 1:
                break
            src = os.path.join(d, f"input_{n:02d}.png")
            i = f"editor_{'ab'[lay]}_{n:02d}"
            shutil.copy(src, os.path.join(OUT, i + ".png"))
            manifest.append({"id": i, "group": "editor",
                             "title": f"עורך, מקלדת {'AB'[lay]}: \"{text}\"",
                             "build": f"m17lInputTest M17L_LAYOUT={lay}", "make": f"M17L_LAYOUT={lay}",
                             "script": "typed by m17lInputTest from the engine's key sets (fast: 150 ms a press)",
                             "note": "Before OK: the open character, the cursor, the key help line, bytes and lines."})
    with open(os.path.join(OUT, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump({"common": COMMON, "builds": {k: v[1] for k, v in BUILDS.items()}, "shots": manifest}, f,
                  ensure_ascii=False, indent=1)
    return manifest


def sh(s):
    return "'" + s.replace("'", "'\\''") + "'"


def font(size):
    for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/dejavu/DejaVuSans.ttf"):
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def sheet(cells, cols, title):
    """A contact sheet: cells = [(png path, caption)], cols per row"""
    w, h, cap, pad = 240, 320, 34, 12
    rows = (len(cells) + cols - 1) // cols
    im = Image.new("RGB", (pad + cols * (w + pad), 50 + rows * (h + cap + pad)), (24, 24, 24))
    d = ImageDraw.Draw(im)
    d.text((pad, 14), title, fill=(230, 230, 230), font=font(20))
    for k, (p, c) in enumerate(cells):
        x = pad + (k % cols) * (w + pad)
        y = 50 + (k // cols) * (h + cap + pad)
        im.paste(Image.open(p).convert("RGB"), (x, y))
        d.text((x, y + h + 4), c, fill=(200, 200, 200), font=font(13))
    return im


def sheets(manifest):
    by = {m["id"]: m for m in manifest}
    cells = []
    for st in ("m17", "fm", "dmr"):
        for b, name in HOMES:
            cells.append((os.path.join(OUT, f"home_{b}_{st}.png"), f"{name}, {st.upper()}"))
    comp = sheet(cells, 5, "Home designs, same radio state (rows: M17, FM, DMR)")
    comp.save(os.path.join(OUT, "home_comparison.png"))
    pages = [comp]
    for g, _ in GROUPS:
        if g == "home":
            continue
        items = [m for m in manifest if m["group"] == g]
        if items:
            pages.append(sheet([(os.path.join(OUT, m["id"] + ".png"), m["id"]) for m in items], 5, f"Group: {g}"))
    pages[0].save(os.path.join(OUT, "RADIO_UI_REVIEW.pdf"), save_all=True, append_images=pages[1:], resolution=96)
    return by


def page(manifest):
    def b64(p):
        with open(p, "rb") as f:
            return base64.b64encode(f.read()).decode()

    css = ("body{font-family:system-ui,sans-serif;background:#111;color:#ddd;margin:24px}"
           "h1,h2{font-weight:600}section{display:flex;flex-wrap:wrap;gap:18px;align-items:flex-start}"
           "figure{margin:0;max-width:250px}img{width:240px;image-rendering:pixelated;border:1px solid #444}"
           "figcaption{font-size:13px}figcaption b{display:block;direction:rtl;text-align:right}"
           "details{font-size:11px;color:#999}code{white-space:pre-wrap;word-break:break-all}"
           "p.note{max-width:900px;color:#aaa}.rtl{direction:rtl;text-align:right}"
           "table{border-collapse:collapse}td,th{border:1px solid #444;padding:2px 6px;font-size:12px}")
    out = ["<!DOCTYPE html>", "<!-- SPDX-License-Identifier: MIT -->", '<html lang="he"><head><meta charset="utf-8">',
           f"<title>{html.escape(HTML_TITLE)}</title>", f"<style>{css}</style></head><body>",
           f'<h1 class="rtl">{html.escape(HTML_H1)}</h1>',
           '<p class="note rtl">כל תמונה צוירה בקוד הממשק של המכשיר עצמו בסימולטור (uiSim, ‏240x320, מפת המקשים של '
           "DM32). אף תמונה לא צוירה ביד. הנתונים מדומים: תחנות, הודעות, ונתוני איכות קישור שקיימים רק בסימולטור. "
           "לכל תמונה: תצורת הבנייה ורצף המקשים (פתחו \"build\").</p>",
           f'<p class="note" dir="ltr"><code>{html.escape(COMMON)}</code></p>',
           "<h2 class=\"rtl\">גיליון השוואה: מסכי בית</h2>",
           f'<img style="width:100%;max-width:1300px" src="data:image/png;base64,{b64(os.path.join(OUT, "home_comparison.png"))}" '
           'alt="home comparison">']
    for g, title in GROUPS:
        items = [m for m in manifest if m["group"] == g]
        if not items:
            continue
        out.append(f'<h2 class="rtl">{html.escape(title)}</h2><section>')
        for m in items:
            out.append(
                f'<figure><img src="data:image/png;base64,{b64(os.path.join(OUT, m["id"] + ".png"))}" '
                f'alt="{html.escape(m["id"])}"><figcaption><b>{html.escape(m["title"])}</b>{html.escape(m["note"])}'
                f'<details><summary>build</summary><code>{html.escape(m["id"])}.png\nbuild: {html.escape(m["build"])} '
                f'({html.escape(m["make"] or "defaults")})\nkeys: {html.escape(m["script"])}</code></details>'
                "</figcaption></figure>")
        out.append("</section>")
    out.append("<h2>Builds</h2><table><tr><th>build</th><th>make variables (tests/host/Makefile)</th></tr>")
    for k, (t, v) in BUILDS.items():
        out.append(f"<tr><td>{k}</td><td><code>{t} {html.escape(v or '(defaults)')}</code></td></tr>")
    out.append("</table></body></html>")
    with open(os.path.join(OUT_DIR, "RADIO_UI_REVIEW.html"), "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")


def main():
    build_all()
    manifest = take_all()
    sheets(manifest)
    page(manifest)
    print(f"{len(manifest)} screenshots in {OUT}; {os.path.join(OUT_DIR, 'RADIO_UI_REVIEW.html')}")


if __name__ == "__main__":
    main()
