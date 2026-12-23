# SPDX-License-Identifier: MIT
"""HOST. The committed vectors are what the code makes, and reading them back gives the values."""
import json
import sys

from conftest import ROOT
from m17link_hd import objects as O
from m17link_hd import wire as W

sys.path.insert(0, str(ROOT / "hddata/bench"))
import make_vectors  # noqa: E402

V = json.loads(make_vectors.OUT.read_text())


def test_unchanged():
    assert make_vectors.build() == V


def test_objects_read_back():
    for k, h in V["objects"].items():
        o = O.unpack(bytes.fromhex(h))
        assert o.pack().hex() == h and k.startswith(o.kind_name) and o.object_id == 0x01020304
    assert O.unpack(bytes.fromhex(V["objects"]["text"])).value()["text"] == "שלום, HD DATA ✓"


def test_frames_read_back():
    n = 0
    for s in V["transfer"]["steps"]:
        for m in (s["burst"], s.get("answer")):
            if m and isinstance(m["frames"], list):
                got = W.decode_burst([(k, W.hard_llr(bytes.fromhex(c))) for k, c in m["frames"]])
                assert type(got).__name__ == m["type"] and got.session == 0xBEEF
                n += 1
    assert n >= 5 and [s["sender_state"] for s in V["transfer"]["steps"]].count("DELIVERED") == 1
