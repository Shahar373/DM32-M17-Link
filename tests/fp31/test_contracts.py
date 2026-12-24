# SPDX-License-Identifier: MIT
"""The FP3.1 coordination package against the code it describes (docs/fp31). Standard library and pytest only."""
import ast
import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "host/sdk/python"), str(ROOT / "gateway")]
DOCS = ROOT / "docs" / "fp31"
EXAMPLES = sorted((DOCS / "examples").glob("*.json"))
CONTRACTS = (DOCS / "SHARED_CONTRACTS.md").read_text(encoding="utf-8")

spec = importlib.util.spec_from_file_location("check_ownership", ROOT / "tools" / "fp31" / "check_ownership.py")
ownership = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ownership)


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.name)
def test_example_is_json_with_an_envelope(path):
    d = json.loads(path.read_text(encoding="utf-8"))
    assert ("schema" in d and "version" in d) or {"seq", "ts", "type", "data"} <= set(d)


def test_message_states_are_the_gateways():
    tree = ast.parse((ROOT / "gateway/vgw/m17link_vgw/core/messages.py").read_text(encoding="utf-8"))
    names = next([e.id for e in n.value.elts] for n in tree.body
                 if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "STATES")
    section = CONTRACTS.split("## C12.")[1].split("## C13.")[0]
    assert all(f"`{s}`" in section for s in names), names


def sdk_kiss():
    from m17link import kiss
    return kiss


def test_capability_bits_and_operations_are_the_assigned_ones():
    """S3 assigned bits 20-22 and operations 0x0B-0x0F (docs/fp31/s3/ENABLING.md). Bits 7 and 23 stay free; no two names share a number."""
    k = sdk_kiss()
    caps = {n: v for n, v in vars(k).items() if n.startswith("CAP_") and isinstance(v, int)}
    assert all(v and not v & (v - 1) for v in caps.values()) and len(set(caps.values())) == len(caps)
    bits = {n: v.bit_length() - 1 for n, v in caps.items()}
    assert (bits["CAP_IDENT"], bits["CAP_ROLE_AUTO"], bits["CAP_LINK_REPORT"]) == (20, 21, 22)
    assert not set(bits.values()) & {7, 23} and max(bits.values()) == 22
    assert [k.OP_ROLE_GET, k.OP_HOST_ATTACH, k.OP_HOST_DETACH, k.OP_IDENT, k.OP_LINK_REPORT] == list(range(0x0B, 0x10))


def test_fp3_and_fp31_radios_work_with_a_host_of_the_other_generation():
    """New host, old radio: the bit is absent and the operation is refused. Old host, new radio: the new bits do not disturb GET_INFO."""
    k = sdk_kiss()
    from m17link.peer_sim import PeerTransport
    from m17link.client import ControlError, KissClient
    from m17link_gateway.simworld import SimWorld
    w = SimWorld("SIM1", ["SIM2"], seed=1)
    try:
        with KissClient(PeerTransport(w.gateway_radio)) as c:
            assert not c.get_info().capabilities & (k.CAP_IDENT | k.CAP_ROLE_AUTO | k.CAP_LINK_REPORT)
            for op in range(0x0B, 0x10):
                with pytest.raises(ControlError) as e:
                    c.control(op)
                assert e.value.code == k.ERR_UNKNOWN_OPCODE
            caps = w.gateway_radio._caps
            before = c.get_info()
            w.gateway_radio._caps = lambda *a: caps(*a) | k.CAP_IDENT | k.CAP_ROLE_AUTO
            after = c.get_info()
            assert after.capabilities ^ before.capabilities == k.CAP_IDENT | k.CAP_ROLE_AUTO
            assert (after.firmware, after.profile, after.own_src) == (before.firmware, before.profile, before.own_src)
            assert isinstance(c.get_status(), dict)
    finally:
        w.close()


def test_cps_example_matches_the_schema_the_sdk_writes():
    src = (ROOT / "host/sdk/python/m17link/cps.py").read_text(encoding="utf-8")
    ex = json.loads((DOCS / "examples/config_revision.json").read_text(encoding="utf-8"))["codeplug"]
    assert f'SCHEMA, VERSION = "{ex["schema"]}", {ex["version"]}' in src


def test_link_metrics_never_report_a_value_that_is_unavailable():
    for m in json.loads((DOCS / "examples/linkq.json").read_text(encoding="utf-8"))["metrics"]:
        assert m["kind"] in ("measured", "estimated", "derived", "unavailable")
        assert m["direction"] in ("inbound", "outbound")
        assert (m["value"] is None) == (m["kind"] == "unavailable"), m


def outcome(f):
    """C7, written out: (state, next, automatic resume). First match wins, as in the table."""
    if f["flash"] == "not_written":
        return "ABORTED", "none", True
    if f["flash"] != "verified":
        return "FAILED" if f["flash"] == "mismatch" else "UNKNOWN", "recover", False
    if f["boot"] == "failed":
        return "FAILED", "recover", False
    if f["boot"] != "confirmed":
        return "UNKNOWN", "check", False
    return {"mismatch": ("FAILED", "operator", False), "verified": ("DONE", "none", True),
            "not_applicable": ("DONE", "none", False)}.get(f["identity"], ("UNKNOWN", "check", False))


def test_update_outcomes_follow_the_contract():
    cases = json.loads((DOCS / "examples/update_outcomes.json").read_text(encoding="utf-8"))["cases"]
    section = CONTRACTS.split("## C7.")[1].split("## C8.")[0]
    for c in cases:
        f = c["facts"]
        assert (c["state"], c["next"], c["auto_resume"]) == outcome(f), c["case"]
        assert f["recovery_required"] == (c["next"] == "recover"), c["case"]
        assert c["success"] == (c["state"] == "DONE" and f["gateway"] in ("restored", "not_applicable")), c["case"]
        assert f["boot"] != "confirmed" or f["boot_evidence"] == ("operator" if f["identity"] == "not_applicable" else "get_info"), c["case"]
        assert c["state"] != "DONE" or (f["flash"], f["boot"]) == ("verified", "confirmed"), c["case"]
        assert all(f"`{f[k]}`" in section for k in ("flash", "boot", "identity", "gateway")), c["case"]
    for key, values in {"flash": 4, "boot": 4, "identity": 4, "gateway": 4}.items():
        assert len({c["facts"][key] for c in cases}) == values, key          # every value has a case


def test_a_missing_gateway_never_asks_for_the_firmware_again():
    """C7, revision 3: what to do about the radio and what to do about the gateway are two answers"""
    cases = json.loads((DOCS / "examples/update_outcomes.json").read_text(encoding="utf-8"))["cases"]
    installed = [c for c in cases if c["firmware_installed"]]
    assert {c["facts"]["gateway"] for c in installed} == {"restored", "not_restored", "unknown", "not_applicable"}
    for c in cases:
        f = c["facts"]
        assert c["firmware_installed"] == (c["state"] == "DONE"), c["case"]
        want = ("none" if f["gateway"] in ("restored", "not_applicable") else "check_gateway" if f["gateway"] == "unknown"
                else "resume" if c["firmware_installed"] else "wait_for_radio")
        assert c["gateway_next"] == want, c["case"]
        if c["firmware_installed"]:
            assert c["next"] == "none" and not f["recovery_required"], c["case"]


def test_every_tracked_file_has_one_owner():
    data, rules = ownership.load()
    for p in ownership.git("ls-files"):
        assert ownership.owner(p, rules) in data["sessions"], p


@pytest.mark.parametrize("path,who", [
    ("firmware/overlays/2200-m17link-fp3-full.patch", "S3"),
    ("host/sdk/python/m17link/kiss.py", "S3"),
    ("host/sdk/python/m17link/cps.py", "S2"),
    ("host/sdk/python/m17link/devlock.py", "S4"),
    ("host/sdk/python/m17link/location.py", "S6"),
    ("gateway/vgw/m17link_vgw/api/__init__.py", "S4"),
    ("gateway/vgw/m17link_vgw/api/routers/update.py", "S1"),
    ("gateway/tests/unit/test_fp31_s6_lab.py", "S6"),
    ("gateway/frontend/src/App.tsx", "S4"),
    ("gateway/frontend/src/pages/MapPage.tsx", "S6"),
    ("gateway/tests/integration/test_fp31_s7_lease_process.py", "S7"),
    ("windows/FP31_UPDATE.bat", "S1"),
    ("windows/STUDIO.bat", "S2"),
    ("research/fp31-adaptive-link/sim.py", "S5"),
    ("research/m17link-hd-voice-data/README.md", "S7"),
    ("tools/fp3-kit/candidate.json", "S7"),
    ("docs/fp31/s3/notes.md", "S3"),
    ("docs/fp31/SHARED_CONTRACTS.md", "S7"),
])
def test_owner(path, who):
    assert ownership.owner(path, ownership.load()[1]) == who
