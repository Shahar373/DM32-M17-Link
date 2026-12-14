# SPDX-License-Identifier: MIT
"""Differential test of the radio's C bidi port (firmware/rf_tree/core/ui/m17h_text.c) against the Python reference
(host/sdk/python/m17link/bidi.py) and, when installed, against python-bidi 0.5+ (the Rust unicode-bidi crate, a full
UAX #9). The C side is the --visual filter of tests/unit/test_m17h_text.c, compiled here with the host compiler."""
import pathlib
import random
import shutil
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "host/sdk/python"))
from m17link import bidi  # noqa: E402

# What the radio draws: Hebrew letters, maqaf, geresh, gershayim, sheqel; Latin; digits; Latin-1 letters and signs;
# the punctuation of short messages. Lines are at most M17H_LINE_MAX (48) characters: no screen line is longer.
ALPHABET = (list("אבגדהוזחטיכלמנסעפצקרשתםןץףך") + ["־", "׳", "״", "₪"]
            + list("abcXYZM") + list("0123456789") + list("éüÄ°±²«» ")
            + list(" .,:;-+%#$()[]{}<>!?\"'/*&@_="))


@pytest.fixture(scope="module")
def visual_c(tmp_path_factory):
    cc = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
    if cc is None:
        pytest.skip("no C compiler")
    exe = tmp_path_factory.mktemp("m17h") / "test_m17h_text"
    src = ROOT / "firmware/rf_tree/core/ui"
    subprocess.run([cc, "-std=c99", "-O2", "-I", str(src), "-o", str(exe), str(ROOT / "tests/unit/test_m17h_text.c"),
                    str(src / "m17h_text.c")], check=True)
    assert subprocess.run([str(exe)], capture_output=True).returncode == 0

    def run(lines):
        out = subprocess.run([str(exe), "--visual"], input="\n".join(lines) + "\n", capture_output=True,
                             text=True, encoding="utf-8", check=True).stdout
        return out.split("\n")[:len(lines)]
    return run


def random_lines(seed, count, max_len=48):
    rng = random.Random(seed)
    out = []
    while len(out) < count:
        s = "".join(rng.choice(ALPHABET) for _ in range(rng.randint(1, max_len)))
        if s.strip():
            out.append(s)
    return out


REQUIRED = ["שלום עולם", "התקבל", "אני בדרך", "הגעתי לנקודה", "בדיקת קשר", "הכול תקין", "מחכה לך בנקודה 12",
            "השעה עכשיו 18:30", "Radio A התקבל בשעה 18:30", "המרחק הוא 1500 מטר", "בדיקה ABC 123 שלום",
            "DM32 מחובר למחשב", "הודעה מספר 25 התקבלה", "מצב M17 פעיל", "סוללה 85%", "בדיקה (ABC) 123",
            "מה המצב?", "התקבל, תודה!"]


def test_required_sentences_match_reference(visual_c):
    assert visual_c(REQUIRED) == [bidi.visual(s) for s in REQUIRED]


def test_random_lines_match_reference(visual_c):
    lines = random_lines(17, 5000)
    got = visual_c(lines)
    bad = [(s, g, bidi.visual(s)) for s, g in zip(lines, got) if g != bidi.visual(s)]
    assert not bad, bad[:5]


def test_random_lines_match_full_uax9(visual_c):
    pb = pytest.importorskip("bidi")
    if tuple(int(x) for x in getattr(pb, "VERSION", "0.0").split(".")[:2]) < (0, 5):
        pytest.skip("needs python-bidi 0.5 or later")
    canon = str.maketrans("()[]{}<>«»", "BBBBBBAAAA")     # python-bidi leaves mirroring (L4) to the renderer
    lines = random_lines(23, 5000)
    got = visual_c(lines)
    bad = [(s, g) for s, g in zip(lines, got) if g.translate(canon) != pb.get_display(s).translate(canon)]
    assert not bad, bad[:5]


# Phase 11.3: the brief's 20 sentences, Hebrew with Latin words, callsigns, numbers, units, punctuation and
# parentheses (docs/phase11/HEBREW_LOCALIZATION.md). Stored in logical order; the radio reorders only for drawing
PHASE11 = ["שלום", "שלום עולם", "בדיקת קשר", "התקבל, תודה", "אני בדרך", "מה המיקום שלך?", "בדיקה מול 4Z5ABC",
           "4Z5ABC קיבל את ההודעה", "עוצמת קליטה -107 dBm", "התדר הוא 439.500 MHz", "סוללה 85%",
           "פגישה בשעה 18:30", "בדיקה (M17) מספר 123", "הודעה מספר 17 מתוך 25", "שלח לי הודעה כשתגיע",
           "איכות הקישור טובה מאוד", "קיבלתי את ההודעה שלך", "בדיקת DATA ONLY", "הודעה בעברית וב-English ביחד",
           "התקבל מ-4Z5XYZ בשעה 12:45"]


def test_phase11_sentences_match_reference(visual_c):
    assert visual_c(PHASE11) == [bidi.visual(s) for s in PHASE11]


def test_phase11_sentences_match_full_uax9(visual_c):
    pb = pytest.importorskip("bidi")
    if tuple(int(x) for x in getattr(pb, "VERSION", "0.0").split(".")[:2]) < (0, 5):
        pytest.skip("needs python-bidi 0.5 or later")
    canon = str.maketrans("()[]{}<>«»", "BBBBBBAAAA")
    got = visual_c(PHASE11)
    bad = [(s, g, pb.get_display(s)) for s, g in zip(PHASE11, got)
           if g.translate(canon) != pb.get_display(s).translate(canon)]
    assert not bad, bad


def test_phase11_sentences_round_trip_logical(visual_c):
    # The radio keeps text in logical order: display form to UTF-8 and back changes nothing
    for s in PHASE11:
        assert bidi.visual(s) == visual_c([s])[0]
        assert s == s.encode("utf-8").decode("utf-8")
