#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Phase 25.1 combined gallery: home designs D, E and E.3 with Messenger V2, drawn by the integrated radio UI code in
RadioFoundry's host simulator (uiSim). SIMULATION with SYNTHETIC data only: stations, messages, RSSI, GPS and battery
values are simulator fixtures; nothing was measured on a radio and nothing touches one. Storage states are the
messenger's simulated restart / older-record paths: no flash is read or written.

    python tools/phase25_1/render_combined_gallery.py [--tree RF_TREE] [--out DIR]

RF_TREE: a RadioFoundry tree prepared by firmware/scripts/build_profiles.sh --prepare (default firmware/_work/pr or
M17LINK_FW_TREE). Writes OUT (default docs/development/ui-previews/phase25-1):
  png/<id>.png    native 240x320           x3/<id>.png   3x nearest neighbour
  sheets/*.png    side-by-side sheets      manifest.json  id, design, V2, language, theme, script, check, sha256
  GALLERY.html    offline gallery (images inline)   SELECTOR.html  offline interactive selector   GALLERY.pdf
Each screen's script may carry the simulator's own expect: checks; a failed check is recorded, never hidden.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import html
import json
import os
import pathlib
import shlex
import shutil
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "messenger-simulator"))
_saved = sys.argv
sys.argv = sys.argv[:1]
sys.path.insert(0, str(ROOT / "tools" / "home-e3"))
import messenger_sim as ms  # noqa: E402  (scripts and synthetic fixtures of Phase 19A/19B)
import render_gallery as rg  # noqa: E402  (the Phase 25A home states)
sys.argv = _saved

COMMON = "M17L_SPLASH_MIN=1 M17L_CONTACTS=1"
HE = "UI_LANG=he UI_LANG_DEFAULT=he"
# build id -> (design label, make variables)
BUILDS = {
    "d_v2": ("D", "M17L_HOME=4 M17L_MSG_V2=1"),
    "e_v2": ("E", "M17L_HOME=5 M17L_MSG_V2=1"),
    "e3_v2": ("E.3", "M17L_HOME=6 M17L_MSG_V2=1"),
    "e3_v1": ("E.3", "M17L_HOME=6 M17L_MSG_V2=0"),
}
B = rg.B
HEARD = rg.HEARD
CH = ms.CHATS
T = " wait:4500"  # toasts fade before the picture

# (id, group, title_en, title_he, script, kind, builds)   kind: impl | synthetic-state | concept
HOME = [
    ("h01_idle", "home", "M17 idle", "M17 במנוחה", f"{B} {HEARD} wait:1000{T}"),
    ("h02_rx", "home", "M17 receiving", "M17 בקליטה", f"{B} {HEARD} rssi:-78 m17rx:4X1ABC,ALL,3,voice wait:1500"),
    ("h03_1600", "home", "Voice + data 1600", "קול ונתונים 1600",
     f"{B} {HEARD} {rg.CODEC1600} rssi:-90 m17rx:4X1ABC,ALL,3,voice-data wait:1500"),
    ("h04_fm", "home", "Analog FM", "FM אנלוגי", "dlmode:fm rssi:-84 fmrx wait:1500"),
    ("h05_dmr", "home", "DMR", "DMR", "dlmode:dmr wait:1000"),
    ("h06_air", "home", "Air band AM (RX only)", "תעופה AM (קליטה בלבד)", "dlvfo:124500000 airam:on rssi:-93 fmrx wait:1500"),
    ("h07_empty", "home", "No messages yet", "אין הודעות עדיין", f"{B} wait:1000{T}"),
    ("h08_incoming", "messages", "Incoming message on the home", "הודעה נכנסת במסך הבית",
     f"{B} m17apps:report,4X1ABC m17apps:msg,4X1ABC,הגעתי_לנקודה,_ממתין_ליד_השער wait:1000{T}"),
    ("h09_broadcast", "messages", "Broadcast message on the home", "הודעת שידור לכולם במסך הבית",
     f"{B} {ms.B2} wait:1000{T}"),
    ("h10_sent", "messages", "Sent, awaiting receipt", "נשלחה, ממתינה לאישור",
     f"{B} m17lq:full m17apps:report,4X1ABC m17apps:msg,4X1ABC,QRV {rg.SEND} {rg.HOME}{T}"),
    ("h11_delivered", "messages", "Delivered (receipt)", "נמסרה (אישור)",
     f"{B} m17lq:full m17apps:report,N0PEER m17apps:msg,N0PEER,QSL? {rg.SEND} {rg.HOME}{T}"),
    ("h12_weak", "signal", "Weak signal", "אות חלש", f"{B} {HEARD} rssi:-114 m17rx:4X1ABC,ALL,3,voice wait:1500"),
    ("h13_strong", "signal", "Strong signal", "אות חזק", f"{B} {HEARD} rssi:-64 m17rx:4X1ABC,ALL,3,voice wait:1500"),
    ("h14_nosig", "signal", "No signal reading", "אין קריאת אות", f"{B} {HEARD} rssi:0 wait:1000{T}"),
    ("h15_sleep", "status", "Battery saving (RX sleep)", "חיסכון בסוללה", f"{B} rxsleep:on wait:1000{T}"),
    ("h16_gps_search", "status", "GPS on, no fix", "GPS פעיל ללא קיבוע", f"{B} {HEARD} gps:search wait:1000{T}"),
    ("h17_gps_fix", "status", "GPS fix (simulated)", "קיבוע GPS (מדומה)", f"{B} {HEARD} gps:fix wait:1000{T}"),
    ("h18_long_name", "status", "Long channel name", "שם ערוץ ארוך",
     f"{B} chname:Repeater_Haifa_Carmel_North_Link_438.725 wait:1000{T}"),
    ("h19_long_call", "status", "Long callsign received", "אות קריאה ארוך",
     f"{B} rssi:-80 m17rx:4X1ABCDEF,ALL,3,voice wait:1500"),
    ("h20_mixed", "status", "Mixed Hebrew and English", "עברית ואנגלית",
     f"{B} chname:ממסר_Carmel_438.725 m17apps:report,4X1ABC m17apps:msg,4X1ABC,QSL_תודה_על_ה-QSO_ב-438.725 wait:1000{T}"),
]
G19 = {g[0]: g for g in ms.GALLERY19B}


def chats(gid, group, en, he, kind="impl"):
    _, title, k, _, script, check = G19[gid]
    return (f"m_{gid}", group, en or title, he, (script + " " + check).strip(), "concept" if k == "concept" else kind)


MESSENGER = [
    chats("01-list-everyone", "chats", "Chats: broadcasts in Everyone", "צ'אטים: שידורים תחת 'כולם'"),
    chats("04-direct-chat", "thread", "Message thread (direct)", "שרשור הודעות (ישיר)"),
    chats("12-hebrew-chat", "thread", "Hebrew thread", "שרשור בעברית"),
    chats("05-info-broadcast", "details", "Message details: broadcast", "פרטי הודעה: שידור"),
    chats("06-info-direct", "details", "Message details: direct", "פרטי הודעה: ישירה"),
    chats("20-quick-he", "quick", "Quick replies (Hebrew)", "תשובות מהירות (עברית)"),
    chats("21-quick-en", "quick", "Quick replies (English)", "תשובות מהירות (אנגלית)"),
    chats("22-quick-preview", "quick", "Quick reply actions", "פעולות תשובה מהירה"),
    chats("13-search-final", "search", "Hebrew search (final letter)", "חיפוש בעברית (אות סופית)"),
    chats("15-search-en", "search", "English search", "חיפוש באנגלית"),
    chats("28-empty", "empty", "Chats, empty", "צ'אטים, ריק"),
    chats("30-failed", "error", "Error: send failed", "שגיאה: השליחה נכשלה"),
    chats("31-uncertain", "error", "Delivery unknown", "מסירה לא ידועה"),
    chats("08-info-after-restart", "storage", "After a restart (simulated)", "אחרי הפעלה מחדש (מדומה)",
          "synthetic-state"),
    chats("07-info-not-recorded", "storage", "Older record: destination not recorded", "רשומה ישנה: יעד לא נרשם",
          "synthetic-state"),
    chats("19-draft", "storage", "Draft kept (RAM, simulated)", "טיוטה נשמרה (RAM, מדומה)", "synthetic-state"),
]
COMPARE = ["h01_idle", "h02_rx", "h08_incoming", "h09_broadcast", "h10_sent", "h04_fm"]
LIGHT = ["h01_idle", "h02_rx", "h08_incoming", "h20_mixed", "m_01-list-everyone", "m_12-hebrew-chat"]


def run(cmd, cwd, env=None):
    r = subprocess.run(cmd, cwd=cwd, shell=True, capture_output=True, text=True, errors="replace", env=env)
    return r.returncode, (r.stdout + r.stderr)


def build_all(host: pathlib.Path, bindir: pathlib.Path):
    bindir.mkdir(parents=True, exist_ok=True)
    rc, out = run(f"sh {ROOT}/firmware/scripts/sync_tree.sh {host.parent.parent}", ROOT)
    if rc:
        sys.exit(out)
    for bid, (_, var) in BUILDS.items():
        for lang in ("en", "he"):
            rc, out = run(f"make -s -B uiSimDM32 {var} {COMMON}" + (f" {HE}" if lang == "he" else ""), host)
            if rc:
                sys.exit(f"build {bid} {lang} failed:\n{out[-3000:]}")
            shutil.move(str(host / "uiSimDM32"), str(bindir / f"{bid}_{lang}"))


def font(size):
    for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/dejavu/DejaVuSans.ttf"):
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--tree", default=os.environ.get("M17LINK_FW_TREE", str(ROOT / "firmware/_work/pr")))
    ap.add_argument("--out", default=str(ROOT / "docs/development/ui-previews/phase25-1"))
    ap.add_argument("--no-build", action="store_true")
    a = ap.parse_args()
    host = pathlib.Path(a.tree).resolve() / "tests" / "host"
    out = pathlib.Path(a.out)
    bindir = host / "out" / "p25-1"
    if not a.no_build:
        build_all(host, bindir)
    for d in ("png", "x3", "sheets"):
        shutil.rmtree(out / d, ignore_errors=True)
        (out / d).mkdir(parents=True)
    shots = []

    def shot(sid, group, en, he, script, kind, bid, lang, theme):
        pid = f"{bid}_{lang}_{theme}_{sid}"
        full = (f"theme:{theme} " if theme != "dark" else "") + script
        p = out / "png" / f"{pid}.png"
        rc, txt = run(f"{bindir}/{bid}_{lang} --geom 240x320 --map D --scale 1 --script {shlex.quote(full)} "
                      f"--out {p}", host, {**os.environ, "UI_LANG": lang})
        ok = rc == 0 and p.exists()
        if p.exists():
            im = Image.open(p)
            im.resize((im.width * 3, im.height * 3), Image.NEAREST).save(out / "x3" / f"{pid}.png")
        shots.append({"id": pid, "state": sid, "group": group, "design": BUILDS[bid][0], "msg_v2": bid.endswith("v2"),
                      "lang": lang, "theme": theme, "kind": kind, "title_en": en, "title_he": he, "script": full,
                      "check": "PASS" if ok else "FAIL", "log": "" if ok else txt[-600:],
                      "make": f"make uiSimDM32 {BUILDS[bid][1]} {COMMON}" + (f" {HE}" if lang == "he" else ""),
                      "sha256": hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None})
        print(f"{'PASS' if ok else 'FAIL'} {pid}", flush=True)

    for sid, group, en, he, script in HOME:
        for lang in ("en", "he"):
            shot(sid, group, en, he, script, "impl", "e3_v2", lang, "dark")
    for sid, group, en, he, script, kind in MESSENGER:
        for lang in ("en", "he"):
            shot(sid, group, en, he, script, kind, "e3_v2", lang, "dark")
    hs = {h[0]: h for h in HOME}
    ms_ = {m[0]: m for m in MESSENGER}
    for sid in COMPARE:
        _, group, en, he, script = hs[sid]
        for bid in ("d_v2", "e_v2", "e3_v1"):
            for lang in ("en", "he"):
                shot(sid, "compare", en, he, script, "impl", bid, lang, "dark")
    for sid in LIGHT:
        if sid in hs:
            _, group, en, he, script = hs[sid]
            kind = "impl"
        else:
            _, group, en, he, script, kind = ms_[sid]
        for lang in ("en", "he"):
            shot(sid, "light", en, he, script, kind, "e3_v2", lang, "light")

    def png(s):
        return out / "png" / f"{s['id']}.png"

    def sheet(cells, cols, title):
        w, h, pad, cap, top = 240, 320, 14, 30, 58
        rows = (len(cells) + cols - 1) // cols
        im = Image.new("RGB", (pad + cols * (w + pad), top + rows * (h + cap + pad)), (24, 24, 24))
        d = ImageDraw.Draw(im)
        d.text((pad, 8), title, fill=(235, 235, 235), font=font(18))
        d.text((pad, 32), "SIMULATION: uiSim, integrated Phase 25.1 sources, synthetic data, 240x320 native. "
                          "Not a radio measurement.", fill=(160, 160, 160), font=font(12))
        for k, (p, label) in enumerate(cells):
            x, y = pad + (k % cols) * (w + pad), top + (k // cols) * (h + cap + pad)
            if p.exists():
                im.paste(Image.open(p).convert("RGB"), (x, y))
            d.text((x, y + h + 4), label[:38], fill=(200, 200, 200), font=font(12))
        return im

    pages = []
    by = {(s["state"], s["design"], s["msg_v2"], s["lang"], s["theme"]): s for s in shots}
    for sid in COMPARE:
        cells = []
        for lang in ("en", "he"):
            for design, v2, lab in (("D", True, "D + V2"), ("E", True, "E + V2"), ("E.3", False, "E.3 (V2 off)"),
                                    ("E.3", True, "E.3 + V2")):
                s = by.get((sid, design, v2, lang, "dark"))
                if s:
                    cells.append((png(s), f"{lab} {lang}"))
        im = sheet(cells, 4, f"Compare: {hs[sid][2]}")
        im.save(out / "sheets" / f"compare_{sid}.png")
        pages.append(im)
    for grp in ("home", "messages", "signal", "status", "chats", "thread", "details", "quick", "search", "empty",
                "error", "storage", "light"):
        sel = [s for s in shots if s["group"] == grp and (grp == "light" or s["design"] == "E.3")]
        if not sel:
            continue
        for i in range(0, len(sel), 8):
            im = sheet([(png(s), f"{s['state']} {s['lang']}{' ' + s['theme'] if grp == 'light' else ''}"
                         + (" [CONCEPT]" if s["kind"] == "concept" else " [SYNTH]" if s["kind"] == "synthetic-state" else ""))
                        for s in sel[i:i + 8]], 4, f"E.3 + Messenger V2: {grp}")
            im.save(out / "sheets" / f"{grp}_{i // 8 + 1}.png")
            pages.append(im)
    pages[0].save(out / "GALLERY.pdf", save_all=True, append_images=pages[1:], resolution=96)

    commit = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"], capture_output=True,
                            text=True).stdout.strip()
    man = {"phase": "25.1", "evidence": "SIMULATION (uiSim), SYNTHETIC data", "commit": commit,
           "tree": subprocess.run(["git", "-C", str(host.parent.parent), "rev-parse", "HEAD"], capture_output=True,
                                  text=True).stdout.strip(),
           "screens": shots, "passed": sum(s["check"] == "PASS" for s in shots), "total": len(shots)}
    (out / "manifest.json").write_text(json.dumps(man, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    (out / "results.json").write_text(json.dumps({"passed": man["passed"], "total": man["total"]}) + "\n")

    def b64(p):
        return "data:image/png;base64," + base64.b64encode(p.read_bytes()).decode() if p.exists() else ""

    css = ("body{font:14px system-ui,sans-serif;margin:1em;background:#fafafa;color:#111}@media(prefers-color-scheme:dark)"
           "{body{background:#161616;color:#eee}}figure{display:inline-block;margin:6px;vertical-align:top;width:250px}"
           "img{image-rendering:pixelated;border:1px solid #888}figcaption{font-size:12px}.bad{color:#c00}"
           ".tag{font-size:11px;padding:1px 4px;border:1px solid #999;border-radius:3px;margin-inline-start:4px}")
    parts = [f"<!doctype html><html lang='en'><meta charset='utf-8'><title>Phase 25.1 combined UI gallery</title>"
             f"<style>{css}</style><h1>Phase 25.1 combined UI gallery / גלריית ממשק משולבת</h1>"
             f"<p><b>SIMULATION</b>: every picture was drawn by the integrated radio UI code (commit {commit}) in "
             "RadioFoundry's host simulator with SYNTHETIC data. Nothing was measured on a radio. [SYNTH] marks "
             "simulated storage states (restart, older record, draft in RAM); no flash is written. "
             f"{man['passed']}/{man['total']} screens rendered with their checks passing.</p>"
             "<p dir='rtl' lang='he'><b>סימולציה</b>: כל תמונה צוירה בקוד הממשק המשולב בסימולטור, עם נתונים סינתטיים. "
             "לא נמדד דבר על מכשיר.</p>"]
    groups = {}
    for s in shots:
        groups.setdefault(s["group"], []).append(s)
    for g, ss in groups.items():
        parts.append(f"<h2>{html.escape(g)}</h2>")
        for s in ss:
            tag = {"concept": "CONCEPT", "synthetic-state": "SYNTH"}.get(s["kind"], "")
            parts.append(f"<figure><img width=240 height=320 src='{b64(png(s))}' alt='{html.escape(s['id'])}'>"
                         f"<figcaption><b>{html.escape(s['title_en'])}</b>{'<span class=tag>' + tag + '</span>' if tag else ''}"
                         f"<br><span dir='rtl' lang='he'>{html.escape(s['title_he'])}</span><br>{s['design']}"
                         f"{' + V2' if s['msg_v2'] else ' (V2 off)'}, {s['lang']}, {s['theme']}"
                         f"{'' if s['check'] == 'PASS' else ' <span class=bad>CHECK FAILED</span>'}</figcaption></figure>")
    (out / "GALLERY.html").write_text("\n".join(parts) + "</html>\n", encoding="utf-8")

    data = {s["id"]: b64(out / "x3" / f"{s['id']}.png") for s in shots}
    meta = [{k: s[k] for k in ("id", "state", "design", "msg_v2", "lang", "theme", "kind", "title_en", "title_he",
                               "check")} for s in shots]
    sel = ("<!doctype html><html lang='en'><meta charset='utf-8'><title>Phase 25.1 screen selector</title>"
           f"<style>{css}select{{margin:4px}}</style><h1>Screen selector / בורר מסכים (SIMULATION)</h1>"
           "<label>Screen <select id=st></select></label><label>Design <select id=ds></select></label>"
           "<label>Language <select id=lg><option>en<option>he</select></label>"
           "<label>Theme <select id=th><option>dark<option>light</select></label>"
           "<div id=v></div><script>const M=" + json.dumps(meta, ensure_ascii=False) + ";const D=" + json.dumps(data) +
           ";const $=i=>document.getElementById(i);const u=(a)=>[...new Set(a)];"
           "u(M.map(m=>m.state)).forEach(s=>$('st').add(new Option(s)));"
           "u(M.map(m=>m.design+(m.msg_v2?' + V2':' (V2 off)'))).forEach(s=>$('ds').add(new Option(s)));"
           "function show(){const d=$('ds').value;const m=M.find(m=>m.state==$('st').value&&(m.design+(m.msg_v2?' + V2':' (V2 off)'))==d"
           "&&m.lang==$('lg').value&&m.theme==$('th').value);$('v').innerHTML=m?`<p><b>${m.title_en}</b> / "
           "<span dir=rtl>${m.title_he}</span> [${m.kind}] check ${m.check}</p><img width=720 height=960 src='${D[m.id]}'>`"
           ":'<p>not rendered for this combination</p>'}['st','ds','lg','th'].forEach(i=>$(i).onchange=show);"
           "$('ds').value='E.3 + V2';show();</script></html>\n")
    (out / "SELECTOR.html").write_text(sel, encoding="utf-8")
    print(f"{man['passed']}/{man['total']} screens; written {out}")
    return 0 if man["passed"] == man["total"] else 1


if __name__ == "__main__":
    sys.exit(main())
