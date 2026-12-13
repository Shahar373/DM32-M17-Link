# SPDX-License-Identifier: MIT
"""tnc_status.py decodes the GET_INFO/GET_STATUS extension (KISS_INTERFACE.md 2.1)."""
import importlib.util
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "host/sdk/python"))
_spec = importlib.util.spec_from_file_location("tnc_status", ROOT / "tools/diagnostics/tnc_status.py")
ts = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ts)

from m17link import kiss as K  # noqa: E402


def _info(caps, ext=b""):
    return K.TncInfo(1, "fw", caps, "prof", 120).pack() + ext


def _status_v1():
    return bytes([1, 0, 0]) + bytes(24)


def test_v1_answer_has_no_extension():
    lines = ts.report(_info(0x0F), _status_v1())
    assert "status_ext=no" in lines
    assert not any(l.startswith("zero_fill") for l in lines)


def test_v2_fields_decode():
    info = _info(0x0F | ts.CAP_STATUS_EXT, bytes([1, 7]) + (0x1234).to_bytes(6, "big"))
    ext = bytes([2, 0x03]) + (5).to_bytes(4, "big") + (9).to_bytes(4, "big") + bytes([7, 7, 2, 42, 3, 8, 0x1F])
    lines = ts.report(info, _status_v1() + ext)
    for want in ["status_ext=yes", "channel_can=7", "own_address=4660", "on_air=True", "tx_inhibit=True",
                 "zero_fill=5", "tx_completed=9", "last_refusal=7", "last_result=2", "result_seq=42", "queued=3",
                 "capacity=8", "valid_text=zero_fill,on_air/end,queue,inhibit,refusal"]:
        assert want in lines, want
    assert not any(l.startswith("channel_busy") for l in lines)  # not valid without 0x20


def test_unknown_values_and_v1_ext_layout():
    ext = bytes([1, 0]) + (0xFFFFFFFF).to_bytes(4, "big") + bytes(4) + bytes([0xFF, 0])
    d = ts.decode_status_ext(_status_v1() + ext)
    assert d["zero_fill"] is None and d["status_ext_version"] == 1 and "last_result" not in d
    ext2 = bytes([2, 0]) + bytes(8) + bytes([0, 99, 0, 0, 0xFF, 0xFF, 0])
    d2 = ts.decode_status_ext(_status_v1() + ext2)
    assert d2["queued"] is None and d2["capacity"] is None and d2["last_refusal_text"] == "unknown (99)"
