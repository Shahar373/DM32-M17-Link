# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Phase 27A: the Preview 1 RC1 screens in one host simulator (uiSimRC1, overlay 1500): the Phase 25B M17 screen with
the Audio Test (level 3, overlay 1300) and Device info (diagnostics level 2, overlay 1400) rows, English and Hebrew,
dark and light, Back / long Back, repeated opening, and the no-transmission checks.

HOST + SIMULATION with SYNTHETIC data: nothing here touches a radio, a microphone or a serial port. The simulator's
microphone is a synthetic signal and its PTT is a script word. The RF tree must be prepared
(firmware/scripts/build_profiles.sh --prepare); M17LINK_REQUIRE_SIM=1 turns a missing tree into a failure.
  python -m pytest -q tests/preview
"""
import os
import shutil
import subprocess

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
TREE = os.environ.get("M17LINK_FW_TREE") or os.path.join(ROOT, "firmware", "_work", "pr")
HOST = os.path.join(TREE, "tests", "host")
REQUIRE = os.environ.get("M17LINK_REQUIRE_SIM") == "1"

# never armed, nothing queued or sent, and no transmission but the ones the script's own PTT presses start: checked at
# the end of every case. The simulator's "tx" is the number of transmissions the radio core started since start-up
SAFE = "expect:m17l_armed=0 expect:m17l_remote=0 expect:m17requests=0 expect:m17a_sends=0"


def _no_tree(why="RF tree not prepared (firmware/scripts/build_profiles.sh --prepare)"):
    if REQUIRE:
        pytest.fail("M17LINK_REQUIRE_SIM=1: " + why)
    pytest.skip(why)


def _build(lang, dest):
    extra = ["UI_LANG=he", "UI_LANG_DEFAULT=he"] if lang == "he" else []
    r = subprocess.run(["make", "-s", "-B", "-C", HOST, *extra, "uiSimRC1"], capture_output=True, text=True)
    if r.returncode != 0 and "No rule to make target" in r.stderr:
        _no_tree("the tree has no uiSimRC1 target (overlay 1500 not applied)")
    assert r.returncode == 0, r.stderr[-3000:]
    assert "warning" not in r.stderr, r.stderr[-3000:]
    shutil.copy(os.path.join(HOST, "uiSimRC1"), dest)
    return str(dest)


@pytest.fixture(scope="module")
def sims(tmp_path_factory):
    if not os.path.isdir(HOST):
        _no_tree()
    d = tmp_path_factory.mktemp("rc1")
    he = _build("he", d / "uiSimRC1_he")
    en = _build("en", d / "uiSimRC1_en")	# last, so the tree keeps the English simulator
    return {"en": en, "he": he}


def _run(exe, script, out):
    tx = script.split().count("pttdown")	# the operator's own PTT, and nothing else
    return subprocess.run([exe, "--geom", "240x320", "--map", "D", "--script",
                           f"dlmode:m17 {script} {SAFE} expect:tx={tx}",
                           "--out", str(out)], cwd=HOST, capture_output=True, text=True, timeout=300)


AT = "ok 8 8"	# Hub 8 (M17), row 8 (Audio Test)
DD = "ok 8 9"	# Hub 8 (M17), row 9 (Device info)
CASES = {
    "rows": "ok 8 expect:screen=m17p-menu expect:shows=Chats expect:shows=Messages expect:shows=Audio_Test "
            "expect:shows=Device_info",
    "rows_scroll": "ok 8 down down down down down down down down expect:focus=Device_info up expect:focus=Audio_Test",
    "atest_open": f"{AT} expect:screen=m17a-atest expect:shows=Microphone expect:shows=3200 expect:shows=1600",
    "atest_back": f"{AT} back expect:screen=m17p-menu back expect:depth=1 back expect:screen=home expect:depth=0",
    "atest_longback": f"{AT} ok wait:500 long:back expect:screen=home expect:depth=0",
    "atest_meter": f"{AT} ok wait:1000 expect:screen=m17a-atest-run expect:shows=Measuring ok wait:300 "
                   "expect:shows=Idle back expect:screen=m17a-atest",
    "atest_rec_orig": f"{AT} down ok wait:700 expect:screen=m17a-atest-run",
    "atest_rec_3200": f"{AT} down down ok wait:2500 ok wait:600 expect:shows=ready",
    "atest_rec_1600": f"{AT} down down down ok wait:2500 ok wait:600 expect:shows=ready",
    "atest_play": f"{AT} down down ok wait:2500 ok wait:600 back down down ok wait:1000 expect:shows=Playing "
                  "wait:3000 expect:shows=Playback",
    "atest_ptt_stops": f"{AT} down down ok wait:1500 pttdown wait:300 pttup wait:300 expect:shows=Stopped "
                       "expect:shows=0_/_8192",
    "atest_leave_wipes": f"{AT} down down ok wait:2500 ok wait:600 back back ok expect:screen=m17a-atest "
                         "expect:shows=No_recording",
    "atest_stats": f"{AT} down down down down down ok expect:screen=m17a-atest-stats expect:shows=Codec",
    "diag_open": f"{DD} expect:screen=m17d-info expect:shows=Device_info expect:shows=DM-32UV",
    "diag_back": f"{DD} back expect:screen=m17p-menu long:back expect:screen=home expect:depth=0",
    "diag_scroll": DD + " " + " ".join(["down"] * 25) + " expect:screen=m17d-info " + " ".join(["up"] * 25),
    "apps_no_duplicate": "ok 8 7 expect:screen=m17link expect:hides=Audio_Test",
    "phase25b_rows_kept": "ok 8 1 expect:screen=m17a-chats back 3 expect:screen=m17a-qr back 7 expect:screen=m17link",
    # Phase 27A endurance (seed 60, chunk 696): a refused zone edit made the simulator's stub post its text where the
    # UI reads a key, and the toast pointed into the text (a crash). The radio posts a key (ui_svc_storage.c)
    "zone_refused_toast": "ok 8 ok back back 4 6 ok down ok ok up ok ctx down ok ok 8 ok expect:screen=zones "
                          "expect:toast=Couldn't_save:_try_again",
    "diag_during_atest_meter": f"{AT} ok wait:800 long:back {DD} expect:screen=m17d-info long:back {AT} "
                               "expect:screen=m17a-atest expect:shows=No_recording",
}

HE_CASES = {
    "he_rows": "ok 8 expect:screen=m17p-menu " + " ".join(["down"] * 8) + " expect:screen=m17p-menu",
    "he_atest": f"{AT} expect:screen=m17a-atest down down ok wait:2500 ok wait:600 back back back back "
                "expect:screen=home",
    "he_diag": f"{DD} expect:screen=m17d-info expect:shows=DM-32UV back expect:screen=m17p-menu",
}


@pytest.mark.parametrize("name", sorted(CASES))
def test_en(sims, name, tmp_path):
    r = _run(sims["en"], CASES[name], tmp_path / f"{name}.png")
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]


@pytest.mark.parametrize("name", sorted(HE_CASES))
def test_he(sims, name, tmp_path):
    r = _run(sims["he"], HE_CASES[name], tmp_path / f"{name}.png")
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]


@pytest.mark.parametrize("lang", ["en", "he"])
@pytest.mark.parametrize("theme", ["dark", "light"])
def test_theme(sims, lang, theme, tmp_path):
    r = _run(sims[lang], f"theme:{theme} {AT} back 9 expect:screen=m17d-info back 8 expect:screen=m17a-atest",
             tmp_path / "t.png")
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]


def test_repeated_opening(sims, tmp_path):
    """100 times into each new screen and out again: the stack returns to the home, nothing is sent or keyed"""
    one = f"{AT} back back back expect:depth=0 {DD} back back back expect:depth=0"
    r = _run(sims["en"], " ".join([one] * 100) + " expect:screen=home", tmp_path / "r.png")
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
