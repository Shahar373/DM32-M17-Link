# SPDX-License-Identifier: MIT
"""RC2.3 C3 receive parser (m17link.telemetry.rc23rx) against the C2 FIRMWARE golden packets; alert fix_restored.
HOST + SIMULATION. Nothing here transmits."""
import json
import pathlib
import struct
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "host/sdk/python")]

from m17link import vdata  # noqa: E402
from m17link.telemetry import rc23rx  # noqa: E402
from m17link.telemetry.alerts import AlertConfig, AlertEngine, MockSink  # noqa: E402
from m17link.telemetry.model import make  # noqa: E402

GOLD = json.loads((ROOT / "docs/rc2-3/golden/c2_golden_packets.json").read_text())


@pytest.mark.parametrize("kind", ["v1", "d1", "dt1"])
def test_golden_packets_parse_to_their_kind_and_id(kind):
    for e in GOLD[kind]:
        raw = bytes.fromhex(e["hex"])
        p = rc23rx.parse(raw)
        assert p.kind == kind and p.vd_id == e["vd_id"] and p.flags == 0
        assert rc23rx.kind_of(raw) == kind


def test_rejects_carry_a_reason():
    raw = bytes.fromhex(GOLD["dt1"][0]["hex"])
    bad = raw[:-1] + bytes([raw[-1] ^ 0xFF])
    with pytest.raises(rc23rx.Rc23Reject) as e:
        rc23rx.parse(bad)
    assert e.value.reason == "crc"
    txt = bytes([vdata.MAGIC, vdata.TEXT, 0, 0, 1, 2]) + b"hi"
    txt += struct.pack(">H", vdata.crc16(txt))
    with pytest.raises(rc23rx.Rc23Reject) as e:
        rc23rx.parse(txt)
    assert e.value.reason == "not_rc23" and rc23rx.kind_of(txt) is None


def test_fix_restored_follows_lost_fix_once():
    sink = MockSink()
    a = AlertEngine(AlertConfig(cooldown_s=0), sinks=[sink])
    a.observe(make("4X1XYZ", 0.0, latitude=32.0, longitude=34.0, fix_valid=True))
    a.observe(make("4X1XYZ", 10.0, fix_valid=False))
    a.observe(make("4X1XYZ", 20.0, latitude=32.0, longitude=34.0, fix_valid=True))
    a.observe(make("4X1XYZ", 30.0, latitude=32.0, longitude=34.0, fix_valid=True))
    assert [x.kind for x in sink.alerts] == ["lost_fix", "fix_restored"]
