#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Phase 25B visual gallery of the m17link-preview image (docs/development/ui-previews/phase25b/).

SIMULATION with SYNTHETIC data only: RadioFoundry's host simulator (uiSimPreview, overlay 1200) draws every screen at
the radio's 240x320; stations, messages, signal levels and GPS fixes are script fixtures. Nothing touches a radio.

Each screen is drawn in English and Hebrew, dark and light theme, native size and enlarged x3. "Before" images come from
the Phase 25.1 configuration D simulator (uiSimDM32, home E.3 + Messenger V2) built from the base commit's sources, so
the before/after pairs differ only by Phase 25B's changes. Kinds:
  sim      the Preview image as built (default switches)
  option   a real simulator image of a build switch Preview does not turn on (boot concepts B and C, owner art)
  before   the Phase 25.1 image, for comparison
  concept  not built: a drawing of a reserved place (Audio Test, Diagnostics) for the integration session

    python tools/phase25b/render_preview_gallery.py [--tree firmware/_work/pr] [--base origin/develop]

Writes native/, x3/, before/, sheets/, manifest.json, index.html (gallery and selector), before_after.html,
nav_map.html and phase25b_gallery.pdf.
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

from PIL import Image, ImageDraw, ImageFont

ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "development" / "ui-previews" / "phase25b"
B = "m17 dlmode:m17 m17tx:3,ALL"
MIX = ("m17contacts m17apps:msg,MM9PDY,Hello_from_Paddy m17apps:msg,4X1ABC,הגעתי_לנקודה,_ממתין_ליד_השער "
       "m17apps:sms,4Z5XYZ,Meeting_at_08:30_(גבעה_3) m17apps:send,4X1ABC,On_my_way wait:300 "
       "m17apps:send,ALL,Net_check_at_20:00 wait:300")
B2 = "m17apps:bmsg,4X1ABC,Net_check_at_20:00 m17apps:bsms,4Z5XYZ,Copy_all"
LONG = ("m17apps:msg,4X1LNG,פגישה_בשער_3_בשעה_08:30,_להביא_סוללה._Meeting_at_gate_3 "
        "m17apps:msg,4X1LNM,Meeting_at_gate_3_at_08:30_bring_a_spare_battery_and_the_map_please")
QEN = " ".join(f"m17apps:quick,{i},{t}" for i, t in enumerate(("On_my_way", "QRV", "Copy", "Call_me", "Wait_5_min")))
QHE = " ".join(f"m17apps:quick,{i},{t}" for i, t in enumerate(("בדרך", "מוכן", "קיבלתי", "תתקשר", "חכה_5_דקות")))
CH = "ok 8 1"                                  # Home > Hub > M17 > Chats (Preview)
RX = "m17lq:full rssi:-80 m17rx:4Z5XYZ,ALL,3,voice wait:800 m17end wait:500"


def menu_row(n_conv_rows, general):
    return "ctx" + " down" * (n_conv_rows + general) + " ok"


# id, group, title, script (after the base), expectation, kind, before script (None: no before image)
SCREENS = [
    ("home-normal", "Home", "Home: M17 channel, a station heard, normal signal",
     f"m17lq:full m17apps:report,4X1ABC rssi:-95 wait:500", "expect:screen=home", "sim",
     "m17lq:full m17apps:report,4X1ABC rssi:-95 wait:500"),
    ("home-weak", "Home", "Home: weak signal (-117 dBm)", "rssi:-117 wait:500", "expect:shows=-117_dBm", "sim", None),
    ("home-strong", "Home", "Home: strong signal (-62 dBm)", "rssi:-62 wait:500", "expect:shows=-62_dBm", "sim", None),
    ("home-missing", "Home", "Home: no signal reading (shown as --, never a guess)", "rssi:0 wait:500",
     "expect:shows=--_dBm", "sim", None),
    ("home-nobody", "Home", "Home: nothing heard yet", "wait:500", "expect:shows=Nobody_yet", "sim", "wait:500"),
    ("home-receiving", "Home", "Home: receiving now (current reception, not last heard)",
     "rssi:-80 m17rx:4Z5XYZ,ALL,3,voice wait:500", "expect:shows=Receiving", "sim",
     "rssi:-80 m17rx:4Z5XYZ,ALL,3,voice wait:500"),
    ("home-receiving-vd", "Home", "Home: receiving voice + data", "rssi:-80 m17rx:4Z5XYZ,ALL,3,voice-data wait:500",
     "expect:shows=Voice_+_data", "sim", None),
    ("home-lastheard", "Home", "Home: last heard after a call, with its average", RX,
     "expect:shows=Average_from_4Z5XYZ", "sim", RX),
    ("home-lastheard-text", "Home", "Home: last heard from a text (KI-25.1-1)", "m17apps:msg,4X1ABC,QRV wait:3000",
     "expect:shows=4X1ABC", "sim", "m17apps:msg,4X1ABC,QRV wait:3000"),
    ("home-lastheard-old", "Home", "Home: last heard 11 minutes ago (dimmed, no average)", f"{RX} wait:660000",
     "expect:hides=Average", "sim", None),
    ("home-gps", "Home", "Home: GPS fix (UTC clock)", "gps:fix wait:500", "expect:shows=UTC", "sim", None),
    ("home-incoming", "Home", "Home: a message has just arrived", "m17apps:msg,4X1ABC,Radio_check wait:300",
     "expect:shows=1_new", "sim", None),
    ("home-failed", "Errors", "Home: the last message was not sent (channel busy)",
     "m17lq:full m17apps:fail,busy m17apps:send,4X1ABC,Check_in wait:800", "expect:screen=home", "sim", None),
    ("home-1600", "Mode", "Home: M17 mode voice + data 1600 selected", "ok 8 2 long:back wait:300",
     "expect:shows=1600", "sim", None),
    ("m17-menu", "Mode", "M17 screen (Menu > 8)", "ok 8", "expect:screen=m17p-menu", "sim", None),
    ("m17-mode-1600", "Mode", "M17 screen after selecting voice + data 1600", "ok 8 2",
     "expect:m17l_codec=1600", "sim", None),
    ("inbox", "Messenger", "Messages (inbox)", f"{MIX} ok 8 6", "expect:screen=m17a-msgs", "sim", None),
    ("chats", "Messenger", "Chats: conversations", f"{MIX} {B2} {CH}", "expect:screen=m17a-chats", "sim",
     f"{MIX} {B2} ok 8 ctx"),
    ("chats-long", "Messenger", "Chats: long names and previews, both directions", f"{LONG} {CH}",
     "expect:m17a_layout=0", "sim", f"{LONG} ok 8 ctx"),
    ("chat", "Messenger", "A conversation", f"{MIX} {CH} down ok", "expect:screen=m17a-chat", "sim", None),
    ("chat-everyone", "Messenger", "The Everyone conversation (KI-25.1-4)", f"{B2} {CH} ok", "expect:screen=m17a-chat",
     "sim", f"{B2} ok 8 ctx ok"),
    ("details", "Messenger", "Message information", f"{MIX} {CH} ok ok", "expect:screen=m17a-minfo", "sim", None),
    ("actions", "Messenger", "Message actions (reply, copy, delete)", f"{MIX} {CH} ok ctx",
     "expect:screen=m17a-mact", "sim", None),
    ("editor", "Messenger", "Editor: a reply being written", f"{MIX} {CH} ok ctx ok long:5 long:5",
     "expect:screen=m17a-input", "sim", None),
    ("send-confirm", "Messenger", "Write: nothing is sent until Send is selected", f"{MIX} {CH} ok ctx ok long:5 ok",
     "expect:m17a_sends=2", "sim", None),   # the fixture sent two; nothing more
    ("quick-replies", "Messenger", "Quick replies (M17 > 3)", f"{{Q}} ok 8 3", "expect:screen=m17a-qr", "sim", None),
    ("search", "Messenger", "Search results (KI-25.1-5)", f"{MIX} {CH} {menu_row(5, 1)} long:0 long:8 ok",
     "expect:screen=m17a-search", "sim", f"{MIX} ok 8 ctx {menu_row(5, 1)} long:0 long:8 ok"),
    ("failed", "Errors", "A message that was not sent", f"m17apps:fail,busy m17apps:send,4X1ABC,Check_in wait:500 {CH} ok",
     "expect:m17a_cv_ds=FAILED", "sim", None),
    ("delivered", "Messenger", "Delivered (the station's receipt arrived)",
     f"m17apps:send,N0PEER,Receipt_please wait:1500 {CH} ok ok", "expect:screen=*", "sim", None),
    ("stations", "Messenger", "Stations heard (M17 > 4)", f"m17lq:full m17apps:report,4X1ABC {RX} ok 8 4",
     "expect:screen=m17a-stations", "sim", None),
    ("hub", "Menu", "Menu (hub)", "ok", "expect:screen=hub", "sim", None),
    ("settings", "Settings", "Settings", "ok 7", "expect:screen=settings", "sim", None),
    ("display", "Settings", "Settings > Display", "ok 7 2", "expect:screen=group", "sim", None),
    ("language", "Settings", "Settings > Display > Language (highlighted)", "ok 7 2" + " down" * 8,
     "expect:screen=group", "sim", None),
    ("location", "Settings", "Settings > Location (GPS)", "ok 7 5", "expect:screen=group", "sim", None),
    ("tools", "Settings", "Tools (device information, M17 Apps & Link)", "ok 6", "expect:screen=tools", "sim", None),
    ("boot-a", "Boot", "Boot screen A: wordmark (Preview default)", "splash", "expect:shows=Preview_1", "sim",
     "splash"),
    ("boot-b", "Boot", "Boot screen B: radio symbol (CONFIG_M17LINK_BOOT=2)", "splash", "expect:shows=LINK",
     "option", None),
    ("boot-c", "Boot", "Boot screen C: technical (CONFIG_M17LINK_BOOT=3)", "splash", "expect:shows=Codec", "option",
     None),
    ("boot-art", "Boot", "Owner art (CONFIG_M17LINK_BOOT_ART, placeholder art)", "splash", "expect:shows=LINK",
     "option", None),
]
BINARY = {"boot-b": "b2", "boot-c": "b3", "boot-art": "art"}
CONCEPTS = [("concept-reserved", "Menu", "CONCEPT: M17 screen with the reserved Audio Test and Diagnostics rows")]


def sh(cmd, cwd, env=None):
    r = subprocess.run(cmd, cwd=cwd, shell=True, capture_output=True, text=True, env=env)
    return r.returncode, r.stdout + r.stderr


def build(host, bindir, base):
    """the simulators: Preview EN/HE, boot options, and the Phase 25.1 D 'before' image from the base sources"""
    he = "UI_LANG=he UI_LANG_DEFAULT=he"
    jobs = [("pv_en", "uiSimPreview", "M17L_CONTACTS=1"), ("pv_he", "uiSimPreview", f"M17L_CONTACTS=1 {he}"),
            ("b2_en", "uiSimPreview", "M17L_CONTACTS=1 M17L_BOOT=2"),
            ("b2_he", "uiSimPreview", f"M17L_CONTACTS=1 M17L_BOOT=2 {he}"),
            ("b3_en", "uiSimPreview", "M17L_CONTACTS=1 M17L_BOOT=3"),
            ("b3_he", "uiSimPreview", f"M17L_CONTACTS=1 M17L_BOOT=3 {he}")]
    for name, target, var in jobs:
        rc, out = sh(f"make -s -B {target} {var}", host)
        if rc != 0 or "warning" in out:
            sys.exit(f"build {name} failed:\n{out[-3000:]}")
        shutil.copy(host / target, bindir / name)
    # the owner art option, with the converter's placeholder art (no third-party art)
    inc = host.parent.parent / "core" / "ui" / "m17l_boot_art.inc"
    png = bindir / "art.png"
    try:
        subprocess.run([sys.executable, str(ROOT / "tools" / "radio_ui" / "boot_logo.py"), "--placeholder", str(png)],
                       check=True, capture_output=True)
        subprocess.run([sys.executable, str(ROOT / "tools" / "radio_ui" / "boot_logo.py"), str(png), "-o", str(inc)],
                       check=True, capture_output=True)
        for lang, var in (("en", ""), ("he", he)):
            rc, out = sh(f"make -s -B uiSimPreview M17L_CONTACTS=1 M17L_BOOT=1 M17L_BOOT_ART=1 {var}", host)
            if rc != 0 or "warning" in out:
                sys.exit(f"build art failed:\n{out[-3000:]}")
            shutil.copy(host / "uiSimPreview", bindir / f"art_{lang}")
    finally:
        inc.unlink(missing_ok=True)
    # before: the base commit's home and chats sources in the same tree, built as Phase 25.1 did (uiSimDM32)
    swap = {"core/ui/m17l_home_e3.c": "firmware/rf_tree/core/ui/m17l_home_e3.c",
            "core/m17link/m17link_chats.h": "firmware/rf_tree/core/m17link/m17link_chats.h"}
    tree = host.parent.parent
    saved = {k: (tree / k).read_bytes() for k in swap}
    try:
        for k, rel in swap.items():
            old = subprocess.run(["git", "show", f"{base}:{rel}"], cwd=ROOT, capture_output=True, check=True).stdout
            (tree / k).write_bytes(old)
        for lang, var in (("en", ""), ("he", he)):
            rc, out = sh(f"make -s -B uiSimDM32 M17L_HOME=6 M17L_MSG_V2=1 M17L_SPLASH_MIN=1 M17L_CONTACTS=1 {var}",
                         host)
            if rc != 0:
                sys.exit(f"build before failed:\n{out[-3000:]}")
            shutil.copy(host / "uiSimDM32", bindir / f"before_{lang}")
    finally:
        for k, data in saved.items():
            (tree / k).write_bytes(data)
    sh("make -s -B uiSimPreview", host)   # leave the tree's simulator as the test suite expects it


def font(size):
    for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/dejavu/DejaVuSans.ttf"):
        if os.path.exists(f):
            return ImageFont.truetype(f, size)
    return ImageFont.load_default()


def concept_reserved(src_png, dst_png):
    """the real M17 screen, with two reserved rows drawn over its lower part and a CONCEPT stamp"""
    im = Image.open(src_png).convert("RGB")
    d = ImageDraw.Draw(im)
    w, h = im.size
    y = h - 92
    d.rectangle((0, y, w, y + 56), fill=(24, 24, 24))
    f = font(15)
    for i, t in enumerate(("8  Audio test (Session 2)", "9  Diagnostics (Session 3)")):
        d.text((8, y + 4 + 26 * i), t, fill=(150, 150, 150), font=f)
    d.rectangle((0, 0, w - 1, h - 1), outline=(230, 120, 0), width=3)
    d.rectangle((w - 96, 4, w - 4, 26), fill=(230, 120, 0))
    d.text((w - 90, 7), "CONCEPT", fill=(0, 0, 0), font=font(14))
    im.save(dst_png)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--tree", default=os.environ.get("M17LINK_FW_TREE") or str(ROOT / "firmware" / "_work" / "pr"))
    ap.add_argument("--base", default="origin/develop", help="the Phase 25.1 sources for the before images")
    ap.add_argument("--no-build", action="store_true")
    a = ap.parse_args()
    host = pathlib.Path(a.tree).resolve() / "tests" / "host"
    bindir = OUT / ".bin"
    bindir.mkdir(parents=True, exist_ok=True)
    if not a.no_build:
        build(host, bindir, a.base)
    for d in ("native", "x3", "before", "sheets"):
        shutil.rmtree(OUT / d, ignore_errors=True)
        (OUT / d).mkdir(parents=True)
    shots, failures = [], []

    def shoot(exe, script, out, check):
        p = subprocess.run([str(exe), "--geom", "240x320", "--map", "D", "--scale", "1", "--script",
                            f"{script} {check}".strip(), "--out", str(out)], cwd=host, capture_output=True, text=True)
        return p.returncode, (p.stdout + p.stderr).strip()[-300:]

    for sid, group, title, script, check, kind, before in SCREENS:
        for lang in ("en", "he"):
            exe = bindir / (f"{BINARY[sid]}_{lang}" if sid in BINARY else f"pv_{lang}")
            for theme in ("dark", "light"):
                s = script.replace("{Q}", QHE if lang == "he" else QEN)
                pre = f"theme:{theme} " if theme == "light" else ""
                full = s if sid.startswith("boot") else f"{pre}{B} {s}"
                if sid.startswith("boot") and theme == "light":
                    continue    # the boot screen has one look
                name = f"{sid}_{lang}_{theme}.png"
                rc, msg = shoot(exe, full, OUT / "native" / name,
                                check if lang == "en" or "shows" not in check and "hides" not in check else "")
                if rc != 0:
                    failures.append(f"{name}: {msg}")
                    continue
                Image.open(OUT / "native" / name).resize((720, 960), Image.NEAREST).save(OUT / "x3" / name)
                shots.append({"id": sid, "group": group, "title": title, "lang": lang, "theme": theme, "kind": kind,
                              "file": f"native/{name}", "x3": f"x3/{name}", "script": full,
                              "build": exe.name})
                if before is not None and theme == "dark":
                    bname = f"{sid}_{lang}_dark.png"
                    bs = before if sid.startswith("boot") else f"{B} {before}"
                    rc, msg = shoot(bindir / f"before_{lang}", bs, OUT / "before" / bname, "")
                    if rc != 0:
                        failures.append(f"before {bname}: {msg}")
                    else:
                        shots.append({"id": sid, "group": group, "title": title, "lang": lang, "theme": "dark",
                                      "kind": "before", "file": f"before/{bname}", "x3": None, "script": bs,
                                      "build": f"before_{lang}"})
    for sid, group, title in CONCEPTS:
        for lang in ("en", "he"):
            name = f"{sid}_{lang}_dark.png"
            concept_reserved(OUT / "native" / f"m17-menu_{lang}_dark.png", OUT / "native" / name)
            Image.open(OUT / "native" / name).resize((720, 960), Image.NEAREST).save(OUT / "x3" / name)
            shots.append({"id": sid, "group": group, "title": title, "lang": lang, "theme": "dark", "kind": "concept",
                          "file": f"native/{name}", "x3": f"x3/{name}", "script": "(drawn over m17-menu)",
                          "build": "none"})
    commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    man = {"phase": "25B", "evidence": "SIMULATION (uiSim), SYNTHETIC data", "commit": commit, "base": a.base,
           "geometry": "240x320", "shots": shots, "failures": failures}
    (OUT / "manifest.json").write_text(json.dumps(man, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    sheets = make_sheets(shots)
    write_html(shots, sheets)
    shutil.rmtree(bindir, ignore_errors=True)
    print(f"{len(shots)} images, {len(failures)} failed")
    for f in failures:
        print("FAIL", f)
    return 1 if failures else 0


KIND_COLOR = {"sim": (40, 140, 60), "option": (30, 98, 214), "before": (120, 120, 120), "concept": (230, 120, 0)}


def make_sheets(shots):
    """one contact sheet a group and language (dark theme), with labels; together they make the PDF"""
    sheets = []
    groups = []
    for s in shots:
        if s["group"] not in groups:
            groups.append(s["group"])
    f, fs = font(16), font(12)
    pages = []
    for g in groups:
        for lang in ("en", "he"):
            cells = [s for s in shots if s["group"] == g and s["lang"] == lang and s["theme"] == "dark"
                     and s["kind"] != "before"]
            if not cells:
                continue
            cols = 5
            rows = (len(cells) + cols - 1) // cols
            cw, chh = 260, 380
            im = Image.new("RGB", (cols * cw + 20, rows * chh + 70), (250, 250, 250))
            d = ImageDraw.Draw(im)
            d.text((12, 10), f"Phase 25B, {g}, {'English' if lang == 'en' else 'Hebrew'}: SIMULATION (uiSim), "
                             "SYNTHETIC data, 240x320 native", fill=(0, 0, 0), font=f)
            d.text((12, 34), "green = Preview as built, blue = build option, orange = concept (not built)",
                   fill=(80, 80, 80), font=fs)
            for i, s in enumerate(cells):
                x, y = 10 + (i % cols) * cw, 60 + (i // cols) * chh
                im.paste(Image.open(OUT / s["file"]).convert("RGB"), (x + 10, y))
                d.rectangle((x + 8, y - 2, x + 251, y + 321), outline=KIND_COLOR[s["kind"]], width=3)
                t = s["title"]
                d.text((x + 10, y + 326), t[:38], fill=(0, 0, 0), font=fs)
                d.text((x + 10, y + 342), t[38:76], fill=(0, 0, 0), font=fs)
                d.text((x + 10, y + 358), s["kind"].upper(), fill=KIND_COLOR[s["kind"]], font=fs)
            name = f"sheets/{g.lower()}_{lang}.png"
            im.save(OUT / name)
            sheets.append(name)
            pages.append(im)
    if pages:
        pages[0].save(OUT / "phase25b_gallery.pdf", save_all=True, append_images=pages[1:], resolution=100)
    return sheets


CSS = """body{font:14px system-ui,sans-serif;margin:16px;background:#f4f4f4;color:#111}
h1{font-size:20px}.grid{display:flex;flex-wrap:wrap;gap:12px}.c{background:#fff;padding:8px;border-radius:6px;
width:252px}.c img{image-rendering:pixelated;display:block}.k{font-size:11px;font-weight:600}.sim{color:#288c3c}
.option{color:#1e62d6}.before{color:#777}.concept{color:#e67800}.note{background:#fff3cd;padding:8px;border-radius:6px}
select{font-size:14px;margin-right:8px}#big img{image-rendering:pixelated;border:1px solid #ccc}"""


def write_html(shots, sheets):
    e = html.escape
    ids = []
    for s in shots:
        if s["kind"] != "before" and s["id"] not in ids:
            ids.append(s["id"])
    data = json.dumps([{k: s[k] for k in ("id", "title", "lang", "theme", "kind", "file", "x3", "group")}
                       for s in shots], ensure_ascii=False)
    cards = "".join(
        f'<div class="c" data-lang="{s["lang"]}" data-theme="{s["theme"]}" data-group="{e(s["group"])}">'
        f'<img src="{s["file"]}" width="240" height="320" alt="{e(s["title"])}"><div>{e(s["title"])}</div>'
        f'<div class="k {s["kind"]}">{s["kind"].upper()} · {s["lang"].upper()} · {s["theme"]}</div></div>'
        for s in shots if s["kind"] != "before")
    groups = sorted({s["group"] for s in shots})
    page = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Phase 25B Preview gallery</title>
<style>{CSS}</style></head><body><h1>M17Link Preview 1 (Phase 25B): radio screens</h1>
<p class="note">SIMULATION: RadioFoundry's host simulator draws every screen at the radio's 240x320 with SYNTHETIC data.
Nothing here was photographed on a radio. <b class="sim">SIM</b> = the Preview image as built,
<b class="option">OPTION</b> = a build switch Preview leaves off, <b class="concept">CONCEPT</b> = not built.
See also <a href="before_after.html">before and after</a>, <a href="nav_map.html">navigation map</a> and
<a href="phase25b_gallery.pdf">the PDF</a>.</p>
<h2>Selector</h2><div><select id="sid">{''.join(f'<option>{i}</option>' for i in ids)}</select>
<select id="lang"><option>en</option><option>he</option></select>
<select id="theme"><option>dark</option><option>light</option></select>
<select id="size"><option value="x3">x3</option><option value="file">native</option></select></div>
<div id="big"></div><p id="cap"></p>
<h2>All screens</h2><div>Language <select id="fl"><option value="">all</option><option>en</option><option>he</option>
</select> Theme <select id="ft"><option value="">all</option><option>dark</option><option>light</option></select>
Group <select id="fg"><option value="">all</option>{''.join(f'<option>{e(g)}</option>' for g in groups)}</select></div>
<div class="grid" id="grid">{cards}</div>
<script>
const S={data};
function show(){{const i=sid.value,l=lang.value,t=theme.value,z=size.value;
const s=S.find(x=>x.id==i&&x.lang==l&&x.theme==t&&x.kind!="before")||S.find(x=>x.id==i&&x.lang==l&&x.kind!="before");
big.innerHTML=s?`<img src="${{s[z]||s.file}}">`:"(not drawn in this combination)";
cap.textContent=s?`${{s.title}} — ${{s.kind.toUpperCase()}}, ${{s.lang}}, ${{s.theme}}`:"";}}
for(const x of [sid,lang,theme,size])x.onchange=show;show();
function filt(){{for(const c of grid.children){{c.style.display=(!fl.value||c.dataset.lang==fl.value)&&
(!ft.value||c.dataset.theme==ft.value)&&(!fg.value||c.dataset.group==fg.value)?"":"none";}}}}
for(const x of [fl,ft,fg])x.onchange=filt;
</script></body></html>"""
    (OUT / "index.html").write_text(page, encoding="utf-8")
    pairs = []
    for s in shots:
        if s["kind"] == "before":
            a = next((x for x in shots if x["id"] == s["id"] and x["lang"] == s["lang"] and x["theme"] == "dark"
                      and x["kind"] != "before"), None)
            if a:
                pairs.append((s, a))
    rows = "".join(
        f'<div class="c" style="width:520px"><div>{e(a["title"])} ({a["lang"].upper()})</div>'
        f'<div style="display:flex;gap:8px"><div><div class="k before">BEFORE: Phase 25.1 D</div>'
        f'<img src="{b["file"]}" width="240" height="320"></div><div><div class="k sim">AFTER: Preview</div>'
        f'<img src="{a["file"]}" width="240" height="320"></div></div></div>' for b, a in pairs)
    (OUT / "before_after.html").write_text(
        f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Phase 25B before and after</title>
<style>{CSS}</style></head><body><h1>Before (Phase 25.1 configuration D) and after (Preview 1)</h1>
<p class="note">SIMULATION, SYNTHETIC data. The same script drives both images. Before is the base commit's home and
chats sources in the same simulator.</p><div class="grid">{rows}</div></body></html>""", encoding="utf-8")
    nav = [("Home", "home-normal", "", []),
           ("Menu", "hub", "OK", ["Contacts", "DMR messages", "Recent", "Zones", "Channels", "Tools", "Settings",
                                  "M17"]),
           ("M17", "m17-menu", "OK 8", ["1 Chats", "2 M17 mode", "3 Quick replies", "4 Stations heard",
                                        "5 Link quality", "6 Messages", "7 M17 Apps & Link"]),
           ("Chats", "chats", "OK 8 1", ["OK: conversation", "#: chat actions", "0: unread filter"]),
           ("Conversation", "chat", "OK 8 1 OK", ["OK: message information", "#: reply, copy, delete"]),
           ("Editor", "editor", "… # OK", ["OK: Write screen", "Send row: the only way to send"]),
           ("Quick replies", "quick-replies", "OK 8 3", ["OK: preview, edit, move, delete"]),
           ("M17 mode", "m17-mode-1600", "OK 8 2", ["2: voice 3200 / voice + data 1600"]),
           ("Settings", "settings", "OK 7", ["2 Display (9 Language)", "5 Location (GPS)", "1 Sound"]),
           ("Tools", "tools", "OK 6", ["About (device information)", "M17 Apps & Link"]),
           ("Reserved", "concept-reserved", "OK 8 8 / 8 9", ["Audio test (Session 2)", "Diagnostics (Session 3)"])]
    nodes = "".join(
        f'<div class="c"><b>{e(t)}</b> <span class="k">{e(k) or "start"}</span>'
        f'<img src="native/{i}_en_dark.png" width="240" height="320"><ul>{"".join(f"<li>{e(r)}</li>" for r in rows)}'
        f'</ul></div>' for t, i, k, rows in nav)
    (OUT / "nav_map.html").write_text(
        f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Phase 25B navigation map</title>
<style>{CSS}</style></head><body><h1>Preview 1 navigation map</h1>
<p class="note">Key presses from the home screen (OK = the menu key, digits pick a numbered row, # = context, Back
returns one level, a long Back returns home). SIMULATION images. The reserved rows are a CONCEPT: they are not built.
</p><div class="grid">{nodes}</div></body></html>""", encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
