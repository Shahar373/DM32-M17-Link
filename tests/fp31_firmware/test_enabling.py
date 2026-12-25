# SPDX-License-Identifier: MIT
"""The FP3.1 enabling package: numbers and formats agree between C, Python and the documents, and FP3 stays as it was."""
import json
import pathlib
import re
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "host/sdk/python"), str(ROOT / "tools/fwmatrix")]
from m17link import kiss  # noqa: E402
import resource_report  # noqa: E402

HEADER = (ROOT / "host/kiss/include/m17link/kiss.h").read_text()
DATA = ROOT / "docs/fp31/s3/data"


def c_value(name: str) -> int:
    m = re.search(rf"\b{name}\s*(?:=\s*)?\(?(0x[0-9A-Fa-f]+|\d+)u?(?:\s*<<\s*(\d+))?", HEADER)
    return int(m[1], 0) << int(m[2] or 0)


@pytest.mark.parametrize("name", ["OP_ROLE_GET", "OP_HOST_ATTACH", "OP_HOST_DETACH", "OP_IDENT", "OP_LINK_REPORT", "CAP_IDENT", "CAP_ROLE_AUTO",
                                  "CAP_LINK_REPORT", "ROLEREC_LEN", "ATTACH_LEN", "IDENT_LEN", "HOSTCAP_REQUIRED", "HOSTCAP_NO_REPLAY"])
def test_c_and_python_agree(name):
    assert c_value("M17L_" + name) == getattr(kiss, name)


def test_assignments_do_not_collide():
    bits = re.findall(r"#define M17L_CAP_\w+\s+\(1u << (\d+)\)", HEADER)
    assert len(bits) == len(set(bits)) and "7" not in bits and "23" not in bits
    ops = re.findall(r"M17L_OP_\w+ = (0x[0-9A-F]+)", HEADER)
    assert len(ops) == len(set(ops))


def record(**kw) -> bytes:
    b = bytearray(20)
    b[0], b[2], b[3], b[4], b[8] = 1, 1, 3, 63, 0
    b[6] = 1
    b[10:12] = (15).to_bytes(2, "big")
    b[12:16] = (7).to_bytes(4, "big")
    for k, v in kw.items():
        b[int(k[1:])] = v
    return bytes(b)


def test_role_record():
    r = kiss.RoleRecord.unpack(record())
    assert (r.requested, r.effective, r.source, r.why, r.heartbeat_age_s, r.nonce) == ("auto", "gateway", "auto", None, 1.5, 7)
    assert {"host_session", "host_role_declared", "callsign_match"} <= set(r.evidence)          # contract C5's names
    assert kiss.RoleRecord.unpack(record() + b"more").attached                                    # additive
    assert kiss.RoleRecord.unpack(record(_1=9)).requested == "unknown"
    assert kiss.RoleRecord.unpack(record(_10=0xFF, _11=0xFF)).heartbeat_age_s is None
    for bad in (b"", record()[:19], record(_0=2)):
        with pytest.raises(ValueError):
            kiss.RoleRecord.unpack(bad)


def test_attach_and_ident():
    a = kiss.attach_args(0x010203040506, 0x11223344)
    assert a.hex() == "0101" + "010203040506" + "00000007" + "11223344" and len(a) == kiss.ATTACH_LEN
    for bad in (0, 1 << 32):
        with pytest.raises(ValueError):
            kiss.attach_args(1, bad)
    assert kiss.parse_attach(b"\x06" + record())[0] == "stale_nonce"
    u = kiss.UnitIdent.unpack(bytes([1, 1, *range(1, 9), 0xEF, 0x40, 0x18]))
    assert (u.unit_id, u.data_flash_jedec) == ("0102030405060708", "ef4018")
    assert kiss.UnitIdent.unpack(bytes([1, 0] + [0] * 11)) is None                                 # none read: none invented
    assert kiss.UnitIdent.unpack(bytes([1, 1] + [0] * 11)) is None


def test_fp3_capability_word_has_no_new_bit():
    fp3 = 0
    for b in (0, 1, 2, 3, 5, 8, 9, 10, 11, 12, 13, 14, 16, 17, 18, 19):
        fp3 |= 1 << b
    assert not fp3 & (kiss.CAP_IDENT | kiss.CAP_ROLE_AUTO | kiss.CAP_LINK_REPORT)


def test_cps_limits_match_the_firmware_sources():
    d = json.loads((DATA / "cps_limits.json").read_text())
    assert d["names"]["hebrew_allowed"] is False and d["scan_lists"]["supported"] is False
    tree = ROOT / "firmware/_work/pr"
    if not (tree / "core/codeplug/codeplug.h").exists():
        pytest.skip("no firmware tree: firmware/scripts/fetch_radiofoundry.sh")
    for name, e in d["limits"].items():
        p = tree / e["source"]
        if e["source"].startswith("m17link_apps/"):
            p = ROOT / "firmware/apps" / p.name
        m = re.search(rf"#define\s+{e['define']}\s+\(?(\d+)", p.read_text())
        assert m and int(m[1]) == e["value"], name


def test_baseline_is_the_documented_one():
    r = json.loads((DATA / "resources-fp3-full-5ea1b0d.json").read_text())
    assert r["used"]["flash"] == 764152 and r["used"]["ram"] == 177280 and r["tasks"]["ui"]["free"] == 636
    assert r["image_sha256"] == "b880de69ad9a9b1eb62cf09afdf853687028c8a23c3b2dd1771023605e0962be"
    assert not resource_report.over_budget(r["used"])
    assert len(resource_report.over_budget({"flash": 765_953, "ram": 179_738})) == 2
    assert not resource_report.over_budget({"flash": 765_952, "ram": 179_737})


def test_new_names_are_free_in_the_firmware():
    """kiss.h is included beside every one of these: a name used twice stops the firmware build, not the host build."""
    new = set(re.findall(r"\bM17L_(?:ROLEREC|ATTACH|IDENT|HOSTCAP|POLICY|ROLESRC|REV|ROLEWHY|RRF)_\w+", HEADER))
    assert len(new) > 40
    for d in ("firmware/apps", "firmware/rf_tree", "firmware/overlays"):
        for f in (ROOT / d).rglob("*"):
            if f.suffix in (".h", ".patch"):
                defined = set(re.findall(r"^\+?\s*(?:#define\s+)?(M17L_\w+)\s*(?:=|,)", f.read_text(errors="replace"), re.M))
                assert not defined & new, f
