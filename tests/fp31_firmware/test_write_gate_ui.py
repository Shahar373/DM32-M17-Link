# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""SIMULATION: the page that lets a computer write the codeplug (overlay 3400, docs/fp31/s3/WRITE_GATE.md), with the firmware's own screens and gate
(uiSimFp31Gate). The programs that write are made up."""
from __future__ import annotations

import subprocess

import pytest
import ui_crawl
from test_ux import HOST, texts

have = (HOST / "Makefile").exists() and "uiSimFp31Gate" in (HOST / "Makefile").read_text()
pytestmark = pytest.mark.skipif(not have, reason="no prepared firmware tree with overlay 3400")
PAGE, ALLOW = "ok 4 6", "ok 4 6 down ok"


@pytest.fixture(scope="module")
def sim():
    r = subprocess.run(["make", "-s", "-C", str(HOST), "uiSimFp31Gate"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-2000:]
    return str(HOST / "uiSimFp31Gate")


def shows(sim, script, *words, missing=()):
    s = ui_crawl.run(sim, script)
    t = " ".join(texts(s))
    for w in words:
        assert w in t, (w, t)
    for w in missing:
        assert w not in t, (w, t)
    return s


def test_it_asks_in_hebrew_and_the_safe_row_is_first(sim):
    assert shows(sim, "ok 4", "כתיבה מהמחשב", "חסומה")["name"] == "m17n-sys"
    s = shows(sim, PAGE, "לאפשר למחשב המחובר", "ביטול", "אפשר ל-5 דקות", "קריאה אפשרית תמיד")
    assert s["name"] == "m17w-gate"
    assert shows(sim, PAGE + " ok")["name"] == "m17n-sys"               # OK on the first row leaves, nothing is opened
    shows(sim, PAGE + " ok ok", "חסומה")


def test_open_shows_the_time_that_is_left_here_and_on_home(sim):
    shows(sim, ALLOW + " wait:4000", "יכול כעת", "חסום עכשיו", "מותרת 4:5", missing=("אפשר ל-5",))
    shows(sim, ALLOW + " back back back wait:61000", "כתיבה מהמחשב", "מותרת 3:5")
    shows(sim, ALLOW + " cps:begin cps:block back back back wait:4000", "כותב 4:5")
    assert "כתיבה מהמחשב" not in " ".join(texts(ui_crawl.run(sim, "wait:100")))
    shows(sim, ALLOW + " wait:300100 back back back wait:4000", missing=("כתיבה מהמחשב",))


def test_ok_right_after_opening_closes_it(sim):
    shows(sim, ALLOW + " wait:3000 ok wait:200", "נחסמה", "אפשר ל-5 דקות", missing=("מותרת",))


def test_a_key_pressed_as_it_closes_does_not_open_it_again(sim):
    """The rows change under the finger: the highlight goes back to the safe row."""
    shows(sim, ALLOW + " down wait:300100 ok wait:200", missing=("מותרת", "כעת"))


def test_injected_keys(sim):
    shows(sim, PAGE + " hostkey down ok wait:200", "לא אושר", missing=("מותרת",))
    shows(sim, "ok 4 m17host:hostkeys 6 down ok wait:200", "לא אושר", missing=("מותרת",))


def test_the_operator_is_told(sim):
    shows(sim, "cps:begin wait:200", "כתיבת הגדרות חסומה, פתח", "בתפריט הגדרות")
    shows(sim, ALLOW + " cps:begin cps:block cps:end wait:200", "הכתיבה הושלמה")
    shows(sim, ALLOW + " cps:begin cps:end wait:200", "לא נכתב דבר")
    shows(sim, ALLOW + " cps:begin cps:block cps:cut wait:200", "הכתיבה נקטעה", "חלק מההגדרות")
    shows(sim, ALLOW + " cps:begin cps:block wait:300100 cps:poll wait:200", "הכתיבה נקטעה")


@pytest.mark.parametrize("script", [PAGE, ALLOW + " wait:4000", ALLOW + " cps:begin cps:block cps:cut wait:4000", ALLOW + " cps:begin cps:block cps:cut wait:4000 ok 6 down ok wait:4000",
                                    ALLOW + " cps:begin cps:block back back back wait:4000", "cps:begin wait:200", PAGE + " hostkey down ok wait:200", "ok 4"])
def test_every_state_is_hebrew_and_fits(sim, script):
    s = ui_crawl.run(sim, script)
    assert ui_crawl.english(s) == [] and s["fits"] == [] and s["issues"] == []


def test_the_whole_walk_with_the_new_page(sim):
    screens = ui_crawl.crawl(sim)
    assert "m17w-gate" in {s["name"] for s in screens}
    assert [(s["name"], x) for s in screens for x in [*ui_crawl.english(s), *s["fits"], *s["issues"]]] == []
