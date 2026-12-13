# SPDX-License-Identifier: MIT
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "host/sdk/python"))
from m17link import payloads as PL  # noqa: E402
from m17link.ports import PortBusy, PortRegistry  # noqa: E402


@pytest.mark.parametrize("text", ["שלום עולם", "אני בדרך לנקודה 12", "Radio A התקבל בשעה 18:30",
                                  "המרחק הוא 1500 מטר", "בדיקה ABC 123 שלום"])
def test_hebrew_is_utf8_and_rtl(text):
    p = PL.make("hebrew", text)
    assert p.data == text.encode("utf-8") and p.data.decode() == text   # stored in logical order, never reversed
    c = PL.classify(p.data)
    # paragraph direction follows the first strong character (Unicode bidi P2): "Radio A ..." is an LTR paragraph
    assert c["kind"] == "hebrew" and c["text"] == text and c["rtl"] == (not text.startswith("Radio"))


def test_rtl_detection_uses_first_strong_character():
    assert not PL.is_rtl("Radio A התקבל")
    assert PL.is_rtl("123 שלום")
    assert not PL.is_rtl("12345")


def test_hex_json_csv():
    assert PL.make("hex", "0x01, 0x02 ff\n10").data == b"\x01\x02\xff\x10"
    for bad in ("abc", "zz"):
        with pytest.raises(PL.PayloadError):
            PL.make("hex", bad)
    assert PL.make("json", '{ "a" : "ש" }').data == '{"a":"ש"}'.encode()
    with pytest.raises(PL.PayloadError, match="JSON"):
        PL.make("json", "{bad")
    assert PL.make("csv", "a,b\n1,2\n").data == b"a,b\n1,2\n"
    with pytest.raises(PL.PayloadError):
        PL.make("csv", "")
    with pytest.raises(PL.PayloadError):
        PL.make("text", "a\x00b")


def test_files(tmp_path):
    t = tmp_path / "note.txt"
    t.write_text("שלום", encoding="utf-8")
    assert PL.make("text-file", str(t)).name == "note.txt"
    b = tmp_path / "blob.bin"
    b.write_bytes(b"\xff\xfe\x00")
    with pytest.raises(PL.PayloadError, match="UTF-8"):
        PL.make("text-file", str(b))
    assert PL.make("binary-file", str(b)).data == b"\xff\xfe\x00"
    with pytest.raises(PL.PayloadError):
        PL.make("binary-file", str(tmp_path / "missing"))
    with pytest.raises(PL.PayloadError):
        PL.make("binary-file", str(b), max_file=2)


def test_classify_binary_and_invalid_utf8():
    assert PL.classify(b"\xff\xfe")["kind"] == "binary"
    assert PL.classify(b"a\x00b")["kind"] == "binary"
    assert PL.classify(b'{"x": 1}')["kind"] == "json"


def test_safe_names_and_no_overwrite(tmp_path):
    assert PL.safe_name("../../etc/passwd") == "passwd"
    assert PL.safe_name("C:\\x\\a:b?.txt") == "a_b_.txt"
    assert PL.safe_name("CON.txt") == "_CON.txt"
    assert PL.safe_name("") == "received.bin"
    p1 = PL.write_new(tmp_path, "a.txt", b"1")
    p2 = PL.write_new(tmp_path, "a.txt", b"2")
    assert p1 != p2 and p1.read_bytes() == b"1" and p2.name == "a (2).txt"


def test_port_registry():
    r = PortRegistry()
    r.claim("simulation", "A")
    r.claim("simulation", "B")           # simulations are per owner
    r.claim("COM4", "A")
    r.claim("COM4", "A")                 # idempotent for the owner
    with pytest.raises(PortBusy):
        r.claim("com4", "B")
    r.release("COM4", "B")               # not the owner: no effect
    assert r.owner("COM4") == "A"
    r.release_all("A")
    r.claim("COM4", "B")
