# SPDX-License-Identifier: MIT
"""Editing, undo, conflicts, A/B copy, the simulated radio's write procedure and the HTTP API. SYNTHETIC."""
import json

import pytest

from m17link import cps, devlock
from m17link.domain import adapters as A
from m17link.domain.copyab import copy_config
from m17link.domain.edit import EditSession, OpError
from m17link.domain.lease import LeaseError, SerialLease, http_transport
from m17link.domain.model import Document, DocumentError
from m17link.domain.revision import Conflict
from m17link.domain.service import CpsService


def demo():
    cp = cps.demo_codeplug()
    return Document(cp, {"M17 Lab": {"link_mode": "m17_3200", "note": "private"}})


def refused(code, fn, *a):
    with pytest.raises(OpError) as e:
        fn(*a)
    assert e.value.code == code, e.value.code
    return e.value


def test_rename_updates_every_reference_and_undo_restores():
    s = EditSession(demo(), active_channel="M17 Lab")
    before = s.doc.to_dict()
    s.apply("update_channel", {"name": "M17 Lab", "changes": {"name": "מעבדה"}})
    assert s.active == "מעבדה"
    assert "מעבדה" in s.doc.codeplug.zones[0]["channels"]
    assert s.doc.codeplug.scan_lists[0]["priority"] == "מעבדה"
    assert "מעבדה" in s.doc.channel_ext and "M17 Lab" not in s.doc.channel_ext
    s.undo()
    assert s.doc.to_dict() == before and s.active == "M17 Lab"
    s.redo()
    assert s.active == "מעבדה"


def test_guards_leave_the_configuration_unchanged():
    s = EditSession(demo(), active_channel="M17 Lab")
    before = s.doc.to_dict()
    e = refused("referenced", s.apply, "delete_channels", {"names": ["VHF RPT"]})
    assert e.params["refs"][0]["name"] == "Lab scan"
    refused("active_channel", s.apply, "delete_channels", {"names": ["M17 Lab"], "remove_refs": True})
    refused("last_channel", s.apply, "delete_channels", {"names": s.doc.names(), "remove_refs": True})
    refused("exists", s.apply, "add_channel", {"channel": {"name": "Local FM", "rx_hz": 145_500_000}})
    refused("document_malformed", s.apply, "add_channel", {"channel": {"name": "x", "rx_hz": "145"}})
    refused("bad_request", s.apply, "update_channel", {"name": "Local FM", "changes": {"secret": 1}})
    refused("bad_request", s.apply, "__init__", {})
    assert s.doc.to_dict() == before and not s.can_undo


def test_zones_alone_cannot_be_emptied():
    s = EditSession(Document(cps.Codeplug(channels=[cps.Channel("a", 145_000_000), cps.Channel("b", 145_100_000)],
                                          zones=[{"name": "z", "channels": ["a"]}])))
    refused("last_channel", s.apply, "delete_channels", {"names": ["a"], "remove_refs": True})


def test_bulk_duplicate_move_delete_on_a_large_set_with_undo():
    s = EditSession(Document(cps.Codeplug(channels=[
        cps.Channel(f"channel number {n:04d}"[-16:], 433_000_000 + n * 100) for n in range(2000)])))
    names = s.doc.names()
    s.apply("bulk_update", {"names": names[:1000], "changes": {"power": "High"}})
    s.apply("duplicate_channels", {"names": names[:100]})
    assert len(set(s.doc.names())) == 2100 and max(map(len, s.doc.names())) <= 16
    s.apply("move_channels", {"names": names[-3:], "to": 0})
    assert s.doc.names()[:3] == names[-3:]
    s.apply("delete_channels", {"names": names[:1500]})
    assert len(s.doc.names()) == 600
    for _ in range(4):
        s.undo()
    assert s.doc.names() == names and all(c.power == "Low" for c in s.doc.codeplug.channels)


def test_contacts_profiles_and_their_references():
    s = EditSession(demo())
    s.apply("put_contact", {"item": {"name": "אבא", "kind": "M17", "address": "N0CALL-2"}})
    s.apply("update_channel", {"name": "M17 Lab", "changes": {"contact": "אבא"}})
    s.apply("put_contact", {"old_name": "אבא", "item": {"name": "בית"}})
    assert s.doc.channel("M17 Lab").contact == "בית"
    refused("referenced", s.apply, "delete_contact", {"name": "בית"})
    s.apply("delete_contact", {"name": "בית", "remove_refs": True})
    assert s.doc.channel("M17 Lab").contact is None
    s.apply("put_profile", {"profile": {"name": "רגיל", "link_mode": "m17_1600", "can": 7, "power": "Mid"}})
    s.apply("apply_profile", {"names": ["M17 Lab"], "profile": "רגיל"})
    assert (s.doc.channel("M17 Lab").can, s.doc.channel_ext["M17 Lab"]["link_mode"]) == (7, "m17_1600")
    s.apply("put_profile", {"old_name": "רגיל", "profile": {"name": "טווח"}})
    assert s.doc.channel_ext["M17 Lab"]["profile"] == "טווח"
    refused("referenced", s.apply, "delete_profile", {"name": "טווח"})


def test_copy_between_radios_keeps_identity_and_private_data():
    a, b = demo(), demo()
    a.codeplug.contacts.append({"name": "חבר", "kind": "M17", "address": "N9PRIV"})
    a.codeplug.channels[3].contact = "חבר"
    a.codeplug.channels[0].contact = "N0CALL-B"
    a.codeplug.channels[0].mode = "M17"
    b.codeplug.callsign, b.codeplug.dmr_id, b.codeplug.contacts = "N0CALL-B", 7, []
    new, warnings = copy_config(a, b)
    assert (new.codeplug.callsign, new.codeplug.dmr_id, new.codeplug.contacts) == ("N0CALL-B", 7, [])
    assert new.channel("M17 Lab").contact is None and "private" not in new.to_json()
    assert "N9PRIV" not in new.to_json()
    assert {w["code"] for w in warnings} == {"contact_not_copied", "destination_is_target_station"}
    merged, _ = copy_config(a, b, names=["Local FM"])
    assert merged.channel("M17 Lab").contact == "@ALL" and merged.channel("Local FM").contact == "N0CALL-B"


@pytest.fixture
def svc(tmp_path):
    return CpsService(str(tmp_path), simulated=True)


def read(svc, t="a"):
    return svc.read_radio(t, svc.draft(t)["version"])


def approve(svc, t="a"):
    p = svc.write_preview(t, "tester")
    return {"device_id": p["device_id"], "device_digest": p["device_digest"], "token": p["token"],
            "operator": "tester"}


def write(svc, plan, t="a"):
    return svc.write(t, svc.draft(t)["version"], **plan)


def edit(svc, t="a", power="High"):
    d = svc.draft(t)
    return svc.apply(t, d["version"], "bulk_update", {"names": [c["name"] for c in d["codeplug"]["channels"]],
                                                       "changes": {"power": power}})


def test_read_edit_write_and_readback_after_a_restart(svc, tmp_path):
    d = read(svc)
    assert d["active_channel"] and d["codeplug"]["callsign"] == "SHAHAR-1"
    edit(svc)
    assert svc.diff("a", "device")["kinds"]["channels"]["changed"]
    r = write(svc, approve(svc))
    assert r["outcome"] == "done" and r["backup_id"]
    again = CpsService(str(tmp_path), simulated=True)          # program and radio "restart"
    assert again.diff("a", "device")["empty"]
    assert again.draft("a")["codeplug"]["channels"][0]["power"] == "High"


def test_an_interrupted_write_is_unknown_and_the_backup_restores(svc):
    read(svc)
    edit(svc)
    svc.adapters["a"].fail_after = 3
    plan = approve(svc)
    r = write(svc, plan)
    assert (r["outcome"], r["code"]) == ("unknown", "write_interrupted")
    powers = [c.power for c in svc.adapters["a"].read()[0].codeplug.channels]
    assert powers[0] == "High" and powers[-1] == "Low"          # a mixture, as on a real radio
    assert write(svc, plan)["code"] == "conflict"               # the old approval cannot be replayed
    d = svc.draft("a")
    svc.restore("a", d["version"], f"backup:{r['backup_id']}")
    assert write(svc, approve(svc))["outcome"] == "done"


def test_readback_mismatch_is_a_failure(svc):
    read(svc)
    edit(svc)
    svc.adapters["a"].corrupt_write = True
    assert write(svc, approve(svc)) | {"backup_id": None} == \
        {"outcome": "failed", "code": "readback_mismatch", "backup_id": None}


def test_another_radio_on_the_same_cable_is_refused(svc):
    read(svc)
    edit(svc)
    plan = approve(svc)
    svc.adapters["a"].replace_device()
    held = svc.adapters["a"].read()[0].codeplug.digest()
    assert write(svc, plan)["code"] == "device_mismatch"
    assert svc.adapters["a"].read()[0].codeplug.digest() == held


def test_write_refusals(svc):
    read(svc)
    edit(svc)
    plan = approve(svc)
    assert write(svc, {**plan, "token": "0" * 64})["code"] == "approval_required"
    edit(svc, power="Mid")                                       # edited after approval
    assert write(svc, plan)["code"] == "approval_required"
    lock = devlock.DeviceLock(f"{svc.root}/run", "sim-a", "gateway").acquire()
    try:
        assert write(svc, approve(svc))["code"] == "lease_busy"
    finally:
        lock.release()
    d = svc.draft("a")
    svc.apply("a", d["version"], "update_channel", {"name": d["active_channel"], "changes": {"can": 99, "mode": "M17"}})
    assert svc.write_preview("a", "tester")["token"] is None
    assert write(svc, plan)["code"] == "invalid_configuration"


def test_a_stale_draft_version_and_a_stale_base_revision(svc, tmp_path):
    d = read(svc)
    other = CpsService(str(tmp_path), simulated=True)
    other.draft("a")
    edit(svc)
    with pytest.raises(Conflict):
        svc.apply("a", d["version"], "set_station", {"callsign": "X"})
    svc.save("a", svc.draft("a")["version"])
    with pytest.raises(Conflict):                                # the other window saves on an old base
        other.save("a", other.draft("a")["version"])


def test_the_real_radio_adapter_claims_nothing(tmp_path):
    s = CpsService(str(tmp_path))
    dev = s.targets()[0]["device"]
    assert (dev["binding"], dev["can_read"], dev["can_write"]) == ("unknown", False, False)
    for call in (lambda: s.read_radio("a", 1), lambda: s.write_preview("a", "t")):
        with pytest.raises(A.AdapterError):
            call()
    assert write(s, {"device_id": "x", "device_digest": "x", "token": "x", "operator": "t"})["code"] \
        == "no_write_protocol"
    with pytest.raises(DocumentError):
        s.draft("c")


def test_import_is_a_preview_until_applied_and_bad_rows_block_it(svc):
    read(svc)
    csv_text, _ = svc.export_text("a", "csv")
    broken = csv_text + "bad,not-a-number\r\n"
    v = svc.draft("a")["version"]
    r = svc.import_text("a", v, "csv", broken, apply=True)
    assert not r["applied"] and r["row_errors"] and svc.draft("a")["version"] == v
    assert svc.import_text("a", v, "csv", broken, apply=True, accept_errors=True)["applied"]


def test_csv_import_removes_references_to_dropped_channels_and_keeps_host_settings(svc):
    read(svc)
    d = svc.draft("a")
    svc.apply("a", d["version"], "update_channel", {"name": "Local FM", "changes": {}, "ext": {"note": "n"}})
    v = svc.draft("a")["version"]
    csv_text = "name,rx_hz,tx_hz,mode,can\r\nLocal FM,145500000,145500000,FM,\r\n"
    r = svc.import_text("a", v, "csv", csv_text)
    assert {w["code"] for w in r["warnings"]} == {"refs_removed"}
    done = svc.import_text("a", v, "csv", csv_text, apply=True)["draft"]
    assert not [i for i in done["issues"] if i["code"] == "unknown_channel"]
    assert done["ext"]["channels"]["Local FM"]["note"] == "n"


def test_lease_sidecar_and_release_body(tmp_path):
    side_path = tmp_path / "m17link-COM4.lease.json"
    with SerialLease("COM4", "configuration", run_dir=str(tmp_path)) as lease:
        side = json.loads(side_path.read_text())
        assert (side["owner"], side["generation"], lease.held) == ("cps", 0, True)
        with pytest.raises(LeaseError):
            SerialLease("COM4", "x", run_dir=str(tmp_path)).acquire()
    assert not side_path.exists()
    with pytest.raises(ValueError):
        SerialLease("COM4", "x", owner="gateway")
    for url in ("http://oldsdr:8480", "http://10.0.0.2:8480", "ftp://127.0.0.1"):
        with pytest.raises(LeaseError) as e:
            http_transport(url, "t")
        assert e.value.code == "lease_not_local"

def test_http_api_roles_conflicts_and_hebrew(tmp_path):
    fastapi = pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    from m17link.domain.webapi import build_router
    audit = []

    def admin(x_role: str = fastapi.Header("viewer")):
        if x_role != "admin":
            raise fastapi.HTTPException(403)
        return {"name": "op"}

    app = fastapi.FastAPI()
    app.include_router(build_router(CpsService(str(tmp_path), simulated=True), viewer=lambda: {"name": "v"},
                                    admin=admin, audit=lambda *a: audit.append(a)))
    c, h = TestClient(app), {"x-role": "admin"}
    assert c.post("/api/v1/cps/targets/a/read", json={"version": 1}).status_code == 403
    d = c.post("/api/v1/cps/targets/a/read", json={"version": 1}, headers=h).json()
    r = c.post("/api/v1/cps/targets/a/ops", json={"version": 1, "op": "undo"}, headers=h)
    assert r.status_code == 409 and r.json()["message_he"].startswith("התצורה")
    r = c.post("/api/v1/cps/targets/a/ops", headers=h,
               json={"version": d["version"], "op": "replace", "args": {"codeplug": {}}})
    assert r.status_code == 422
    assert c.get("/api/v1/cps/targets/zz/draft").status_code == 404
    e = c.get("/api/v1/cps/targets/a/export?format=csv")
    assert e.status_code == 200 and "attachment" in e.headers["content-disposition"]
    p = c.post("/api/v1/cps/targets/a/write-preview", headers=h).json()
    w = c.post("/api/v1/cps/targets/a/write", headers=h, json={
        "version": d["version"], "device_id": p["device_id"], "device_digest": p["device_digest"], "token": p["token"]})
    assert w.json()["outcome"] == "done"
    assert [a[1] for a in audit].count("config.write") == 1


def test_production_mode_offers_no_device_step_and_never_writes(tmp_path):
    from m17link.domain.adapters import STAGES, AdapterError
    from m17link.domain.service import CpsService
    service = CpsService(str(tmp_path / "prod"))
    for row in service.targets():
        assert [s["stage"] for s in row["device"]["stages"]] == list(STAGES)
        assert not any(s["available"] for s in row["device"]["stages"]) and not row["device"]["simulated"]
        with pytest.raises(AdapterError) as e:
            service.write_preview(row["id"], "op")
        assert e.value.code == "no_write_protocol"


def test_simulated_radio_lacks_only_the_reboot_check(tmp_path):
    from m17link.domain.service import CpsService
    row = CpsService(str(tmp_path / "sim"), simulated=True).targets()[0]
    assert [s["stage"] for s in row["device"]["stages"] if not s["available"]] == ["after_reboot"]
