#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Phase 25A gallery: home designs D, E and E.3 drawn by the radio's own UI code in uiSim (SIMULATION).

Every picture is 240x320, DM32 key map, rendered by the firmware UI compiled for the host (tests/host of the
RadioFoundry tree with the overlays applied). All values are simulator fixtures (SYNTHETIC): stations, messages,
RSSI, battery, GPS and host-link values. Nothing was measured on a radio and nothing touches one.

Writes docs/development/ui-previews/phase25a/:
  png/<id>.png            native 240x320
  x3/<id>.png             the same, 3x nearest neighbour
  sheets/<name>.png       side-by-side comparison and contact sheets
  manifest.json           id, design, language, theme, state, script, build, sha256
  HOME_E3_GALLERY.html    offline gallery (images inline, no network)
  HOME_E3_SELECTOR.html   offline interactive state selector (design x language x theme x state)
  HOME_E3_GALLERY.pdf     every sheet

  tools/home-e3/render_gallery.py [--no-build] [RF_TREE]      default firmware/_work/pr (prepared with build_profiles --prepare)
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
OUT = os.path.join(ROOT, "docs", "development", "ui-previews", "phase25a")
BIN = os.path.join(HOST, "out", "p25a")

HE = "UI_LANG=he UI_LANG_DEFAULT=he"
COMMON = "M17L_SPLASH_MIN=1"
DESIGNS = {"d": ("D", 4), "e": ("E", 5), "e3": ("E.3", 6)}
BUILDS = {f"{d}_{lang}": ("uiSimDM32", f"M17L_HOME={n} {COMMON}" + (f" {HE}" if lang == "he" else ""))
          for d, (_, n) in DESIGNS.items() for lang in ("en", "he")}

# ---------------------------------------------------------------- the states (all synthetic)
B = "m17 dlmode:m17 m17tx:3,ALL rssi:-101"
HEARD = "m17lq:full m17apps:report,4X1ABC"
# Messages > Conversations > the station > Reply > Quick reply > first (as Phase 11's review), then back home
SEND = "wait:400 ok 8 down down down down down down down ok ok down ok down ok down down down down ok wait:2000"
HOME = "long:back wait:600"
CODEC1600 = "ok 6 0 down down down down down ok wait:3000 long:back wait:600"
MANY = " ".join(f"m17apps:msg,{c},{t}" for c, t in [
    ("4X1ABC", "QRV"), ("4Z5XYZ", "73"), ("4X6TT", "QSL"), ("4X1ABC", "ok"), ("4Z1RR", "copy"), ("4X6TT", "on_my_way"),
    ("4Z5XYZ", "check"), ("4X1ABC", "QRX_5"), ("4Z1RR", "roger"), ("4X6TT", "QTH?"), ("4Z5XYZ", "QSY_438.725"),
    ("4X1ABC", "last_one")])

STATES = [
    # id, English, Hebrew, script, note
    ("01_m17_idle", "M17 idle", "M17 במנוחה", f"{B} {HEARD} wait:1000", ""),
    ("02_m17_rx", "M17 receiving", "M17 בקליטה", f"{B} {HEARD} rssi:-78 m17rx:4X1ABC,ALL,3,voice wait:1500",
     "RSSI -78 dBm (synthetic)."),
    ("03_m17_tx", "M17 transmitting (simulated PTT)", "M17 בשידור (PTT מדומה)", f"{B} {HEARD} pttdown wait:2000",
     "The simulator's PTT; no RF. TX shows elapsed time and the time-out timer, never a power figure."),
    ("04_m17_3200", "M17 voice 3200", "M17 קול 3200", f"{B} {HEARD} wait:1000", "Default codec."),
    ("05_m17_1600", "M17 1600 voice + data", "M17 קול 1600 ונתונים",
     f"{B} {HEARD} {CODEC1600} rssi:-90 m17rx:4X1ABC,ALL,3,voice-data wait:1500",
     "Codec switched to 1600 in M17 settings, then a voice+data stream received."),
    ("06_msg_he", "Incoming Hebrew message", "הודעה נכנסת בעברית",
     f"{B} m17apps:report,4X1ABC m17apps:msg,4X1ABC,הגעתי_לנקודה,_ממתין_ליד_השער wait:1000", ""),
    ("07_msg_en", "Incoming English message", "הודעה נכנסת באנגלית",
     f"{B} m17apps:report,4Z5XYZ m17apps:msg,4Z5XYZ,Meeting_at_08:30_at_the_north_gate wait:1000", ""),
    ("08_out_await", "Outgoing, awaiting receipt", "יוצאת, ממתינה לאישור",
     f"{B} m17lq:full m17apps:report,4X1ABC m17apps:msg,4X1ABC,QRV {SEND} {HOME}",
     "4X1ABC does not answer receipts in the simulator, so the message stays 'awaiting receipt'."),
    ("09_out_delivered", "Outgoing, delivered", "יוצאת, נמסרה",
     f"{B} m17lq:full m17apps:report,N0PEER m17apps:msg,N0PEER,QSL? {SEND} {HOME}",
     "N0PEER answers with a receipt: only then 'delivered'."),
    ("10_out_failed", "Outgoing, failed", "יוצאת, נכשלה",
     f"{B} m17lq:full m17apps:report,4X1ABC m17apps:msg,4X1ABC,QRV m17apps:fail,busy {SEND} {HOME}",
     "The simulator makes the send fail (channel busy)."),
    ("11_fm", "Analog FM receiving", "FM אנלוגי בקליטה", "dlmode:fm rssi:-84 fmrx wait:1500", ""),
    ("12_dmr", "DMR", "DMR", "dlmode:dmr wait:1000", ""),
    ("13_air_am", "Aviation AM reception", "קליטת תעופה AM",
     "dlvfo:124500000 airam:on rssi:-93 fmrx wait:1500", "VFO on the air band, received in AM (receive only)."),
    ("14_vfo", "VFO", "VFO", "dlvfo:145500000 wait:1000", ""),
    ("15_host", "Host connected (data)", "מחשב מחובר (נתונים)", f"{B} usbnet:on m17host:host wait:1000",
     "A host speaks M17 KISS over USB. The radio does nothing on its own: the host sends."),
    ("16_usb_off", "USB disconnected", "USB מנותק", f"{B} usbnet:off m17host:off wait:1000", ""),
    ("17_gps_none", "GPS without a fix", "GPS ללא קיבוע", f"{B} {HEARD} gps:search wait:1000",
     "GPS on, no fix: no clock is shown."),
    ("18_gps_fix", "GPS fix (simulated)", "קיבוע GPS (מדומה)", f"{B} {HEARD} gps:fix wait:1000",
     "Simulated fix, 12:35 UTC: the clock is the GPS's."),
    ("19_low_batt", "Low battery", "סוללה חלשה", f"{B} {HEARD} battery:9 wait:1000", ""),
    ("20_no_signal", "No valid signal reading", "אין קריאת אות תקפה", f"{B} {HEARD} rssi:0 wait:1000",
     "No reading: '-- dBm' and an empty bar, never a guess."),
    ("21_long_name", "Very long channel name", "שם ערוץ ארוך מאוד",
     f"{B} chname:Repeater_Haifa_Carmel_North_Link_438.725 wait:1000", ""),
    ("22_unknown_call", "Unknown callsign", "אות קריאה לא ידוע", f"{B} rssi:-96 m17rx:X,X,3,late wait:1500",
     "Stream joined late: no callsign decoded yet."),
    ("23_max_unread", "Maximum unread (inbox full, 12)", "מקסימום לא נקראו (תיבה מלאה, 12)",
     f"{B} {MANY} wait:1000", "The inbox holds 12 messages; the home caps the count at 99+."),
    ("24_no_activity", "No recent activity", "אין פעילות אחרונה", f"{B} wait:1000", "Nobody heard, no messages."),
    ("25_mixed", "Mixed Hebrew and English", "עברית ואנגלית מעורבות",
     f"{B} chname:ממסר_Carmel_438.725 m17apps:report,4X1ABC m17apps:msg,4X1ABC,QSL_תודה_על_ה-QSO_ב-438.725 wait:1000",
     ""),
]
# Toasts ("Message from ...", "Computer connected") last a few seconds: wait them out, so the picture shows the home
# itself. The low-battery warning stays: it is part of that state
STATES = [(i, en, he, s if i == "19_low_batt" else s + " wait:4500", n) for i, en, he, s, n in STATES]
SIGNAL = [
    ("s1_weak", "Weak signal", "אות חלש", f"{B} {HEARD} rssi:-114 m17rx:4X1ABC,ALL,3,voice wait:1500", "-114 dBm"),
    ("s2_strong", "Strong signal", "אות חזק", f"{B} {HEARD} rssi:-64 m17rx:4X1ABC,ALL,3,voice wait:1500", "-64 dBm"),
    ("s3_none", "No signal", "אין אות", f"{B} {HEARD} rssi:0 wait:1000", "no reading"),
]
# a transition, frame by frame (the same key presses, cut at each step)
TRANSITION = [
    ("t1", "Idle", f"{B} {HEARD} wait:1000"),
    ("t2", "Stream opens", f"{B} {HEARD} rssi:-95 m17rx:4X1ABC,ALL,3,voice wait:300"),
    ("t3", "Signal rises", f"{B} {HEARD} rssi:-95 m17rx:4X1ABC,ALL,3,voice wait:300 rssi:-80 wait:300"),
    ("t4", "Stream ends", f"{B} {HEARD} rssi:-95 m17rx:4X1ABC,ALL,3,voice wait:300 rssi:-80 wait:300 m17end "
                          "rssi:-104 wait:600"),
    ("t5", "Message arrives", f"{B} {HEARD} rssi:-95 m17rx:4X1ABC,ALL,3,voice wait:300 rssi:-80 wait:300 m17end "
                              "rssi:-104 wait:600 m17apps:msg,4X1ABC,QSL,_73 wait:800"),
]
COMPARE = ["01_m17_idle", "02_m17_rx", "03_m17_tx", "06_msg_he", "08_out_await", "11_fm", "12_dmr", "14_vfo",
           "15_host", "21_long_name"]
LIGHT = ["01_m17_idle", "02_m17_rx", "03_m17_tx", "06_msg_he", "11_fm", "14_vfo", "19_low_batt", "25_mixed"]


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


def sha(p):
    with open(p, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


SHOTS = []


def shot(sid, design, lang, theme, state, en, he, script, note, group):
    pid = f"{design}_{lang}_{theme}_{sid}"
    full = (f"theme:{theme} " if theme != "dark" else "") + script
    png = os.path.join(OUT, "png", pid + ".png")
    if len(full) > 1000:
        raise SystemExit(f"{pid}: script too long for uiSim ({len(full)})")
    run(f"{BIN}/{design}_{lang} --geom 240x320 --map D --scale 1 --script {shlex.quote(full)} --out {png}", HOST)
    im = Image.open(png)
    im.resize((im.width * 3, im.height * 3), Image.NEAREST).save(os.path.join(OUT, "x3", pid + ".png"))
    SHOTS.append({"id": pid, "design": DESIGNS[design][0], "lang": lang, "theme": theme, "state": state,
                  "title_en": en, "title_he": he, "group": group, "script": full, "note": note,
                  "make": f"make {BUILDS[design + '_' + lang][0]} {BUILDS[design + '_' + lang][1]}",
                  "sha256": sha(png)})


def take_all():
    for d in ("png", "x3", "sheets"):	# the generated folders only: README.md stays
        shutil.rmtree(os.path.join(OUT, d), ignore_errors=True)
        os.makedirs(os.path.join(OUT, d))
    for sid, en, he, script, note in STATES:
        for lang in ("en", "he"):
            shot(sid, "e3", lang, "dark", sid, en, he, script, note, "states")
    for sid, en, he, script, note in SIGNAL:
        shot(sid, "e3", "en", "dark", sid, en, he, script, note, "signal")
    for sid, en, script in TRANSITION:
        shot(sid, "e3", "en", "dark", sid, en, en, script, "One script, cut after each step.", "transition")
    st = {s[0]: s for s in STATES}
    for sid in COMPARE:
        _, en, he, script, note = st[sid]
        for d in ("d", "e"):
            shot(sid, d, "en", "dark", sid, en, he, script, note, "compare")
        for d in ("d", "e"):
            if sid in ("01_m17_idle", "06_msg_he", "14_vfo"):
                shot(sid, d, "he", "dark", sid, en, he, script, note, "compare")
    for sid in LIGHT:
        _, en, he, script, note = st[sid]
        for lang in ("en", "he"):
            shot(sid, "e3", lang, "light", sid, en, he, script, note, "light")


# ---------------------------------------------------------------- sheets, pages
def font(size):
    for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/dejavu/DejaVuSans.ttf"):
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def sheet(cells, cols, title, sub=""):
    w, h, pad, cap, top = 240, 320, 14, 30, 58
    rows = (len(cells) + cols - 1) // cols
    im = Image.new("RGB", (pad + cols * (w + pad), top + rows * (h + cap + pad)), (24, 24, 24))
    d = ImageDraw.Draw(im)
    d.text((pad, 8), title, fill=(235, 235, 235), font=font(18))
    d.text((pad, 32), sub or "SIMULATION: uiSim, synthetic data, 240x320 native. Not a radio measurement.",
           fill=(160, 160, 160), font=font(12))
    for k, (path, label) in enumerate(cells):
        x, y = pad + (k % cols) * (w + pad), top + (k // cols) * (h + cap + pad)
        im.paste(Image.open(path).convert("RGB"), (x, y))
        d.text((x, y + h + 4), label, fill=(200, 200, 200), font=font(12))
    return im


def png(pid):
    return os.path.join(OUT, "png", pid + ".png")


def sheets():
    pages = []

    def save(name, im):
        im.save(os.path.join(OUT, "sheets", name + ".png"))
        pages.append(im)

    st = {s[0]: s for s in STATES}
    for sid in COMPARE:
        cells = [(png(f"{d}_en_dark_{sid}"), f"Design {DESIGNS[d][0]}") for d in ("d", "e", "e3")]
        save(f"compare_{sid}", sheet(cells, 3, f"D vs E vs E.3: {st[sid][1]}"))
    for k in range(0, len(STATES), 10):
        part = STATES[k:k + 10]
        save(f"states_en_{k // 10 + 1}", sheet([(png(f"e3_en_dark_{s[0]}"), s[0]) for s in part], 5,
                                              f"E.3 states {k + 1}-{k + len(part)}, English"))
        save(f"states_he_{k // 10 + 1}", sheet([(png(f"e3_he_dark_{s[0]}"), s[0]) for s in part], 5,
                                              f"E.3 states {k + 1}-{k + len(part)}, Hebrew"))
    save("signal", sheet([(png(f"e3_en_dark_{s[0]}"), s[4]) for s in SIGNAL], 3, "E.3 signal meter: weak, strong, none"))
    save("transition", sheet([(png(f"e3_en_dark_{t[0]}"), t[1]) for t in TRANSITION], 5,
                             "E.3 dynamic transition (one script, cut after each step)"))
    save("light", sheet([(png(f"e3_{lang}_light_{s}"), f"{s} {lang}") for s in LIGHT[:5] for lang in ("en",)] +
                        [(png(f"e3_he_light_{s}"), f"{s} he") for s in LIGHT[5:]], 4, "E.3 light theme"))
    save("he_compare", sheet([(png(f"{d}_he_dark_{s}"), f"{DESIGNS[d][0]} {s}") for s in ("01_m17_idle", "06_msg_he")
                              for d in ("d", "e", "e3")], 3, "Hebrew: D vs E vs E.3"))
    pages[0].save(os.path.join(OUT, "HOME_E3_GALLERY.pdf"), save_all=True, append_images=pages[1:], resolution=96)
    return pages


def b64(p):
    with open(p, "rb") as f:
        return base64.b64encode(f.read()).decode()


NOTICE_EN = ("Every picture is drawn by the radio's own UI code compiled for the host (uiSim), 240x320, DM32 key map. "
             "All values are SYNTHETIC simulator fixtures (stations, messages, RSSI, battery, GPS, host link). Nothing "
             "here was measured on a radio. This page loads nothing from the network.")
NOTICE_HE = ("כל תמונה צוירה בקוד הממשק של המכשיר עצמו בסימולטור (uiSim), 240x320. כל הערכים מדומים (SYNTHETIC): "
             "תחנות, הודעות, RSSI, סוללה, GPS וקישור מחשב. שום ערך לא נמדד במכשיר.")
CSS = ("body{font-family:system-ui,sans-serif;background:#111;color:#ddd;margin:24px}"
       "section{display:flex;flex-wrap:wrap;gap:18px;align-items:flex-start}"
       "figure{margin:0;max-width:250px}img{width:240px;image-rendering:pixelated;border:1px solid #444}"
       "figcaption{font-size:13px}.he{display:block;direction:rtl;text-align:right;font-weight:600}"
       "details{font-size:11px;color:#999}code{white-space:pre-wrap;word-break:break-all}"
       "p.note{max-width:900px;color:#aaa}nav a{color:#9cf;margin-right:10px}")
GROUPS = [("states", "The 25 states (E.3, English and Hebrew)", "25 המצבים"),
          ("signal", "Signal meter", "מד אות"), ("transition", "Dynamic transition", "מעבר דינמי"),
          ("compare", "D and E, same scripts", "D ו-E, אותם תסריטים"), ("light", "Light theme", "ערכת נושא בהירה")]


def gallery():
    out = ["<!DOCTYPE html>", "<!-- SPDX-License-Identifier: MIT -->", '<html lang="en"><head><meta charset="utf-8">',
           "<title>Phase 25A: home design E.3</title>", f"<style>{CSS}</style></head><body>",
           "<h1>Phase 25A: home design E.3 (Technical)</h1>", '<h1 class="he">שלב 25A: מסך הבית E.3 (טכני)</h1>',
           f'<p class="note">{html.escape(NOTICE_EN)} {len(SHOTS)} screenshots.</p>',
           f'<p class="note he">{html.escape(NOTICE_HE)}</p><nav>']
    out += [f'<a href="#{g}">{html.escape(en)}</a>' for g, en, _ in GROUPS] + ["</nav>"]
    for g, en, he in GROUPS:
        out.append(f'<h2 id="{g}">{html.escape(en)} <span class="he">{html.escape(he)}</span></h2><section>')
        for m in [x for x in SHOTS if x["group"] == g]:
            out.append(
                f'<figure><img src="data:image/png;base64,{b64(png(m["id"]))}" alt="{html.escape(m["title_en"])}">'
                f'<figcaption><span class="he">{html.escape(m["title_he"])}</span>{html.escape(m["design"])} · '
                f'{m["lang"]} · {m["theme"]} · {html.escape(m["title_en"])}. {html.escape(m["note"])}'
                f'<details><summary>build and script</summary><code>{html.escape(m["id"])}.png\n'
                f'{html.escape(m["make"])}\nscript: {html.escape(m["script"])}</code></details></figcaption></figure>')
        out.append("</section>")
    out.append("</body></html>")
    with open(os.path.join(OUT, "HOME_E3_GALLERY.html"), "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")


def selector():
    imgs = {m["id"]: b64(png(m["id"])) for m in SHOTS}
    meta = [{k: m[k] for k in ("id", "design", "lang", "theme", "state", "title_en", "title_he", "note", "script")}
            for m in SHOTS]
    js = """
const M=%s, I=%s;
const sel={design:'E.3',lang:'en',theme:'dark',state:M[0].state};
const opts=k=>[...new Set(M.map(m=>m[k]))];
function pick(){
  const m=M.find(m=>m.design==sel.design&&m.lang==sel.lang&&m.theme==sel.theme&&m.state==sel.state);
  const v=document.getElementById('view'), c=document.getElementById('cap');
  if(!m){v.removeAttribute('src');c.textContent='Not rendered for this combination.';return;}
  v.src='data:image/png;base64,'+I[m.id];
  c.innerHTML='';[m.title_en,m.title_he,m.note,'script: '+m.script].forEach((t,i)=>{const p=document.createElement('p');
  p.textContent=t;if(i==1)p.className='he';if(i==3)p.className='code';c.appendChild(p);});
}
function bar(k,label){
  const d=document.getElementById('ctl'),f=document.createElement('fieldset'),l=document.createElement('legend');
  l.textContent=label;f.appendChild(l);
  opts(k).forEach(o=>{const b=document.createElement('button');b.textContent=o;b.onclick=()=>{sel[k]=o;
  f.querySelectorAll('button').forEach(x=>x.classList.toggle('on',x==b));pick();};if(o==sel[k])b.classList.add('on');
  f.appendChild(b);});d.appendChild(f);
}
bar('design','Design');bar('lang','Language');bar('theme','Theme');bar('state','State');pick();
document.addEventListener('keydown',e=>{const s=opts('state');let i=s.indexOf(sel.state);
 if(e.key=='ArrowRight')i=Math.min(s.length-1,i+1);else if(e.key=='ArrowLeft')i=Math.max(0,i-1);else return;
 sel.state=s[i];document.querySelectorAll('fieldset')[3].querySelectorAll('button').forEach(x=>
 x.classList.toggle('on',x.textContent==sel.state));pick();});
""" % (json.dumps(meta, ensure_ascii=False), json.dumps(imgs))
    css = ("body{font-family:system-ui,sans-serif;background:#111;color:#ddd;margin:24px;display:flex;gap:28px}"
           "#ctl{max-width:620px}fieldset{border:1px solid #444;margin:0 0 10px}legend{color:#aaa}"
           "button{background:#222;color:#ddd;border:1px solid #555;margin:2px;padding:3px 7px;font-size:12px}"
           "button.on{background:#ddd;color:#111}img{width:480px;image-rendering:pixelated;border:1px solid #444}"
           ".he{direction:rtl;text-align:right}.code{font-family:monospace;font-size:11px;color:#999;"
           "word-break:break-all}p.note{color:#aaa;font-size:13px}")
    doc = ("<!DOCTYPE html>\n<!-- SPDX-License-Identifier: MIT -->\n<html lang=\"en\"><head><meta charset=\"utf-8\">"
           f"<title>Phase 25A: E.3 state selector</title><style>{css}</style></head><body><div><h2>E.3 state selector"
           f"</h2><p class=\"note\">{html.escape(NOTICE_EN)} Arrow keys step through states. A combination that "
           f"was not rendered says so.</p><p class=\"note he\">{html.escape(NOTICE_HE)}</p><div id=\"ctl\"></div></div>"
           f"<div><img id=\"view\" alt=\"selected state\"><div id=\"cap\"></div></div><script>{js}</script>"
           "</body></html>\n")
    with open(os.path.join(OUT, "HOME_E3_SELECTOR.html"), "w", encoding="utf-8") as f:
        f.write(doc)


def main():
    if "--no-build" not in sys.argv:
        build_all()
    take_all()
    sheets()
    gallery()
    selector()
    with open(os.path.join(OUT, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump({"label": "SIMULATION, SYNTHETIC data", "notice": NOTICE_EN,
                   "builds": {k: f"{t} {v}" for k, (t, v) in BUILDS.items()}, "shots": SHOTS}, f, ensure_ascii=False,
                  indent=1)
    print(f"{len(SHOTS)} screenshots: {OUT}")


if __name__ == "__main__":
    main()
