# SPDX-License-Identifier: MIT
"""m17link.quick_replies: the Q-3 document, validated against the firmware's own limits and UTF-8 rules."""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "host/sdk/python"))
from m17link import quick_replies as Q


def test_limits_match_the_firmware_header():
    h = (ROOT / "firmware/apps/m17l_msgr.h").read_text()
    assert f"#define M17L_MSGR_QUICK_LEN {Q.FIRMWARE.max_bytes}u" in h
    assert f"#define M17L_MSGR_QUICK {Q.FIRMWARE.max_replies}u" in h
    assert f"#define M17L_VD_TEXT_MAX {Q.MESSAGE_TEXT_MAX}u" in (ROOT / "firmware/apps/m17l_vd.h").read_text()


def test_bytes_not_letters():
    assert Q.byte_count("התקבל") == 10 and Q.byte_count("OK") == 2 and Q.byte_count("₪") == 3
    assert Q.text_problems("אצור קשר בהמשך") and "26 bytes" in Q.text_problems("אצור קשר בהמשך")[0]
    assert not Q.text_problems("אצור קשר בהמשך", Q.PROPOSED)                # fits once S2-2 lands
    assert not Q.text_problems("א" * 12) and Q.text_problems("א" * 12 + "b")   # 24 B fits, 25 B does not


def test_document_round_trip_and_rules():
    doc = Q.build(["התקבל", "בדרך", "73"])
    assert doc["format"] == "m17link.quick_replies" and doc["version"] == 1 and doc["max_bytes"] == 24
    assert Q.validate(Q.loads(Q.dumps(doc))) == []
    bad = Q.build(["ok\x07", "a\u200fb", "e\u0301", ""])
    errs = " ".join(Q.validate(bad))
    assert "control" in errs and "bidi mark" in errs and "empty" in errs
    assert Q.validate(Q.build(["e\u0301"])) == []                          # build() normalizes to NFC
    assert "not NFC" in " ".join(Q.validate({**doc, "replies": [{"id": 1, "text": "e\u0301"}]}))


def test_ids_counts_and_versions():
    doc = Q.build([str(i) for i in range(9)])
    assert any("9 replies" in e for e in Q.validate(doc))
    assert not Q.validate(doc, Q.PROPOSED)
    dup = Q.build(["a", "b"], ids=[3, 3])
    assert any("repeated" in e for e in Q.validate(dup))
    assert "newer" in Q.validate({**Q.build(["a"]), "version": 2})[0]
    assert Q.validate({**Q.build(["a"]), "extra": 1}) == []                 # unknown keys are ignored
    assert any("more than the radio" in e for e in Q.validate({**Q.build(["a"]), "max_bytes": 48}))


def test_firmware_utf8_rules():
    assert Q.firmware_utf8_ok("שלום".encode())
    assert not Q.firmware_utf8_ok(b"\xc0\xaf")            # overlong
    assert not Q.firmware_utf8_ok(b"\xed\xa0\x80")        # surrogate
    assert not Q.firmware_utf8_ok(b"a\x00b")
    assert not Q.firmware_utf8_ok("ש".encode()[:1])       # cut
