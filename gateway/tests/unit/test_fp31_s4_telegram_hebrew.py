# SPDX-License-Identifier: MIT
"""HOST. What a Telegram user is told is Hebrew (PD-80): every refusal, rejection and alert code has a sentence, and an
unknown one is said as unknown, with its code."""
import re
from pathlib import Path

from m17link_vgw.telegram import he

VGW = Path(__file__).resolve().parents[2] / "vgw/m17link_vgw"
HEBREW = re.compile("[א-ת]")


def found(pattern, *files):
    return {c for f in files for c in re.findall(pattern, (VGW / f).read_text(encoding="utf-8"))}


def test_every_code_has_a_hebrew_sentence():
    gate = found(r'(?:GateDecision\(False, |return False, )"(\w+)"', "radio/txgate.py", "radio/scheduler.py",
                 "radio/base.py", "core/autonomy.py")
    queued = found(r'MessageError\("(\w+)"', "core/messages.py", "core/voice.py") - {"bad_priority", "bad_state", "bad_transition", "gone",
                                                                                   "not_simulated"}       # web only
    gate |= found(r'"(arm_expired|not_armed)"', "radio/txgate.py")
    assert {"not_armed", "too_long"} <= gate | queued
    missing = sorted((gate | queued) - set(he.CODES))
    assert not missing, missing
    assert all(HEBREW.search(v) for d in (he.CODES, he.ALERTS, he.RADIO_STATE, he.ENDED) for v in d.values())


def test_every_alert_has_a_hebrew_headline():
    alerts = found(r'add\(.*?"(?:error|warning|info)", "(\w+)"', "core/gateway.py")
    assert {"radio", "internet", "held", "disk"} <= alerts
    assert not sorted(alerts - set(he.ALERTS))


def test_an_unknown_code_is_said_with_its_code():
    assert "brand_new" in he.why("brand_new") and HEBREW.search(he.why("brand_new"))
    assert "brand_new" in he.alert("brand_new")
