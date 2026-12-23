# SPDX-License-Identifier: MIT
"""HOST. Every reason for which something is not sent has a sentence in Hebrew and in English, on every page that can show it. The codes are read from the
code that produces them, so that a new one without a sentence fails here."""
import re
from pathlib import Path

import pytest

from m17link_vgw import _paths

GW = Path(__file__).resolve().parents[2]
VGW, I18N = GW / "vgw/m17link_vgw", GW / "frontend/src/i18n"
pytestmark = pytest.mark.skipif(not _paths.have("m17link_hd"), reason="hddata/ is not in this checkout")


def texts(lang):
    s = (I18N / f"{lang}.ts").read_text(encoding="utf-8")
    return {k: a or b for k, a, b in re.findall(r"""'([\w.]+)': (?:'((?:[^'\\]|\\.)*)'|"([^"]*)")""", s)}


def grab(name, *patterns):
    s = (VGW / name).read_text(encoding="utf-8")
    return {c for p in patterns for m in re.findall(p, s) for c in ([m] if isinstance(m, str) else m) if c}


def codes():
    from m17link_hd import liveif, rawif, wire
    gate = grab("radio/txgate.py", r'GateDecision\(False, "(\w+)"', r'"(arm_expired)"', r'"(not_armed)"') | \
        grab("radio/scheduler.py", r'GateDecision\(False, "(\w+)"') | grab("radio/base.py", r'return False, "(\w+)", ')
    gate |= grab("core/autonomy.py", r'GateDecision\(False, "(\w+)"')
    # answers of the page that starts an autonomous session, and a failure while the gateway builds a telemetry packet: not shown on these pages
    gate -= {"prepare_error", "autonomy_disabled", "bad_duration", "not_applicable", "physical_autonomy_not_authorized"}
    radio = {r for r in rawif.REASONS.values() if r}
    live = {r for r in liveif.WHY.values() if r}
    trx = grab("radio/dm32/hdtrx.py", r'else "(\w+)"', r'return "(\w+)"', r'(?:else|if .*? else|return) "(\w+)" if', r'"(\w+)" if s\[', r'"(\w+)" if (?:not )?s\[', r'blocked = "(\w+)"') | \
        grab("core/hddata.py", r'^    "(\w+)": "', r'return "(m17_turn|gate_busy|\w+)"') - \
        {"simulator", "dm32", "duplicates", "stored", "refused_mixed"}        # sources, and results of taking an object into the tables
    voice = grab("radio/dm32/hdvoice.py", r'else "(\w+)"', r'return "(\w+)"', r'"(\w+)" if (?:not )?f &', r'"(\w+)" if self\.\w+ else', r'_final\("\w+", "(\w+)"') | \
        grab("radio/dm32/__init__.py", r'CallRefused\("(\w+)"', r'return "(\w+_\w+)"') | grab("core/ptt.py", r'PttRefused\("(\w+)"')
    arq = {r for r in wire.REASONS.values()} | {r for f in ("arq", "station") for r in re.findall(
        r'(?:give_up\(|_end\(\w+, |blocked = None, |reason = )"(\w+)"', Path(liveif.__file__).with_name(f"{f}.py").read_text(encoding="utf-8"))}
    return {"hd.w": gate | radio | arq | trx, "ptt.w": gate | live | voice, "ptt.e": live | voice, "wait": gate | live | {"radio_mode", "radio_not_armed", "tx_inhibited"},
            "pr.w": voice & {"radio_mode", "radio_not_armed", "tx_inhibited"} | {"codec_missing", "firmware_interface", "receive_only", "hd_live_off"} | trx}


@pytest.mark.parametrize("lang", ["en", "he"])
def test_every_reason_has_a_sentence(lang):
    t, all_codes = texts(lang), codes()
    assert {"radio_mode", "real_tx_off", "firmware_rx_only", "radio_silent", "imbe_unavailable"} <= all_codes["ptt.w"], "the codes are not found in the code any more"
    assert {"channel_stale", "firmware_too_old", "hd_data_off", "m17_turn", "waited_too_long"} <= all_codes["hd.w"], sorted(all_codes["hd.w"])
    missing = {f"{p}.{c}" for p, cs in all_codes.items() for c in cs if not (t.get(f"{p}.{c}") or t.get(f"why.{c}"))}
    assert not missing, sorted(missing)
    if lang == "he":
        assert not [k for k, v in t.items() if k.startswith("why.") and not re.search("[א-ת]", v)]


def test_both_languages_have_the_same_reasons():
    a, b = ({k for k in texts(x) if k.startswith("why.")} for x in ("en", "he"))
    assert a == b and len(a) > 40
