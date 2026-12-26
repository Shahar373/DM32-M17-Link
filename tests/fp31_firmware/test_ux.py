# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""The Hebrew-only radio menus (docs/fp31/s3/UX.md), HE-1 to HE-5 of docs/fp31/HEBREW_UX.md. SIMULATION: the firmware's own
screen code on made-up data (uiSimFp31), drawn at the DM-32UV's geometry. Needs a prepared tree, as test_dedicated.py."""

from __future__ import annotations

import os
import pathlib
import re
import shutil
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "host/sdk/python"))
import ui_crawl  # noqa: E402
from m17link import bidi  # noqa: E402

TREE = pathlib.Path(os.environ.get("M17LINK_FW_TREE", ROOT / "firmware/_work/pr"))
HOST = TREE / "tests/host"
have = (HOST / "Makefile").exists() and "uiSimFp31" in (HOST / "Makefile").read_text()
pytestmark = pytest.mark.skipif(not have, reason="no prepared firmware tree with overlay 3200")


@pytest.fixture(scope="module")
def sim():
    r = subprocess.run(["make", "-s", "-C", str(HOST), "uiSimFp31"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-2000:]
    return str(HOST / "uiSimFp31")


@pytest.fixture(scope="module")
def screens(sim):
    return ui_crawl.crawl(sim)


def texts(s):
    return [t[4] for t in s["texts"]]


def rows(s, top=36):
    """A list's rows: {label: value}, by the line they stand on"""
    lines = {}
    for x0, y0, x1, y1, t in s["texts"]:
        if y0 >= top and y1 <= 291:
            lines.setdefault(y0, []).append((x1, t))
    return [[t for _, t in sorted(v, reverse=True)] for _, v in sorted(lines.items())]


def test_the_walk_reaches_the_daily_pages_and_the_way_back(screens):
    names = {s["name"] for s in screens}
    assert len(screens) > 200
    assert names >= {"hub", "m17n-comm", "m17n-sys", "m17n-now", "m17a-chats", "m17t-location", "settings", "channels", "zones", "contacts",
                     # diagnostics and recovery stay within reach
                     "m17x-diag", "m17x-counters", "m17d-info", "m17a-health", "m17r-status", "diag", "about", "m17link"}


def test_every_text_is_hebrew_or_on_the_allow_list(screens):
    assert [(s["name"], t, w) for s in screens for t, w in ui_crawl.english(s)] == []


def test_nothing_is_cut_or_drawn_outside_at_the_radios_geometry(screens):
    assert [(s["name"], f) for s in screens for f in s["fits"]] == []
    assert [(s["name"], i) for s in screens for i in s["issues"]] == []
    # a hint or a Home line is shortened by its own code, with the mark (a one-byte glyph) at its end
    assert [(s["name"], t) for s in screens for t in texts(s) if len(t) > 3 and t.endswith("\ufffd")] == []


def test_the_main_menu_is_the_four_daily_entries(sim):
    s = ui_crawl.run(sim, "ok")
    assert s["name"] == "hub" and s["count"] == 4
    assert [r[1] for r in rows(s, top=18)] == ["קשר", "הודעות", "מיקום", "הגדרות"]


def test_the_radios_home_keeps_its_lines_and_adds_the_link_rows(sim):
    s = ui_crawl.run(sim, "dlmode:m17 wait:500")
    shown = texts(s)
    assert s["name"] == "home" and "COUNTY DMR" in shown and "Local repeaters" in shown and "אין פעילות עדיין" in shown
    assert {r[0]: r[1] for r in rows(s)[-4:]} == {"שידור": "מותר", "אות כאן עכשיו": "~-95 dBm", "מיקום GPS": "תקף", "שער": "אין מידע  4X1ABC"}


def now(sim, before=""):
    first = ui_crawl.run(sim, before + " ok 1 1")
    assert first["name"] == "m17n-now"
    last = ui_crawl.run(sim, before + " ok 1 1 up")
    return {r[0]: r[1] if len(r) > 1 else "" for s in (first, last) for r in rows(s)}


def test_now_shows_every_state_the_owner_asked_for(sim):
    v = now(sim)
    assert v["ערוץ"] == "COUNTY DMR" and v["יעד"] == "כל הערוץ"
    assert "M17" in v["מצב תקשורת"] and v["שידור"] == "מותר"
    assert "-95 dBm" in v["אות כאן עכשיו"]
    assert v["קליטת העמית"] == "אין משוב טרי"
    assert v["מיקום GPS"] == "תקף" and v["סוללה"] == "84%"
    assert v["הודעות"] == "אין חדשות" and v["שער"].endswith("4X1ABC")


def test_peer_feedback_is_shown_only_while_fresh_and_about_this_radio(sim):
    dt1 = "m17lq:full m17apps:dt1,4X1ABC,85,7420,9,-98,%s,%s,h,3600"
    assert "-98 dBm" in now(sim, dt1 % ("3", "own"))["קליטת העמית"]
    assert now(sim, dt1 % ("3", "other"))["קליטת העמית"] == "אין משוב טרי"
    # a new report that repeats an old measurement, and one that has itself grown old
    assert now(sim, dt1 % ("200", "own"))["קליטת העמית"] == "אין משוב טרי"
    assert now(sim, dt1 % ("3000", "own"))["קליטת העמית"] == "אין משוב טרי"
    assert now(sim, dt1 % ("3", "own") + " wait:150000")["קליטת העמית"] == "אין משוב טרי"


def test_the_transmit_inhibit_is_said_on_home_in_the_menu_and_on_now(sim):
    block = "ok 4 2 back back wait:4000"
    assert any("חסום" in t for t in texts(ui_crawl.run(sim, "dlmode:m17 " + block)))
    assert any("חסום" in t for t in texts(ui_crawl.run(sim, block + " ok")))
    assert "חסום" in now(sim, block)["שידור"]
    # and it can be taken off again on the same row
    assert "מותר" == now(sim, block + " ok 4 2 back back wait:4000")["שידור"]


def test_a_lost_fix_is_not_called_valid(sim):
    assert now(sim, "m17apps:nogps gps:search")["מיקום GPS"] != "תקף"


def test_the_message_page_shows_a_mixed_message_whole(sim):
    listed = ui_crawl.run(sim, "m17apps:msg,4X1ABC,בסדר_73 ok 2")
    assert not [t for t in texts(listed) if len(t) > 3 and t.endswith("\ufffd")] and not listed["fits"] and "בסדר 73" in texts(listed)
    s = ui_crawl.run(sim, "m17apps:msg,4X1ABC,נפגש_ב-18:30,_תדר_433.475_MHz ok 2 ok wait:12000")
    assert s["name"].startswith("m17a-") and not s["fits"] and not s["issues"]
    shown = " ".join(texts(s))
    assert "18:30" in shown and "433.475" in shown and "MHz" in shown


MIXED = {   # HE-5's lines and this firmware's own: what the eye sees from left to right
    "433.475 MHz": "433.475 MHz", "-105 dBm": "-105 dBm", "85%": "85%",
    "SHAHAR-1: בסדר 73": "SHAHAR-1: 73 רדסב",
    "סוללה 85%": "85% הללוס", "מצב M17": "M17 בצמ", "נפגש ב-18:30": "18:30-ב שגפנ",
}


def test_mixed_lines_keep_their_order(tmp_path):
    cc = shutil.which("cc") or pytest.skip("no C compiler")
    src = ROOT / "firmware/rf_tree/core/ui"
    exe = tmp_path / "visual"
    subprocess.run([cc, "-std=c99", "-I", str(src), "-o", str(exe), str(ROOT / "tests/unit/test_m17h_text.c"), str(src / "m17h_text.c")], check=True)
    out = subprocess.run([str(exe), "--visual"], input="\n".join(MIXED) + "\n", capture_output=True, text=True, encoding="utf-8", check=True).stdout
    assert dict(zip(MIXED, out.split("\n"))) == MIXED
    assert {k: bidi.visual(k) for k in MIXED} == MIXED


def test_the_gallery_script_draws_its_screens(sim, tmp_path):
    r = subprocess.run([str(ROOT / "tools/radio_ui/fp31_gallery.sh"), str(TREE), str(tmp_path)], capture_output=True, text=True, errors="replace")
    assert r.returncode == 0, r.stdout[-800:] + r.stderr[-800:]
    gate = len(list(tmp_path.glob("gate_*.png")))
    assert len(list(tmp_path.glob("*.png"))) - gate == 16
    assert gate == (6 if "uiSimFp31Gate" in (HOST / "Makefile").read_text() else 0)       # the write gate's prototype (overlay 3400)


def test_a_hebrew_only_image_refuses_a_text_that_would_fall_back_to_english(tmp_path):
    t = tmp_path / "t"
    for d in ("core", "tools", "boards", "platform", "config"):
        if (TREE / d).exists():
            shutil.copytree(TREE / d, t / d, symlinks=True, ignore=shutil.ignore_patterns("*.o", "__pycache__"))
    gen = [sys.executable, "tools/i18n.py", "--compact", "--hebrew-only", "--gen", str(tmp_path / "lang.h")]
    assert subprocess.run(gen, cwd=t, capture_output=True, text=True).returncode == 0
    po = t / "core/m17link/he_only.po"
    po.write_text(re.sub(r'(msgctxt "M17T_D_SENT"\nmsgid ")Reports sent"', r'\1Reports sent today"', po.read_text(encoding="utf-8")), encoding="utf-8")
    r = subprocess.run(gen, cwd=t, capture_output=True, text=True)
    assert r.returncode != 0 and "M17T_D_SENT" in r.stderr + r.stdout
