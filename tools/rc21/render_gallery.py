#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""RC2.1 simulator screenshots (docs/rc2-1/screens/).

SIMULATION with SYNTHETIC data only: RadioFoundry's host simulator draws every screen at the DM-32UV's 240x320.
"after" is uiSimRC21 / uiSimRC21He (overlay 1690, the m17link-preview-rc21 UI); "before" is uiSimRole (the RC2
reliable-roles UI, the same tree without CONFIG_M17LINK_RC21). Stations, messages, levels and GPS are script fixtures.
Nothing touches a radio.

    firmware/scripts/build_profiles.sh --prepare
    make -C firmware/_work/pr/tests/host uiSimRC21 uiSimRC21He uiSimRole uiSimRoleHe
    python3 tools/rc21/render_gallery.py

Writes native/*.png, pairs/*.png (before | after), contact_sheet.png, manifest.json and rc21_screens.zip.
"""
from __future__ import annotations

import json
import os
import re
import pathlib
import subprocess
import sys
import zipfile

from PIL import Image, ImageDraw

ROOT = pathlib.Path(__file__).resolve().parents[2]
HOST = pathlib.Path(os.environ.get("M17LINK_FW_WORK", ROOT / "firmware" / "_work")) / "pr" / "tests" / "host"
OUT = ROOT / "docs" / "rc2-1" / "screens"

HH = "m17 dlmode:m17 m17tx:3,4X1ABC m17lq:full m17contacts rssi:-80 m17rx:4X1ABC,ALL,3,voice wait:800 m17end " \
     "m17apps:rssi,-74 m17apps:msg,4X1ABC,Meeting_at_gate_3 wait:600"
MSGS = "m17 m17contacts m17apps:rssi,-71 m17apps:msg,4X1ABC,Hello_from_Haifa m17apps:rssi,-93 " \
       "m17apps:sms,4Z5XYZ,Copy_all m17apps:send,4X1ABC,On_my_way wait:1800 m17apps:ack,4X1ABC wait:300 " \
       "m17apps:send,4Z5XYZ,QRV wait:9000"   # the new-message banner times out (8 s) before the keys
MIX = "m17 m17contacts m17apps:rssi,-77 m17apps:msg,4X1ABC,פגישה_בשער_3_(gate_3)_בשעה_08:30,_תדר_145.500_MHz wait:9000"
LQ = "m17 dlmode:m17 m17lq:full m17contacts rssi:-80 m17rx:4X1ABC,ALL,3,voice wait:800 m17end " \
     "m17apps:send,4X1ABC,On_my_way wait:1800 m17apps:ack,4X1ABC wait:300 m17apps:report,4X1ABC wait:9000"
QEN = " ".join(f"m17apps:quick,{i},{t}" for i, t in enumerate(("On_my_way", "QRV", "Copy", "Call_me", "Wait_5_min")))
QHE = " ".join(f"m17apps:quick,{i},{t}" for i, t in enumerate(("בדרך", "מוכן", "קיבלתי", "תתקשר", "חכה_5_דקות")))

# (id, title, after script, before script or None). Key paths: OK = Menu/OK, numbers open rows, Back = red key
SHOTS = [
    ("01_home_handheld", "Handheld home", HH, HH),
    ("02_home_gateway", "Gateway home", "m17 dlmode:m17 long:ok wait:4000 role:gateway host:up chan:rx heard:4X1AB rssi:-84 m17rx:4X1AB,ALL,0,voice wait:800 m17end wait:300",
     "m17 dlmode:m17 long:ok wait:4000 role:gateway host:up chan:rx heard:4X1AB rssi:-84 m17rx:4X1AB,ALL,0,voice wait:800 m17end wait:300"),
    ("03_home_pc", "PC / Terminal home", "m17 dlmode:m17 long:ok wait:4000 role:pc host:up wait:300",
     "m17 dlmode:m17 long:ok wait:4000 role:pc host:up wait:300"),
    ("04_main_menu", "Main menu", "m17 ok", "m17 ok"),
    ("05_messages", "Messages (Chats)", f"{MSGS} ok 2", f"{MSGS} ok 8 1"),
    ("06_message_details", "Message details (incoming)", f"{MSGS} ok 2 down ok ok", f"{MSGS} ok 8 1 down ok ok"),
    ("06b_message_details_out", "Message details (outgoing, receipt)", f"{MSGS} ok 2 down ok up ok",
     f"{MSGS} ok 8 1 down ok up ok"),
    ("07_quick_replies", "Quick replies", f"m17 {QEN} ok 1 5 2", f"m17 {QEN} ok 8 3"),
    ("08_link_quality", "Link quality (stations)", f"{LQ} ok 5", f"{LQ} ok 8 5"),
    ("08b_link_quality_station", "Link quality (station page)", f"{LQ} ok 5 ok", f"{LQ} ok 8 5 ok"),
    ("08c_link_quality_station_more", "Link quality (station page, scrolled)",
     f"{LQ} ok 5 ok " + "down " * 15, None),
    ("09_gps", "Location (GPS)", "m17 ok 4", "m17 ok 6 2"),
    ("10_diagnostics", "Diagnostics", "m17 ok 8", "m17 ok 8 9"),
    ("10b_counters", "Radio and link counters", f"{MSGS} ok 8 2", None),
    ("11_mixed_hebrew", "Mixed Hebrew/English message", f"{MIX} ok 2 ok ok", f"{MIX} ok 8 1 ok ok"),
    ("12_settings", "Settings", "m17 ok 7", "m17 ok 7"),
    ("13_radio_menu", "Radio (zones, channels, recent, DMR, M17)", "m17 ok 1", None),
    ("14_m17_menu", "Radio > M17", "m17 ok 1 5", "m17 ok 8"),
]
# The redesigned home screen (overlay 1691, README "Home screen"): every state the screen draws differently
B = "m17 dlmode:m17 long:ok wait:4000 m17tx:3,4X1ABC m17lq:full m17contacts rssi:-80 m17rx:4X1ABC,ALL,3,voice wait:800 m17end"
RXV = "m17 dlmode:m17 long:ok wait:4000 m17tx:3,4X1ABC m17lq:full m17contacts rssi:-78 m17rx:4Z5XYZ,ALL,3,voice wait:3000"
HOME = [  # id, title, script, Hebrew too
    ("h01_idle", "Handheld idle", f"{B} wait:9000", True),
    ("h02_rx_voice", "Incoming voice (RX)", RXV, True),
    ("h03_tx_voice", "Outgoing voice (TX)", f"{B} wait:9000 m17voicemem:1 pttdown wait:5000", True),
    ("h04_msg_hebrew", "Incoming Hebrew message", f"{B} m17apps:rssi,-74 m17apps:msg,4X1ABC,שלום_מחיפה,_נפגש_ב-08:30 wait:600", True),
    ("h05_msg_mixed", "Incoming mixed message", f"{B} m17apps:rssi,-77 m17apps:msg,4Z5XYZ,פגישה_בשער_3_(gate_3)_08:30,_145.500_MHz wait:600", True),
    ("h06_wait_ack", "Waiting for receipt", f"{B} m17apps:send,4X1ABC,On_my_way wait:1500 wait:9000", True),
    ("h07_acked", "Receipt received", f"{B} m17apps:send,4X1ABC,On_my_way wait:1800 m17apps:ack,4X1ABC wait:9000", False),
    ("h08_unknown", "Delivery unknown", f"{B} m17apps:send,4X1ABC,On_my_way wait:200000", False),
    ("h09_failed", "Send refused", f"{B} m17apps:fail m17apps:send,4X1ABC,On_my_way wait:9000", False),
    ("h10_no_metadata", "Missing RX level", "m17 dlmode:m17 long:ok wait:4000 m17contacts m17apps:rssi,none m17apps:msg,4Z5XYZ,No_level_here wait:9000", False),
    ("h11_gw_up", "Gateway connected", "m17 dlmode:m17 long:ok wait:4000 role:gateway host:up chan:rx heard:4X1AB rssi:-84 m17rx:4X1AB,ALL,0,voice wait:800 m17end wait:300", True),
    ("h12_gw_down", "Gateway disconnected", "m17 dlmode:m17 long:ok wait:4000 role:gateway wait:300", False),
    ("h13_gw_armed", "Gateway armed", "m17 dlmode:m17 long:ok wait:4000 role:gateway host:up host:arm wait:300", False),
    ("h14_pc", "PC connected", "m17 dlmode:m17 long:ok wait:4000 role:pc host:up wait:300", True),
    ("h15_low_battery", "Low battery, no GPS", f"{B} battery:8 gps:none wait:9000", False),
    ("h16_gps_fix", "GPS fix (UTC clock)", f"{B} gps:fix wait:9000", False),
    ("h17_vfo", "VFO", "m17 dlmode:m17 dlvfo:145500000 wait:300", False),
    ("h18_fm_rx", "FM receiving", "m17 dlmode:fm long:ok wait:4000 rssi:-70 fmrx wait:5000", False),
    ("h19_dmr", "DMR channel", "m17 dlmode:dmr long:ok wait:4000 wait:300", False),
    ("h20_rx_ended", "After RX: last station kept", f"{RXV} m17end rssi:-110 wait:500", False),
    ("h21_stale", "Last station after 15 min", f"{B} wait:900000", False),
    ("h22_long_names", "Long channel name", "m17 dlmode:m17 long:ok wait:4000 chname:MOUNT_CARMEL_REPEATER_NORTH m17tx:3,4X1ABCDEF wait:300", True),
]
RC21_ONLY = re.compile(r"m17apps:(rssi|ack),\S+ ?")

HE = {"01_home_handheld", "02_home_gateway", "04_main_menu", "05_messages", "06_message_details",
      "07_quick_replies", "08b_link_quality_station", "10_diagnostics", "10b_counters", "11_mixed_hebrew"}


def shot(binary: str, script: str, out: pathlib.Path) -> str:
    r = subprocess.run([str(HOST / binary), "--geom", "240x320", "--map", "D", "--out", str(out), "--script", script],
                       cwd=HOST, capture_output=True, text=True, errors="replace")
    fail = [ln for ln in (r.stdout + r.stderr).splitlines() if ln.startswith("FAIL")]
    return (fail[0] if fail else f"exit {r.returncode}") if r.returncode else ""


def label(img: Image.Image, text: str) -> Image.Image:
    c = Image.new("RGB", (img.width, img.height + 22), "white")
    c.paste(img, (0, 22))
    ImageDraw.Draw(c).text((4, 5), text, fill="black")
    return c


def sheet_of(tiles: list, title: str, cols: int = 7) -> Image.Image:
    tw, th = tiles[0].width, tiles[0].height
    rows = (len(tiles) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * (tw + 6), rows * (th + 6) + 26), "white")
    ImageDraw.Draw(sheet).text((6, 6), title, fill="black")
    for i, t in enumerate(tiles):
        sheet.paste(t, ((i % cols) * (tw + 6), 26 + (i // cols) * (th + 6)))
    return sheet


# The eight scenes of the refinement round: (gallery image, title). "Before" is the image of the previous home round
# as committed (git BEFORE_REF), "after" the one rendered now: both real simulator output
REFINE = [("h01_idle_en", "Idle"), ("h01_idle_he", "Idle (he)"), ("h02_rx_voice_en", "RX"),
          ("h03_tx_voice_en", "TX"), ("h04_msg_hebrew_he", "Hebrew message"), ("h11_gw_up_en", "Gateway connected"),
          ("h12_gw_down_en", "Gateway disconnected"), ("h17_vfo_en", "VFO")]
BEFORE_REF = "595b6a4"


def refine_sheet(fails: list) -> None:
    import io
    tiles = []
    for name, title in REFINE:
        rel = f"docs/rc2-1/screens/home/native/{name}.png"
        r = subprocess.run(["git", "show", f"{BEFORE_REF}:{rel}"], cwd=ROOT, capture_output=True)
        after = OUT / "home" / "native" / f"{name}.png"
        if r.returncode or not after.exists():
            fails.append(f"refine/{name}: missing before or after")
            continue
        b = label(Image.open(io.BytesIO(r.stdout)).convert("RGB"), f"{title}: before")
        a = label(Image.open(after).convert("RGB"), f"{title}: after")
        p = Image.new("RGB", (b.width + a.width + 4, a.height), "white")
        p.paste(b, (0, 0))
        p.paste(a, (b.width + 4, 0))
        tiles.append(p.resize((p.width // 2, p.height // 2), Image.NEAREST))
    if tiles:
        sheet_of(tiles, f"Home refinement, before ({BEFORE_REF}) / after: SIMULATION (uiSimRC21), SYNTHETIC data",
                 cols=4).save(OUT / "home" / "refine_before_after.png")


def render_home(fails: list, man: list) -> list:
    home = OUT / "home"
    (home / "native").mkdir(parents=True, exist_ok=True)
    (home / "pairs").mkdir(parents=True, exist_ok=True)
    tiles = []
    for sid, title, script, he in HOME:
        after = home / "native" / f"{sid}_en.png"
        before = home / "native" / f"{sid}_before_en.png"
        jobs = [("uiSimRC21", script, after), ("uiSimRole", RC21_ONLY.sub("", script), before)]
        if he:
            jobs.append(("uiSimRC21He", script, home / "native" / f"{sid}_he.png"))
        for binary, sc, path in jobs:
            err = shot(binary, sc, path)
            if err:
                fails.append(f"home/{path.name}: {err}")
        if before.exists() and after.exists():
            b = label(Image.open(before).convert("RGB"), "before (RC2)")
            a = label(Image.open(after).convert("RGB"), "after (RC2.1)")
            p = Image.new("RGB", (b.width + a.width + 8, a.height), "white")
            p.paste(b, (0, 0))
            p.paste(a, (b.width + 8, 0))
            p.save(home / "pairs" / f"{sid}.png")
        tiles.append(label(Image.open(after).convert("RGB"), title[:34]))
        if he:
            tiles.append(label(Image.open(home / "native" / f"{sid}_he.png").convert("RGB"), f"{title[:28]} (he)"))
        man.append({"id": f"home/{sid}", "title": title, "after": script, "before": RC21_ONLY.sub("", script),
                    "hebrew": he})
    return tiles


def main() -> int:
    native = OUT / "native"
    pairs = OUT / "pairs"
    native.mkdir(parents=True, exist_ok=True)
    pairs.mkdir(parents=True, exist_ok=True)
    man, fails, tiles = [], [], []
    he_shot = {s[0]: s for s in SHOTS}
    for sid, title, after, before in SHOTS:
        jobs = [("uiSimRC21", after, native / f"{sid}_en.png")]
        if before:
            # the RC2 simulator has no level or receipt commands (RC2.1's): the same scene without them
            jobs.append(("uiSimRole", re.sub(r"m17apps:(rssi|ack),\S+ ?", "", before), native / f"{sid}_before_en.png"))
        if sid in HE:
            s = after.replace(QEN, QHE)
            jobs.append(("uiSimRC21He", s, native / f"{sid}_he.png"))
        for binary, script, path in jobs:
            err = shot(binary, script, path)
            if err:
                fails.append(f"{path.name}: {err}")
        if before and (native / f"{sid}_before_en.png").exists():
            b = label(Image.open(native / f"{sid}_before_en.png").convert("RGB"), "before (RC2)")
            a = label(Image.open(native / f"{sid}_en.png").convert("RGB"), "after (RC2.1)")
            p = Image.new("RGB", (b.width + a.width + 8, a.height), "white")
            p.paste(b, (0, 0))
            p.paste(a, (b.width + 8, 0))
            p.save(pairs / f"{sid}.png")
        tiles.append(label(Image.open(native / f"{sid}_en.png").convert("RGB"), title[:34]))
        if sid in HE:
            tiles.append(label(Image.open(native / f"{sid}_he.png").convert("RGB"), f"{title[:28]} (he)"))
        man.append({"id": sid, "title": title, "after": after, "before": before, "hebrew": sid in HE})
    _ = he_shot
    home_tiles = render_home(fails, man)
    cols = 7
    tw, th = tiles[0].width, tiles[0].height
    rows = (len(tiles) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * (tw + 6), rows * (th + 6) + 26), "white")
    ImageDraw.Draw(sheet).text((6, 6), "M17Link RC2.1 handheld experience: SIMULATION (uiSim), SYNTHETIC data, 240x320",
                               fill="black")
    for i, t in enumerate(tiles):
        sheet.paste(t, ((i % cols) * (tw + 6), 26 + (i // cols) * (th + 6)))
    sheet.save(OUT / "contact_sheet.png")
    hsheet = sheet_of(home_tiles, "M17Link RC2.1 home screen: SIMULATION (uiSimRC21), SYNTHETIC data, 240x320")
    hsheet.save(OUT / "home" / "home_contact_sheet.png")
    refine_sheet(fails)
    (OUT / "manifest.json").write_text(json.dumps({
        "evidence": "SIMULATION (uiSim), SYNTHETIC data", "after": "uiSimRC21 / uiSimRC21He (overlay 1690)",
        "before": "uiSimRole (RC2 reliable-roles UI)", "screens": man, "failures": fails}, indent=1, ensure_ascii=False) + "\n")
    with zipfile.ZipFile(OUT / "rc21_screens.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(OUT.rglob("*.png")) + [OUT / "manifest.json"]:
            info = zipfile.ZipInfo(str(f.relative_to(OUT)), date_time=(2026, 12, 21, 0, 0, 0))
            z.writestr(info, f.read_bytes(), zipfile.ZIP_DEFLATED)
    for f in fails:
        print("FAIL", f, file=sys.stderr)
    print(f"{len(SHOTS) + len(HOME)} screens, {len(tiles) + len(home_tiles)} tiles, {len(fails)} failures -> {OUT}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
