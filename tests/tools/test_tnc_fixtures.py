# SPDX-License-Identifier: MIT
"""The firmware TNC's serialized GET_INFO/GET_STATUS answers (tests/fixtures/tnc_status_fixtures.json, made by
tests/unit/gen_tnc_fixtures.c) decode to what each case says. SIMULATION fixtures: the TNC code is the radio's, the
radio around it is faked."""
import importlib.util
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "host/sdk/python"))
_spec = importlib.util.spec_from_file_location("tnc_status", ROOT / "tools/diagnostics/tnc_status.py")
ts = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ts)

from m17link import kiss as K  # noqa: E402

FIX = json.loads((ROOT / "tests/fixtures/tnc_status_fixtures.json").read_text())
CASES = {c["name"]: c for c in FIX["cases"]}


def args(name):
    return bytes.fromhex(CASES[name]["args_hex"])


def ext(name):
    return ts.decode_status_ext(args(name))


def test_wire_frames_hold_the_args():
    for c in FIX["cases"]:
        wire = bytes.fromhex(c["wire_hex"])
        assert wire[0] == 0xC0 and wire[-1] == 0xC0 and wire[1] == 0x06    # KISS SetHardware on port 0
        assert wire[2:6] == b"M17L" and wire[7] == (c["opcode"] | 0x80)
        assert bytes.fromhex(c["args_hex"]) in wire  # no byte needed escaping in these cases


def test_v1_answers_are_unchanged():
    info = K.TncInfo.unpack(args("info_v1"))
    assert info.capabilities & ts.CAP_STATUS_EXT == 0 and info.profile == "m17link-daily"
    assert len(args("status_v1")) == ts.STATUS_V1_LEN and ts.decode_info_ext(args("info_v1")) == {}


def test_info_extension():
    info = K.TncInfo.unpack(args("info_ext"))
    assert info.capabilities & ts.CAP_STATUS_EXT
    e = ts.decode_info_ext(args("info_ext"))
    assert e["info_ext_version"] == 1 and e["channel_can"] == 5 and e["own_address"] != 0


def test_status_sequence():
    idle = ext("status_idle")
    assert idle["status_ext_version"] == 3 and idle["last_result"] == 0 and idle["result_seq"] == 0
    assert idle["zero_fill"] == 0 and idle["capacity"] == 8 and idle["channel_can"] == 5
    assert ext("status_refused_not_armed")["last_refusal"] == 1
    inh = ext("status_inhibit")
    assert inh["tx_inhibit"] and inh["last_refusal"] == 2
    dr = ext("status_draining")
    assert args("status_draining")[2] == 0 and dr["on_air"] and dr["queued"] == 3
    assert ext("status_still_on_air")["last_refusal"] == 7
    sent = ext("status_sent")
    assert sent["last_result"] == 1 and sent["tx_completed"] == 1 and not sent["on_air"]
    zf = ext("status_sent_zero_fill")
    assert zf["last_result"] == 2 and zf["zero_fill"] == 2 and zf["tx_completed"] == 2
    assert ext("status_aborted_in_drain")["last_result"] == 3
    rr = ext("status_radio_refused")
    assert rr["last_result"] == 6 and rr["last_refusal"] == 3
    seqs = [ext(n)["result_seq"] for n in ["status_idle", "status_refused_not_armed", "status_inhibit",
                                           "status_still_on_air", "status_sent", "status_sent_zero_fill",
                                           "status_aborted_in_drain", "status_radio_refused"]]
    assert seqs == sorted(seqs) and len(set(seqs)) == len(seqs)   # every new outcome moves result_seq


def test_rx_only_reports_unknown_not_zero():
    r = ext("status_rx_only")
    assert r["zero_fill"] is None and r["queued"] is None and r["capacity"] is None and r["tx_inhibit"]
    assert r["valid_text"] == "inhibit,refusal"


def test_status_v3_per_transaction_fields():
    """Phase 9 (S2-B): the read-only decoder shows each transaction's own result."""
    sent = ext("status_sent")
    assert sent["stream_result"] == 1 and sent["stream_result_text"] and sent["stream_drops"] == 0
    assert ext("status_idle")["stream_id"] == 0 and ext("status_idle")["packet_id"] == 0
