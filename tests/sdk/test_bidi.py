# SPDX-License-Identifier: MIT
import pathlib
import random
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "host/sdk/python"))
from m17link import bidi  # noqa: E402

CASES = {  # logical -> display order (left to right), derived by hand from UAX #9 and cross-checked
    "שלום עולם": "םלוע םולש",
    "אני בדרך לנקודה 12": "12 הדוקנל ךרדב ינא",
    "Radio A התקבל בשעה 18:30": "Radio A 18:30 העשב לבקתה",
    "המרחק הוא 1500 מטר": "רטמ 1500 אוה קחרמה",
    "בדיקה ABC 123 שלום": "םולש ABC 123 הקידב",
    "(הודעה) test": "test (העדוה)",
    "Hello world 42": "Hello world 42",
}


@pytest.mark.parametrize("logical,display", CASES.items())
def test_known_lines(logical, display):
    assert bidi.visual(logical) == display


def test_paragraph_direction_and_wrapping():
    assert bidi.paragraph_level("123 שלום") == 1 and bidi.paragraph_level("A שלום") == 0
    lines = bidi.visual_lines("אני בדרך לנקודה 12 ומשם הביתה", width=12)
    assert [lv for _, lv in lines] == [1, 1, 1]
    # wrapping is done on logical order: every logical word stays whole and in its own line order
    assert bidi.wrap("אני בדרך לנקודה 12 ומשם הביתה", 12) == ["אני בדרך", "לנקודה 12", "ומשם הביתה"]
    assert bidi.wrap("abcdefghijklmnop", 5) == ["abcde", "fghij", "klmno", "p"]


def test_differential_against_python_bidi():
    """Random Hebrew/Latin/digit/punctuation lines against an independent full UAX #9 implementation."""
    try:
        from bidi.algorithm import get_display
    except ImportError:
        get_display = pytest.importorskip("bidi").get_display
    rng = random.Random(9)
    alphabet = list("אבגדהוזחטיכלמנסעפצקרשתםןץףך") + list("abcXYZ") + list("0123456789") + list(" .,:-+%()!?\"'/")
    for _ in range(3000):
        s = "".join(rng.choice(alphabet) for _ in range(rng.randint(1, 30))).strip()
        if s:
            assert bidi.visual(s) == get_display(s), repr(s)
