# SPDX-License-Identifier: MIT
"""tools/quick_replies.py: the desktop's JSON (m17link.quick_replies v1) <-> the radio's compact record. The record
bytes are the same ones tests/unit/test_m17l_apps.c checks against the firmware codec (m17l_quick.c)."""
import importlib.util
import json
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("quick_replies", ROOT / "tools/quick_replies.py")
qr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(qr)

DOC = {"format": "m17link.quick_replies", "version": 1, "max_bytes": 48,
       "replies": [{"id": 5, "text": "התקבל"}, {"id": 3, "text": "בדרך"}, {"id": 99, "text": "OK 73"}]}
REC = "515201033000050ad794d7aad7a7d791d79c0308d791d793d7a8d79a63054f4b203733c603"


def test_crc_check_value():
    assert qr.crc16(b"123456789") == 0x29B1


def test_doc_to_record_matches_firmware_bytes():
    assert qr.encode(qr.check_doc(DOC, 12, 48), 48).hex() == REC


def test_record_round_trip_keeps_ids_and_order():
    doc = qr.decode(bytes.fromhex(REC))
    assert [r["id"] for r in doc["replies"]] == [5, 3, 99]
    assert doc["replies"][0]["text"] == "התקבל" and "radio" not in doc   # a SET record has no slot count


def test_radio_get_record_reports_limits():
    rec = bytearray(qr.encode([(1, b"QSL")], 24))
    rec[5] = 8
    rec[-2:] = qr.crc16(bytes(rec[:-2])).to_bytes(2, "big")
    assert qr.decode(bytes(rec))["radio"] == {"slots": 8, "max_bytes": 24}


@pytest.mark.parametrize("change,code", [
    (lambda d: d["replies"].append({"id": 5, "text": "x"}), "dup_id"),
    (lambda d: d["replies"].append({"id": 0, "text": "x"}), "id"),
    (lambda d: d["replies"].append({"id": 100, "text": "x"}), "id"),
    (lambda d: d["replies"].append({"id": True, "text": "x"}), "id"),
    (lambda d: d["replies"].append({"id": 7, "text": ""}), "text"),
    (lambda d: d["replies"].append({"id": 7, "text": "a‏b"}), "text"),       # RLM
    (lambda d: d["replies"].append({"id": 7, "text": "a\x01"}), "text"),
    (lambda d: d["replies"].append({"id": 7, "text": "é"}), "text"),         # not NFC
    (lambda d: d["replies"].append({"id": 7, "text": "א" * 25}), "long"),          # 50 bytes > 48
    (lambda d: d.update(version=2), "version"),
    (lambda d: d.update(format="other"), "format"),
])
def test_refusals_are_whole(change, code):
    d = json.loads(json.dumps(DOC))
    change(d)
    with pytest.raises(qr.QuickError) as e:
        qr.check_doc(d, 12, 48)
    assert e.value.code == code


def test_limits_follow_the_radio():
    d = {"format": "m17link.quick_replies", "version": 1,
         "replies": [{"id": i + 1, "text": "א" * 12} for i in range(9)]}       # 24 bytes each
    with pytest.raises(qr.QuickError) as e:
        qr.check_doc(d, 8, 24)
    assert e.value.code == "count"
    assert len(qr.check_doc(d, 12, 48)) == 9
    d["replies"][0]["text"] = "א" * 13                                           # 26 bytes
    with pytest.raises(qr.QuickError):
        qr.check_doc(d, 12, 24)


def test_unknown_keys_ignored_and_bad_records_refused():
    d = json.loads(json.dumps(DOC))
    d["note"] = "studio extra"
    assert len(qr.check_doc(d, 12, 48)) == 3
    rec = bytearray(bytes.fromhex(REC))
    rec[-1] ^= 1
    with pytest.raises(qr.QuickError) as e:
        qr.decode(bytes(rec))
    assert e.value.code == "crc"
    with pytest.raises(qr.QuickError):
        qr.decode(b"QR")


def test_cli(tmp_path, capsys):
    f = tmp_path / "q.json"
    f.write_text(json.dumps(DOC, ensure_ascii=False), encoding="utf-8")
    assert qr.main(["to-record", str(f), "--slots", "12", "--max-bytes", "48"]) == 0
    assert capsys.readouterr().out.strip() == REC
    assert qr.main(["check", str(f)]) == 0                                        # fits the default 8 x 24
    assert qr.main(["check", str(f), "--max-bytes", "8"]) == 1                    # "התקבל" is 10 bytes: refused
    assert qr.main(["to-json", REC]) == 0
