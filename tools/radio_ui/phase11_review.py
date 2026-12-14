#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Phase 11 visual review package (docs/development/ui-previews/phase11/review/).

Every picture is drawn by the radio's own UI code in uiSim (tests/host of the RadioFoundry tree with the overlays),
240x320, DM32 key map. Stations, messages and link-quality values are simulator fixtures: nothing here was measured on
a radio. Writes:
  review/<id>.png              native 240x320
  review/4x/<id>.png           the same, 4x, nearest neighbour (for reading on a large screen)
  review/before_after/*.png    Phase 10 head (phase11/baseline/review, affdf56) beside Phase 11, same keys
  review/sheet_<category>.png  one contact sheet per category
  review/manifest.json         id, category, English and Hebrew titles, build, keys, note, sha256
  review/RADIO_UI_REVIEW.pdf   every sheet
  RADIO_UI_REVIEW.html         offline gallery (images inline, no network), Hebrew and English labels
  tools/radio_ui/phase11_review.py [RF_TREE]      default firmware/_work/pr
"""
import base64
import hashlib
import html
import json
import os
import shutil
import sys

from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import session3_review as s3  # noqa: E402  (run, sh, font, sheet; its paths are not used)

ROOT = s3.ROOT
HOST = s3.HOST
OUT_DIR = os.path.join(ROOT, "docs", "development", "ui-previews", "phase11")
OUT = os.path.join(OUT_DIR, "review")
BEFORE = os.path.join(OUT_DIR, "baseline", "review")
BIN = os.path.join(HOST, "out", "p11review")

P11 = "M17L_SPLASH_MIN=1"
HE = "UI_LANG=he UI_LANG_DEFAULT=he"
BUILDS = {
    "d": ("uiSimDM32", f"M17L_HOME=4 {P11}"),                  # m17link-integration's look, English
    "d_he": ("uiSimDM32", f"M17L_HOME=4 {P11} {HE}"),          # the same, Hebrew chosen
    "e": ("uiSimDM32", f"M17L_HOME=5 {P11}"),                  # m17link-experimental (Home E)
    "e_he": ("uiSimDM32", f"M17L_HOME=5 {P11} {HE}"),
    "d_kb": ("uiSimDM32", f"M17L_HOME=4 {P11} M17L_LAYOUT=1"),  # keypad B
    "noux": ("uiSimDM32", f"M17L_HOME=4 {P11} M17L_MSG_UX=0"),  # without the Phase 11 messaging changes
    "vmsg": ("uiSimVmsg", f"M17L_HOME=4 {P11}"),               # the voice message screen (simulator only)
}
COMMON = ("uiSim (tests/host, RadioFoundry tree with overlays 0001-0306), --geom 240x320 --map D --scale 1. "
          "Builds: see 'builds'. Data are simulator fixtures (m17apps:, m17lq:, m17host:); the peer N0PEER answers "
          "receipts, 4X1ABC does not. Nothing here is a radio measurement.")

M17 = "m17 dlmode:m17 m17tx:3,M17-M17_A"
MSGS = ("m17apps:msg,4X1ABC,הגעתי_לנקודה,_ממתין_ליד_השער m17apps:sms,4Z5XYZ,Meeting_at_08:30_(גבעה_3) "
        "m17apps:msg,4X1ABC,סוללה_85%_ומיקום_נשלח m17apps:report,4X1ABC")
STATE = f"{M17} m17lq:full {MSGS} wait:4000"
CONV = "ok 8" + " down" * 9 + " ok"          # Messages > Conversations with MSGS in the inbox (5 rows + 4)
# A quick reply sent from a conversation: Messages > Conversations > the station > Reply > Quick reply > first
SEND = "wait:400 ok 8 down down down down down down down ok ok down ok down ok down down down down ok wait:2000"
DELIV = f"m17lq:full m17apps:report,N0PEER m17apps:msg,N0PEER,QSL? {SEND}"
AWAIT = f"m17lq:full m17apps:report,4X1ABC m17apps:msg,4X1ABC,QRV {SEND}"
THREAD = "long:back ok 8 down down down down down down down ok ok"
WRITE = "ok 8 ok 8 8 8 wait:1100 5 5 5 wait:1100 3 3 3 wait:1100 6 wait:1100"

CATEGORIES = [
    ("boot", "Boot splash", "מסך פתיחה"),
    ("home_d", "Home D (integration)", "בית D (אינטגרציה)"),
    ("home_e", "Home E (experimental)", "בית E (ניסיוני)"),
    ("home_he", "Home in Hebrew", "בית בעברית"),
    ("menus", "Menus", "תפריטים"),
    ("menus_he", "Menus in Hebrew", "תפריטים בעברית"),
    ("inbox", "Messages and inbox", "הודעות ותיבת דואר"),
    ("conversations", "Conversations", "שיחות"),
    ("thread", "A conversation's thread", "שרשור שיחה"),
    ("delivery", "Delivery status", "מצב מסירה"),
    ("read", "Reading a message", "קריאת הודעה"),
    ("editor_a", "Editor, keypad A", "עורך, מקלדת A"),
    ("editor_b", "Editor, keypad B", "עורך, מקלדת B"),
    ("drafts", "Drafts and discard", "טיוטות ומחיקה"),
    ("quick", "Quick replies", "תשובות מהירות"),
    ("notices", "Notifications", "התראות"),
    ("linkq", "Link quality", "איכות קישור"),
    ("host", "Computer link and DATA ONLY", "קישור מחשב ו-DATA ONLY"),
    ("voice", "Voice messages (simulation)", "הודעות קוליות (הדמיה)"),
    ("settings", "Messages settings", "הגדרות הודעות"),
]

SHOTS = []


def shot(i, cat, en, he, build, script, note="", before=None):
    SHOTS.append({"id": i, "category": cat, "title_en": en, "title_he": he, "build": build, "script": script,
                  "note": note, "before": before})


shot("splash", "boot", "Splash: badge and signature", "פתיחה: סמל וחתימה", "d", "splash",
     "CONFIG_M17LINK_SPLASH_MIN (overlay 0303), badge 84 px.", "splash")
shot("home_d_m17", "home_d", "Home D, M17 channel", "בית D, ערוץ M17", "d", STATE, "", "home_d_m17")
shot("home_d_fm", "home_d", "Home D, FM channel", "בית D, ערוץ FM", "d", f"down m17lq:full {MSGS} wait:4000", "",
     "home_d_fm")
shot("home_d_dmr", "home_d", "Home D, DMR channel", "בית D, ערוץ DMR", "d", f"m17lq:full {MSGS} wait:4000", "",
     "home_d_dmr")
shot("home_e_m17", "home_e", "Home E, M17 channel", "בית E, ערוץ M17", "e", STATE,
     "Signal now, the last station with its average (simulator fixture m17lq:full).", "home_d_m17")
shot("home_e_awaiting", "home_e", "Home E, my message awaiting receipt", "בית E, ההודעה שלי ממתינה לאישור", "e",
     f"{AWAIT} long:back", "4X1ABC does not answer receipts in the simulator.")
shot("home_e_delivered", "home_e", "Home E, my message delivered", "בית E, ההודעה שלי נמסרה", "e",
     f"{DELIV} long:back", "N0PEER's receipt arrived (simulated).")
shot("home_e_unknown", "home_e", "Home E, delivery unknown", "בית E, מסירה לא ידועה", "e",
     f"{AWAIT} wait:121000 long:back", "Two minutes without a receipt: never shown as delivered.")
shot("home_d_he", "home_he", "Home D in Hebrew", "בית D בעברית", "d_he", STATE, "", "he_home_d")
shot("home_e_he", "home_he", "Home E in Hebrew", "בית E בעברית", "e_he", STATE,
     "Home E draws dBm values apart from their labels, so the minus sign stays before the digits.", "he_home_d")
shot("hub", "menus", "Main menu (Hub)", "תפריט ראשי", "d", "ok", "", "hub")
shot("tools", "menus", "Tools", "כלים", "d", "ok 6", "", "tools")
shot("m17apps", "menus", "M17 Apps & Link", "יישומי M17 וקישור", "d", "ok 6 0", "", "m17apps")
shot("settings_menu", "menus", "Settings", "הגדרות", "d", "ok down down down down down down ok", "", "settings")
shot("he_hub", "menus_he", "Main menu in Hebrew", "תפריט ראשי בעברית", "d_he", "ok", "", "he_hub")
shot("he_settings", "menus_he", "Settings in Hebrew", "הגדרות בעברית", "d_he", "ok down down down down down down ok",
     "", "he_settings")
shot("he_display", "menus_he", "Display and language in Hebrew", "תצוגה ושפה בעברית", "d_he",
     "ok down down down down down down ok down ok", "", "he_display")
shot("he_m17apps", "menus_he", "M17 Apps & Link in Hebrew", "יישומי M17 וקישור בעברית", "d_he", "ok 6 0", "",
     "m17apps")
shot("inbox", "inbox", "Messages", "הודעות", "d", f"{MSGS} ok 8", "Inbox rows, then Conversations.", "inbox")
shot("he_inbox", "inbox", "Messages in Hebrew", "הודעות בעברית", "d_he", f"{MSGS} ok 8", "", "he_msgs")
shot("inbox_noux", "inbox", "Messages without the Phase 11 messaging (MSG_UX off)", "הודעות בלי שינויי Phase 11",
     "noux", f"{MSGS} ok 8", "CONFIG_M17LINK_MSG_UX=n: the Phase 10 list.")
shot("conv", "conversations", "Conversations, by station", "שיחות לפי תחנה", "d", f"{MSGS} {CONV}",
     "One row a station, newest first, with its unread count.")
shot("he_conv", "conversations", "Conversations in Hebrew", "שיחות בעברית", "d_he", f"{MSGS} {CONV}")
shot("thread", "thread", "4X1ABC's thread", "השרשור של 4X1ABC", "d", f"{MSGS} {CONV} ok",
     "Reply, Quick reply, then the messages oldest first.")
shot("he_thread", "thread", "Thread in Hebrew", "שרשור בעברית", "d_he", f"{MSGS} {CONV} ok")
shot("deliv_awaiting", "delivery", "Thread: awaiting receipt", "שרשור: ממתין לאישור", "d", f"{AWAIT} {THREAD}")
shot("deliv_delivered", "delivery", "Thread: delivered (receipt received)", "שרשור: נמסר (התקבל אישור)", "d",
     f"{DELIV} {THREAD}", "DELIVERED only after a receipt.")
shot("deliv_unknown", "delivery", "Thread: delivery unknown", "שרשור: מסירה לא ידועה", "d",
     f"{AWAIT} wait:121000 {THREAD}", "After 2 minutes without a receipt; nothing is sent again by itself.")
shot("he_deliv_unknown", "delivery", "Delivery unknown in Hebrew", "מסירה לא ידועה בעברית", "d_he",
     f"{AWAIT} wait:121000 {THREAD}")
shot("read_he", "read", "A Hebrew message", "הודעה בעברית", "d", f"{MSGS} ok 8 down down down down down down ok", "",
     "read_he")
shot("read_mixed", "read", "Mixed Hebrew and Latin", "עברית ולטינית", "d",
     f"{MSGS} ok 8 down down down down down down down ok", "", "read_mixed")
shot("he_read", "read", "Reading in Hebrew", "קריאה בעברית", "d_he", f"{MSGS} ok 8 down down down down down down ok")
shot("write_a", "editor_a", "Write after typing שלום, keypad A", "כתיבה אחרי שלום, מקלדת A", "d", f"{WRITE} ok",
     "To, Text, Deliver, Send; bytes used and left.", "write")
shot("editor_a", "editor_a", "Editor, keypad A, a letter open", "עורך, מקלדת A, אות פתוחה", "d",
     "ok 8 ok 8 8 8 wait:1100 5 5 5 wait:1100 3 3",
     "The open key's letters with the current one marked; the language indicator in the title.")
shot("he_editor_a", "editor_a", "Editor in Hebrew", "עורך בעברית", "d_he", "ok 8 ok 8 8 8 wait:1100 5 5 5")
shot("editor_b", "editor_b", "Editor, keypad B (phone)", "עורך, מקלדת B (טלפון)", "d_kb", "ok 8 ok 2 2 wait:1100 3",
     "Keypad B: the phone layout.")
shot("draft_restored", "drafts", "Draft kept after Home and restored", "טיוטה נשמרה אחרי בית ושוחזרה", "d",
     f"{WRITE} ok long:back ok 8 ok", "A held Back (the global Home shortcut) keeps the text; Write restores it.")
shot("discard_ask", "drafts", "Discard asks first", "מחיקה שואלת קודם", "d",
     f"{WRITE} ok wait:300 down down down down down ok", "One Select only asks; the second discards.")
shot("quick", "quick", "Quick replies", "תשובות מהירות", "d", "ok 8 down ok", "", "quick")
shot("quick_actions", "quick", "Actions on my reply", "פעולות על תשובה שלי", "d",
     "ok 8 down ok down down down down down down down down down down ctx", "", "quick_actions")
shot("quick_restore_ask", "quick", "Restore asks first", "שחזור שואל קודם", "d",
     "ok 8 down ok down down down down down down down down down down ctx down down down down ok",
     "One Select only asks; the second replaces my replies.")
shot("he_quick", "quick", "Quick replies in Hebrew", "תשובות מהירות בעברית", "d_he", "ok 8 down ok", "", "he_quick")
shot("ntf_incoming", "notices", "Pop-up: incoming message", "חלונית: הודעה נכנסת", "d",
     f"{M17} wait:500 m17apps:msg,4X1ABC,הגעתי_לנקודה", "", "ntf_incoming")
shot("ntf_list", "notices", "Notification list, merged", "רשימת התראות, מאוחדת", "d",
     "m17host:host m17apps:msg,4X1ABC,א m17apps:msg,4X1ABC,ב m17host:xfer ok 8 up up up ok",
     "Two messages from one station within 10 s are one line counted 2x.", "ntf_list")
shot("he_ntf_list", "notices", "Notifications in Hebrew", "התראות בעברית", "d_he",
     "m17host:host m17apps:msg,4X1ABC,א m17apps:msg,4X1ABC,ב m17host:xfer ok 8 up up up ok", "", "he_notices")
shot("linkq", "linkq", "Link quality: stations with age", "איכות קישור: תחנות וגיל", "d",
     f"m17lq:full {MSGS} ok 8 up up ok", "Simulator fixture m17lq:full; each row ends with how old it is.", "linkq")
shot("linkq_station", "linkq", "Link quality: one station", "איכות קישור: תחנה", "d",
     f"m17lq:full {MSGS} ok 8 up up ok ok", "", "linkq_station")
shot("linkq_partial", "linkq", "Link quality: partial", "איכות קישור: חלקי", "d",
     f"m17lq:partial {MSGS} ok 8 up up ok down ok", "Only RSSI valid: the rest says 'not reported'.", "linkq_partial")
shot("linkq_none", "linkq", "Link quality: nothing measured", "איכות קישור: אין נתונים", "d",
     f"{MSGS} ok 8 up up ok ok", "Nothing is estimated.", "linkq_none")
shot("he_linkq", "linkq", "Link quality in Hebrew", "איכות קישור בעברית", "d_he",
     f"m17lq:full {MSGS} ok 8 up up ok ok", "", "he_linkq")
shot("host_idle", "host", "Computer link: TX idle", "קישור מחשב: שידור פנוי", "d", "m17host:host m17host:txidle ok 6 0",
     "Simulator values (m17host:txidle).", "tx_idle")
shot("host_busy", "host", "Computer link: stream on air", "קישור מחשב: זרם בשידור", "d",
     "m17host:host m17host:txbusy ok 6 0", "Simulator values (m17host:txbusy).", "tx_busy")
shot("host_inhibit", "host", "TX inhibit", "חסימת שידור", "d", "m17host:host m17host:inhibit ok 6 0",
     "Simulator values: every TX refused.", "tx_inhibit")
shot("he_host", "host", "Computer link in Hebrew", "קישור מחשב בעברית", "d_he", "m17host:host m17host:txbusy ok 6 0")
shot("vmsg", "voice", "Voice messages (simulation)", "הודעות קוליות (הדמיה)", "vmsg",
     "ok 8 up ok expect:screen=m17a-vmsg-sim", "Simulator only: no audio is recorded or played; no image has it.")
shot("vmsg_full", "voice", "Voice store filled, a message cut", "האחסון מלא, הודעה נקטעה", "vmsg",
     "ok 8 up ok ok ok ok ok ok", "Simulated frames: 6144-byte pool, the last message marked cut.")
shot("msg_settings", "settings", "Messages settings", "הגדרות הודעות", "d", "ok 8 down down down down ok",
     "Sharing and receipts, keypad, final letters, notifications.", "msg_settings")
shot("he_msg_settings", "settings", "Messages settings in Hebrew", "הגדרות הודעות בעברית", "d_he",
     "ok 8 down down down down ok")


def build_all():
    os.makedirs(BIN, exist_ok=True)
    for name, (target, var) in BUILDS.items():
        s3.run(f"make -s -B {target} {var}", HOST)
        shutil.move(os.path.join(HOST, target), os.path.join(BIN, name))


def sha(p):
    with open(p, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def take_all():
    shutil.rmtree(OUT, ignore_errors=True)
    for d in ("", "4x", "before_after"):
        os.makedirs(os.path.join(OUT, d), exist_ok=True)
    for m in SHOTS:
        png = os.path.join(OUT, m["id"] + ".png")
        s3.run(f"{BIN}/{m['build']} --geom 240x320 --map D --scale 1 --script {s3.sh(m['script'])} --out {png}", HOST)
        im = Image.open(png)
        im.resize((im.width * 4, im.height * 4), Image.NEAREST).save(os.path.join(OUT, "4x", m["id"] + ".png"))
        m["make"] = f"make {BUILDS[m['build']][0]} {BUILDS[m['build']][1]}"
        m["sha256"] = sha(png)
        if m["before"] and os.path.exists(os.path.join(BEFORE, m["before"] + ".png")):
            ba = before_after(m)
            m["before_after"] = os.path.relpath(ba, OUT)


def before_after(m):
    """Phase 10 head (baseline) beside Phase 11, same keys where the screen still exists"""
    w, h, top, pad = 240, 320, 44, 12
    im = Image.new("RGB", (pad * 3 + w * 2, top + h + pad), (24, 24, 24))
    d = ImageDraw.Draw(im)
    d.text((pad, 6), m["title_en"], fill=(230, 230, 230), font=s3.font(14))
    d.text((pad, 24), "Phase 10 (affdf56)", fill=(170, 170, 170), font=s3.font(12))
    d.text((pad * 2 + w, 24), "Phase 11", fill=(170, 170, 170), font=s3.font(12))
    im.paste(Image.open(os.path.join(BEFORE, m["before"] + ".png")).convert("RGB"), (pad, top))
    im.paste(Image.open(os.path.join(OUT, m["id"] + ".png")).convert("RGB"), (pad * 2 + w, top))
    p = os.path.join(OUT, "before_after", m["id"] + ".png")
    im.save(p)
    return p


def sheets():
    pages = []
    for cat, en, he in CATEGORIES:
        items = [m for m in SHOTS if m["category"] == cat]
        sh = s3.sheet([(os.path.join(OUT, m["id"] + ".png"), m["id"]) for m in items], 5, f"{en}")
        sh.save(os.path.join(OUT, f"sheet_{cat}.png"))
        pages.append(sh)
    ba = [m for m in SHOTS if m.get("before_after")]
    for k in range(0, len(ba), 4):
        row = [Image.open(os.path.join(OUT, m["before_after"])) for m in ba[k:k + 4]]
        page = Image.new("RGB", (row[0].width * 2, row[0].height * 2), (24, 24, 24))
        for j, r in enumerate(row):
            page.paste(r, ((j % 2) * r.width, (j // 2) * r.height))
        pages.append(page)
    pages[0].save(os.path.join(OUT, "RADIO_UI_REVIEW.pdf"), save_all=True, append_images=pages[1:], resolution=96)


def page():
    def b64(p):
        with open(p, "rb") as f:
            return base64.b64encode(f.read()).decode()

    css = ("body{font-family:system-ui,sans-serif;background:#111;color:#ddd;margin:24px}"
           "section{display:flex;flex-wrap:wrap;gap:18px;align-items:flex-start}"
           "figure{margin:0;max-width:250px}img{width:240px;image-rendering:pixelated;border:1px solid #444}"
           "figcaption{font-size:13px}.he{display:block;direction:rtl;text-align:right;font-weight:600}"
           "details{font-size:11px;color:#999}code{white-space:pre-wrap;word-break:break-all}"
           "p.note{max-width:900px;color:#aaa}nav a{color:#9cf;margin-right:10px}img.ba{width:504px}")
    out = ["<!DOCTYPE html>", "<!-- SPDX-License-Identifier: MIT -->", '<html lang="en"><head><meta charset="utf-8">',
           "<title>DM32-M17-Link radio UI review, Phase 11</title>", f"<style>{css}</style></head><body>",
           "<h1>DM32-M17-Link radio UI review, Phase 11</h1>",
           '<h1 class="he">סקירה חזותית של ממשק המכשיר — Phase 11</h1>',
           f'<p class="note">{len(SHOTS)} screens in {len(CATEGORIES)} categories, drawn by the radio\'s own UI code in '
           "uiSim. Simulated data: stations, messages, link quality and computer-link values are fixtures. Nothing "
           "here was measured on a radio. This page loads nothing from the network.</p>",
           '<p class="note he">כל תמונה צוירה בקוד הממשק של המכשיר עצמו בסימולטור. הנתונים מדומים: תחנות, הודעות, '
           "איכות קישור ומצב קישור המחשב. שום ערך כאן לא נמדד במכשיר.</p>",
           f'<p class="note"><code>{html.escape(COMMON)}</code></p><nav>']
    out += [f'<a href="#{c}">{html.escape(en)}</a>' for c, en, _ in CATEGORIES] + ['<a href="#ba">Before / after</a></nav>']
    for cat, en, he in CATEGORIES:
        out.append(f'<h2 id="{cat}">{html.escape(en)} <span class="he">{html.escape(he)}</span></h2><section>')
        for m in [x for x in SHOTS if x["category"] == cat]:
            out.append(
                f'<figure><img src="data:image/png;base64,{b64(os.path.join(OUT, m["id"] + ".png"))}" '
                f'alt="{html.escape(m["title_en"])}"><figcaption><span class="he">{html.escape(m["title_he"])}</span>'
                f'{html.escape(m["title_en"])}. {html.escape(m["note"])}<details><summary>build and keys</summary>'
                f'<code>{html.escape(m["id"])}.png\n{html.escape(m["make"])}\nkeys: {html.escape(m["script"])}'
                "</code></details></figcaption></figure>")
        out.append("</section>")
    out.append('<h2 id="ba">Before / after <span class="he">לפני / אחרי</span></h2>'
               '<p class="note">Left: Phase 10 head (affdf56, docs/development/ui-previews/phase11/baseline). Right: '
               "Phase 11. Same keys where the screen exists in both.</p><section>")
    for m in [x for x in SHOTS if x.get("before_after")]:
        out.append(f'<figure style="max-width:520px"><img class="ba" src="data:image/png;base64,'
                   f'{b64(os.path.join(OUT, m["before_after"]))}" alt="{html.escape(m["id"])}"><figcaption>'
                   f'<span class="he">{html.escape(m["title_he"])}</span></figcaption></figure>')
    out.append("</section></body></html>")
    with open(os.path.join(OUT_DIR, "RADIO_UI_REVIEW.html"), "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")


def main():
    build_all()
    take_all()
    sheets()
    page()
    with open(os.path.join(OUT, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump({"common": COMMON, "simulated": True, "builds": {k: f"{t} {v}" for k, (t, v) in BUILDS.items()},
                   "categories": [{"id": c, "en": en, "he": he} for c, en, he in CATEGORIES], "shots": SHOTS}, f,
                  ensure_ascii=False, indent=1)
    print(f"{len(SHOTS)} screenshots in {len(CATEGORIES)} categories: {OUT}; {OUT_DIR}/RADIO_UI_REVIEW.html")


if __name__ == "__main__":
    main()
