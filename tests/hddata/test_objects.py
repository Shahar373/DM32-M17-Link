# SPDX-License-Identifier: MIT
"""HOST. Envelopes and bodies; what is not one of them is refused."""
import random

import numpy as np
import pytest
from m17link.telemetry import devtel
from m17link_hd import objects as O
from m17link_hd import voice as V


@pytest.mark.parametrize("s", ["a", "שלום עולם, מיקום חדש", "👍🏽 naïve\nzwei", "x" * 4000])
def test_text(s):
    o = O.text(s, 1700000000)
    assert O.unpack(o.pack()) == o and o.value() == {"text": s}


def test_position_d1():
    from m17link.telemetry import locv2d as D
    v = O.unpack(O.position_d1(D.encode(fix=D.FIX_3D, lat=32.1, lon=34.8, age_s=4, alt_m=50)).pack()).value()
    assert abs(v["latitude"] - 32.1) < 1e-4 and abs(v["longitude"] - 34.8) < 1e-4 and v["age_s"] == 4 and v["version"] == "D1" and v["fix_time"] is None
    for b in (D.encode(fix=D.FIX_NONE), b"\xff" * 12):
        with pytest.raises(O.ObjectError):
            O.unpack(b"\xd1\2" + bytes(8) + b)


def test_position_keeps_its_time_and_source():
    p = O.unpack(O.position(32.1, 34.8, alt_m=50, fix_time=1700000000, source="fixed").pack()).value()
    assert abs(p["latitude"] - 32.1) < 1e-4 and abs(p["longitude"] - 34.8) < 1e-4 and p["position_source"] == "fixed"
    with pytest.raises(O.ObjectError):
        O.position(91, 0)


def test_telemetry():
    t = devtel.DT1(battery_pct=77)
    v = O.unpack(O.telemetry(t).pack()).value()
    assert v["battery_pct"] == 77


@pytest.mark.parametrize("name,want", [("a.txt", "a.txt"), ("../../etc/passwd", None), ("שם.txt", "שם.txt"), ("é" * 60 + ".jpeg", None)])
def test_file(name, want):
    v = O.unpack(O.file(name, b"\0\1\2").pack()).value()
    assert v["content"] == b"\0\1\2" and "/" not in v["name"] and len(v["name"].encode()) <= 64 and v["name"] == (want or v["name"])
    assert v["name"].endswith(name.rsplit(".", 1)[-1] if "/" not in name else "passwd")


def test_voice_container():
    r = V.Recording(V.IMBE, tuple(bytes([i] * 11) for i in range(50)), True)
    assert V.Recording.unpack(r.pack()) == r and r.duration_s == 1.0
    assert len(O.voice_message(r).pack()) == V.IMBE.size(1.0)
    good = r.pack()
    for bad in (good[:-1], good + b"\0", bytes([99]) + good[1:], good[:1] + b"\x80" + good[2:], good[:2] + b"\0\0" + good[4:], b"", good[:6] + b"\1" + good[7:]):
        with pytest.raises(V.VoiceError):
            V.Recording.unpack(bad)
    with pytest.raises(V.VoiceError):
        V.Recording(V.IMBE, (bytes(11),) * 3001).pack()


@pytest.mark.parametrize("bad", [b"", b"\xd1\1", b"\xd2" + bytes([1]) + bytes(8) + b"a", b"\xd1\x09" + bytes(8) + b"a", b"\xd1\1" + bytes(8), b"\xd1\1" + bytes(8) + b"\xff",
                                 b"\xd1\1" + bytes(8) + b"a\0", b"\xd1\2" + bytes(8) + bytes(5), b"\xd1\3" + bytes(8) + bytes(3), b"\xd1\4" + bytes(8), b"\xd1\5" + bytes(9)])
def test_refused(bad):
    with pytest.raises(O.ObjectError):
        O.unpack(bad)


def test_file_digest_and_name_are_checked():
    b = bytearray(O.file("a.txt", b"hello").pack())
    b[-1] ^= 1
    with pytest.raises(O.ObjectError, match="digest"):
        O.unpack(bytes(b))
    b = O.file("abcd", b"hello").pack().replace(b"abcd", b"../x")
    with pytest.raises(O.ObjectError, match="name"):
        O.unpack(b)


def test_random_bytes_raise_only_object_error():
    r = random.Random(1)
    for _ in range(3000):
        b = bytes([0xD1, r.randrange(1, 6)]) + r.randbytes(r.randrange(0, 60))
        try:
            O.unpack(b)
        except O.ObjectError:
            pass


@pytest.mark.parametrize("name", list(V.CODECS))
def test_codecs(name):
    if not V.available(name):
        pytest.skip(f"{name}: no codec library on this computer")
    t = np.arange(8000) / 8000
    x = (6000 * np.sin(2 * np.pi * 180 * t) * (1 + np.sin(2 * np.pi * 3 * t)) / 2 + 2000 * np.sin(2 * np.pi * 720 * t)).astype(np.int16)
    r = V.encode(x, name, synthetic=True)
    y = V.decode(V.Recording.unpack(r.pack()))
    assert abs(r.duration_s - 1) < .07 and y.size >= x.size and np.abs(y.astype(float)).mean() > 200
