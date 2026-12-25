# SPDX-License-Identifier: MIT
"""FP3.1 S4: registration of the updater (S1) and the RF laboratory (S6), and the gateway's side of an updater's
hand-over. SIMULATION: simulated DM32, no port, no RF. The tests of the other sessions' routers are skipped on a
build that does not have them (they run in an integration checkout)."""
from __future__ import annotations

import asyncio
import importlib.util
import os
import time
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient
from test_fp31_s4_lease import FIELD, PORT, Rig
from vgw_fakes import wait_for

from m17link.devlock import key_for
from m17link_vgw.api import create_app
from m17link_vgw.core import radio_lease
from m17link_vgw.security import TokenStore

pytestmark = pytest.mark.integration

HAS_UPDATE = importlib.util.find_spec("m17link_vgw.api.routers.update") is not None
HAS_LAB = importlib.util.find_spec("m17link_vgw.api.routers.lab") is not None
HAS_CPS = importlib.util.find_spec("m17link_vgw.api.routers.cps") is not None

FACTORY = '''
from fastapi import APIRouter, Depends
def build_router(viewer, admin, log=None):
    r = APIRouter(prefix="/api/v1/update")
    @r.get("/status")
    def status(_=Depends(viewer)):
        return {"installed": False}
    @r.post("/jobs")
    def jobs(u=Depends(admin)):
        log("warning", "update", u["name"])
        return {}
    return r
'''


def secured(sim_app, sub, **kw):
    gw, app = sim_app(sub, security={"auth_required": True}, **kw)
    ts = TokenStore(gw.cfg.gateway.data_dir + "/tokens.json")
    head = {role: {"Authorization": f"Bearer {ts.create(role, role)}"} for role in ("admin", "viewer")}
    return gw, app, ts, head


def test_a_router_factory_module_is_wired_with_the_gateways_roles(sim_app, tmp_path, monkeypatch):
    pkg = tmp_path / "fakerouters"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("")
    (pkg / "update.py").write_text(FACTORY)
    monkeypatch.syspath_prepend(str(tmp_path))
    gw, _app, ts, head = secured(sim_app, "factory")
    with TestClient(create_app(gw, static_dir="/nonexistent", routers_package="fakerouters")) as c:
        assert c.get("/api/v1/update/status").status_code == 401
        assert c.get("/api/v1/update/status", headers=head["viewer"]).status_code == 200
        assert c.post("/api/v1/update/jobs", headers=head["viewer"]).status_code == 403
        assert c.post("/api/v1/update/jobs", headers=head["admin"]).status_code == 200      # log from a worker thread
        c.post("/api/v1/auth/login", json={"token": ts.create("web", "admin")})
        assert c.post("/api/v1/update/jobs").json()["error"] == "csrf"


def test_the_gateway_starts_with_whatever_features_the_build_has(sim_app):
    """Each optional module is offered exactly when its files are there; the rest of the gateway does not care."""
    _gw, app, _ts, head = secured(sim_app, "startup")
    probes = {"update": (HAS_UPDATE, "/api/v1/update/status"), "cps": (HAS_CPS, "/api/v1/cps/targets"),
              "lab": (HAS_LAB, "/api/v1/lab/experiments"), "maps": (HAS_LAB, "/api/v1/maps/offline")}
    with TestClient(app) as c:
        modules = {m["name"]: m for m in c.get("/api/v1/features", headers=head["viewer"]).json()["modules"]}
        for name, (present, path) in probes.items():
            assert (name in modules) is present, (name, modules)
            assert not present or modules[name]["available"], modules[name]
            assert c.get(path, headers=head["viewer"]).status_code == (200 if present else 404), path
        assert c.get("/api/v1/status", headers=head["viewer"]).status_code == 200


@pytest.mark.skipif(not HAS_CPS, reason="the S2 CPS is not in this build")
def test_cps_in_the_gateway(sim_app):
    _gw, app, ts, head = secured(sim_app, "cps")
    with TestClient(app) as c:
        assert c.get("/api/v1/cps/targets").status_code == 401
        d = c.get("/api/v1/cps/targets/a/draft", headers=head["viewer"]).json()
        body = {"version": d["version"], "op": "add_channel",
                "args": {"channel": {"name": "בית", "rx_hz": 433_500_000}}}
        assert c.post("/api/v1/cps/targets/a/ops", json=body, headers=head["viewer"]).status_code == 403
        csrf = c.post("/api/v1/auth/login", json={"token": ts.create("web", "admin")}).json()["csrf"]
        assert c.post("/api/v1/cps/targets/a/ops", json=body).json()["error"] == "csrf"
        assert c.post("/api/v1/cps/targets/a/ops", json=body, headers={"X-CSRF-Token": csrf}).status_code == 200
        dev = c.get("/api/v1/cps/targets").json()[0]["device"]
        assert not dev["can_read"] and not dev["can_write"] and not dev["simulated"]        # capability states
        events = c.get("/api/v1/diagnostics").json()["events"]
        assert any(e["kind"] == "audit" and "config.edit" in e["message"] for e in events)


@pytest.mark.skipif(not HAS_UPDATE, reason="the S1 updater is not in this build")
def test_update_api_in_the_gateway(sim_app, tmp_path, monkeypatch):
    monkeypatch.setenv("M17LINK_UPDATER_SPOOL", str(tmp_path / "spool"))          # no service is running
    _gw, app, ts, head = secured(sim_app, "update")
    body = {"kind": "identify", "device_id": "x"}
    with TestClient(app) as c:
        m = {x["name"]: x for x in c.get("/api/v1/features", headers=head["viewer"]).json()["modules"]}
        assert m["update"]["available"], m["update"]
        assert c.get("/api/v1/update/status").status_code == 401
        s = c.get("/api/v1/update/status", headers=head["viewer"]).json()
        assert s["online"] is False
        assert c.post("/api/v1/update/jobs", json=body, headers=head["viewer"]).status_code == 403
        assert c.post("/api/v1/update/jobs", json=body, headers=head["admin"]).status_code == 503
        c.post("/api/v1/auth/login", json={"token": ts.create("web", "admin")})
        assert c.post("/api/v1/update/jobs", json=body).json()["error"] == "csrf"
    assert not (tmp_path / "spool" / "requests").exists()


@pytest.mark.skipif(not HAS_LAB, reason="the S6 laboratory is not in this build")
def test_lab_in_the_gateway_records_what_the_gateway_hears(sim_app):
    gw, app, ts, head = secured(sim_app, "lab", field={"station": "4X1ABC"})
    a = "/api/v1/lab"
    with TestClient(app) as c:
        m = {x["name"]: x for x in c.get("/api/v1/features", headers=head["viewer"]).json()["modules"]}
        assert m["lab"]["available"] and m["maps"]["available"], m
        assert c.get(f"{a}/experiments").status_code == 401
        assert c.get(f"{a}/experiments", headers=head["viewer"]).json()["can_record"] is True
        assert c.get("/api/v1/maps/offline", headers=head["viewer"]).status_code == 200
        assert c.post(f"{a}/demo", json={}, headers=head["viewer"]).status_code == 403
        csrf = c.post("/api/v1/auth/login", json={"token": ts.create("web", "admin")}).json()["csrf"]
        assert c.post(f"{a}/demo", json={}).json()["error"] == "csrf"
        h = {"X-CSRF-Token": csrf}
        exp = c.post(f"{a}/experiments", json={"name": "drive"}, headers=h).json()["id"]
        assert c.post(f"{a}/experiments/{exp}/record", headers=h).status_code == 200
        c.portal.call(gw.bus.publish, "radio.rx", {"src": "4X1ABC", "signal": {"rssi_dbm": -90, "snr_db": 12.0}})
        def stored():                                              # the laboratory writes on a thread of its own
            return {e["id"]: e for e in c.get(f"{a}/experiments").json()["experiments"]}[exp]["records"]
        end = time.monotonic() + 10
        while stored() == 0 and time.monotonic() < end:
            time.sleep(0.02)
        assert stored() == 1
        assert c.get(f"{a}/experiments/{exp}/summary").json()["categories"] == ["SIMULATION"]
        assert c.post(f"{a}/experiments/{exp}/record?on=false", headers=h).status_code == 200
        assert any(e["kind"] == "audit" for e in c.get("/api/v1/diagnostics").json()["events"])
        assert os.path.exists(os.path.join(gw.cfg.gateway.data_dir, "lab.sqlite3")) and gw.db.version() == 7


# ---- the updater's hand-over, seen from the gateway -----------------------------------------------------------------
async def test_a_killed_updater_leaves_the_cable_until_an_operator_takes_it(make_cfg, tmp_path):
    async with Rig(make_cfg, tmp_path, "kill") as r:
        lease = r.gw.lease
        await lease.release("updater", "u", by="a", resume_if_unclaimed=True)
        holder = subprocess.Popen(
            [sys.executable, "-c", "import sys,time\nfrom m17link.devlock import DeviceLock\n"
             "DeviceLock(sys.argv[1], sys.argv[2], 'm17link-updater').acquire()\nprint('held', flush=True)\n"
             "time.sleep(60)", r.dir, key_for(PORT)], stdout=subprocess.PIPE, text=True,
            env={**os.environ, "PYTHONPATH": ":".join(sys.path)})
        try:
            assert holder.stdout.readline().strip() == "held"
            await wait_for(lambda: lease.state == "held", timeout=5, what="held")
            with pytest.raises(radio_lease.LeaseError) as e:                      # restoring while it works: refused
                await lease.resume(1, by="a")
            assert e.value.code == "port_busy"
        finally:
            holder.kill()
            holder.wait()
        await wait_for(lambda: lease.state == "returned", timeout=5, what="returned")
        await asyncio.sleep(1.0)
        assert r.be.state == "stopped" and r.gw.arm_tx("t").reason == "radio_leased"


async def test_what_was_queued_during_a_lease_is_held(make_cfg, tmp_path):
    async with Rig(make_cfg, tmp_path, "queued") as r:
        await r.gw.lease.release("updater", "u", by="a")
        mid = r.gw.messages.create(FIELD, "written while the cable was away", origin="web")["id"]
        await r.gw.lease.resume(1, by="a")
        assert r.gw.messages.get(mid)["held"] is True and not r.gw.gate.armed
        r.gw.arm_tx("t")
        await asyncio.sleep(1.0)
        assert r.gw.messages.get(mid)["state"] == "QUEUED"


async def test_a_failed_restoration_keeps_the_lease(make_cfg, tmp_path, monkeypatch):
    async with Rig(make_cfg, tmp_path, "failed") as r:
        lease = r.gw.lease
        await lease.release("updater", "u", by="a")

        async def busy():
            return False
        monkeypatch.setattr(r.gw, "start_radio_for_lease", busy)
        with pytest.raises(radio_lease.LeaseError) as e:
            await lease.resume(1, by="a")
        assert e.value.code == "port_busy" and lease.active and r.gw.gate.hold and r.be.state == "stopped"
        monkeypatch.undo()
        await lease.resume(1, by="a")
        with pytest.raises(radio_lease.LeaseError) as e:                          # an old client, a later lease
            await lease.release("updater", "u", by="a")
            await lease.resume(1, by="a")
        assert e.value.code == "stale_lease" and lease.active


def test_the_updater_signs_in_with_an_administrator_token(make_cfg, tmp_path):
    r = Rig(make_cfg, tmp_path, "token")
    r.cfg.security.auth_required = True
    ts = TokenStore(r.cfg.gateway.data_dir + "/tokens.json")
    head = {"Authorization": f"Bearer {ts.create('updater', 'admin')}"}
    with TestClient(create_app(r.gw, static_dir="/nonexistent")) as c:
        assert c.post("/api/v1/radio/lease/release", json={"owner": "updater"}).status_code == 401
        # a request that does not name its owner is refused before anything is touched
        assert c.post("/api/v1/radio/lease/release", json={"purpose": "u"}, headers=head).status_code == 422
        s = c.post("/api/v1/radio/lease/release", json={"owner": "updater", "purpose": "u"}, headers=head).json()
        assert s["state"] == "released" and s["lock_dir"] == r.dir
        r2 = c.post("/api/v1/radio/lease/resume", json={"generation": s["generation"]}, headers=head)
        assert r2.json()["state"] == "gateway"
