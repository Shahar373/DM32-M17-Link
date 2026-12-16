# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Phase 25B: the Preview image's screens in the host simulator (uiSimPreview, overlay 1200), English and Hebrew,
and a short navigation stress run (the full 10,000-action campaign is tools/phase25b/stress_nav.py).

HOST + SIMULATION with SYNTHETIC data: nothing here touches a radio. The RF tree must be prepared
(firmware/scripts/build_profiles.sh --prepare); M17LINK_REQUIRE_SIM=1 turns a missing tree into a failure.
  python -m pytest -q tests/preview
"""
import os
import shutil
import subprocess
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
TREE = os.environ.get("M17LINK_FW_TREE") or os.path.join(ROOT, "firmware", "_work", "pr")
HOST = os.path.join(TREE, "tests", "host")
REQUIRE = os.environ.get("M17LINK_REQUIRE_SIM") == "1"
sys.path.insert(0, os.path.join(ROOT, "tools", "phase25b"))
import stress_nav  # noqa: E402


def _no_tree(why="RF tree not prepared (firmware/scripts/build_profiles.sh --prepare)"):
    if REQUIRE:
        pytest.fail("M17LINK_REQUIRE_SIM=1: " + why)
    pytest.skip(why)


def test_heard_logic(tmp_path):
    cc = shutil.which("cc") or shutil.which("gcc")
    if cc is None:
        _no_tree("no C compiler")
    exe = tmp_path / "e3heard"
    flags = ["-std=c11", "-Wall", "-Wextra", "-Werror"]
    if sys.platform.startswith("linux"):
        flags += ["-fsanitize=address,undefined", "-fno-sanitize-recover=undefined"]
    subprocess.run([cc, *flags, "-I", os.path.join(ROOT, "firmware", "rf_tree", "core", "ui"),
                    os.path.join(ROOT, "tests", "preview", "test_e3_heard.c"), "-o", str(exe)], check=True)
    r = subprocess.run([str(exe)], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert " 0 failed" in r.stdout


def _build(lang, dest):
    extra = ["UI_LANG=he", "UI_LANG_DEFAULT=he"] if lang == "he" else []
    r = subprocess.run(["make", "-s", "-B", "-C", HOST, *extra, "uiSimPreview"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-3000:]
    assert "warning" not in r.stderr, r.stderr[-3000:]
    shutil.copy(os.path.join(HOST, "uiSimPreview"), dest)
    return str(dest)


@pytest.fixture(scope="module")
def sims(tmp_path_factory):
    if not os.path.isdir(HOST):
        _no_tree()
    d = tmp_path_factory.mktemp("sims")
    he = _build("he", d / "uiSimPreview_he")
    en = _build("en", d / "uiSimPreview_en")	# last, so the tree keeps the English simulator
    return {"en": en, "he": he}


def _run(exe, script, out):
    return subprocess.run([exe, "--geom", "240x320", "--map", "D", "--script", f"{B} {script}", "--out", str(out)],
                          cwd=HOST, capture_output=True, text=True, timeout=120)


B = "m17 dlmode:m17 m17tx:3,ALL"
CASES = {
    # the M17 screen: rows, Back, long Back, every row opens its screen
    "menu_rows": "ok 8 expect:screen=m17p-menu expect:shows=Chats expect:shows=M17_mode expect:shows=Quick_replies "
                 "expect:shows=Stations_heard expect:shows=Link_quality expect:shows=Messages",
    "menu_back": "ok 8 back expect:depth=1 back expect:screen=home expect:depth=0",
    "menu_longback": "ok 8 1 long:back expect:screen=home expect:depth=0",
    "open_chats": "ok 8 1 expect:screen=m17a-chats",
    "open_qr": "ok 8 3 expect:screen=m17a-qr back expect:screen=m17p-menu",
    "open_stations": "ok 8 4 expect:screen=m17a-stations",
    "open_linkq": "ok 8 5 expect:screen=m17a-linkq",
    "open_msgs": "ok 8 6 expect:screen=m17a-msgs",
    "open_apps": "ok 8 7 expect:screen=m17link",
    # mode: selected from the M17 screen, shown on the home
    "mode_toggle": "ok 8 2 expect:m17l_codec=1600 2 expect:m17l_codec=3200",
    "mode_home": "ok 8 2 long:back wait:300 expect:screen=home expect:shows=1600",
    # Last heard (KI-25.1-1): current reception, last heard, history, missing data
    "heard_none": "wait:500 expect:shows=Nobody_yet expect:hides=Average",
    "heard_text": "m17apps:msg,4X1ABC,QRV wait:500 expect:shows=Last_heard expect:shows=4X1ABC expect:hides=Nobody",
    "heard_rx": "rssi:-78 m17rx:4Z5XYZ,ALL,3,voice wait:500 expect:shows=Receiving expect:shows=4Z5XYZ "
                "expect:hides=Last_heard expect:hides=Average",
    "heard_rx_vd": "rssi:-78 m17rx:4Z5XYZ,ALL,3,voice-data wait:500 expect:shows=Voice_+_data",
    "heard_after": "rssi:-78 m17rx:4Z5XYZ,ALL,3,voice wait:500 m17end wait:500 expect:shows=Last_heard "
                   "expect:shows=4Z5XYZ expect:hides=Receiving",
    "heard_newest": "m17apps:report,4X1ABC wait:2000 m17apps:msg,4Z5XYZ,hi wait:500 expect:shows=4Z5XYZ",
    "heard_fresh_avg": "m17lq:full rssi:-78 m17rx:4Z5XYZ,ALL,3,voice wait:500 m17end wait:500 "
                       "expect:shows=Average_from_4Z5XYZ",
    "heard_stale": "m17lq:full rssi:-78 m17rx:4Z5XYZ,ALL,3,voice wait:500 m17end wait:660000 expect:shows=4Z5XYZ "
                   "expect:hides=Average",
    "heard_noavg": "m17lq:none m17apps:report,4X1ABC wait:500 expect:shows=4X1ABC expect:hides=Average",
    "meter_missing": "rssi:0 wait:500 expect:shows=--_dBm",
    # nothing is sent by opening, browsing and leaving the messaging screens
    "no_send_editor": "ok 8 1 ok wait:300 back back back long:back expect:m17a_sends=0",
    "no_send_qr": "ok 8 3 wait:300 back back expect:m17a_sends=0",
    # the boot screen
    "splash": "splash expect:shows=LINK expect:shows=Preview_1 expect:hides=shahar",
}

HE_CASES = {
    "he_menu": "ok 8 expect:screen=m17p-menu expect:shows=M17",
    "he_chats_layout": "m17apps:msg,4X1ABC,QRV ok 8 1 wait:300 expect:screen=m17a-chats expect:m17a_layout=0",
    "he_heard": "m17apps:msg,4X1ABC,QRV wait:500 expect:shows=4X1ABC",
    "he_mode": "ok 8 2 expect:m17l_codec=1600 back back expect:screen=home",
    "he_splash": "splash expect:shows=LINK expect:shows=Preview_1",
}


@pytest.mark.parametrize("name", sorted(CASES))
def test_en(sims, name, tmp_path):
    r = _run(sims["en"], CASES[name], tmp_path / f"{name}.png")
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]


@pytest.mark.parametrize("name", sorted(HE_CASES))
def test_he(sims, name, tmp_path):
    r = _run(sims["he"], HE_CASES[name], tmp_path / f"{name}.png")
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_theme(sims, theme, tmp_path):
    r = _run(sims["en"], f"theme:{theme} m17apps:msg,4X1ABC,QRV ok 8 wait:300 expect:screen=m17p-menu", tmp_path / "t.png")
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]


def test_repeated_transitions(sims, tmp_path):
    """200 times in and out of the M17 screen and each of its screens: the stack always returns to the home"""
    one = " ".join(f"ok 8 {k} back back back expect:depth=0" for k in "1345")
    r = _run(sims["en"], " ".join([one] * 50) + " expect:screen=home expect:m17a_sends=0", tmp_path / "r.png")
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]


def test_short_stress(sims, tmp_path):
    """1,000 seeded random actions (no PTT) on the English and Hebrew images: no crash, no stuck stack"""
    for lang in ("en", "he"):
        res = stress_nav.run(sims[lang], HOST, seed=25, actions=1000, chunk=500, out=tmp_path)
        assert res["failures"] == [], res["failures"]
