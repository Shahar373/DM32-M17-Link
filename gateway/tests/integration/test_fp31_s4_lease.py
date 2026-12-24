# SPDX-License-Identifier: MIT
"""fp31.lease v1 (SHARED_CONTRACTS C3) through the API and the gateway. SIMULATION: the simulated DM32 (no port, no RF);
the other program is a real DeviceLock on the configured port's key, as an updater or CPS would take it."""
from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient
from vgw_fakes import wait_for

from m17link import lease as sidecar
from m17link.devlock import DeviceBusy, DeviceLock, key_for
from m17link_vgw.api import create_app
from m17link_vgw.core import radio_lease
from m17link_vgw.core.gateway import Gateway
from m17link_vgw.core.messages import MessageError
from m17link_vgw.radio.dm32.simulated import Dm32SimBackend
from m17link_vgw.security import TokenStore

pytestmark = pytest.mark.integration
FIELD = "4X1ABC"
PORT = "/dev/ttyFAKE0"


class Rig:
    def __init__(self, make_cfg, tmp_path, sub="lease", **extra):
        self.dir = str(tmp_path / "locks")
        k = {"radio": {"backend": "dm32", "tx_enabled": True, "min_tx_gap_s": 0.1, "extra_lock_dirs": [],
                       "dm32": {"port": PORT, "lock_dir": self.dir}},
             "messaging": {"ttl_s": 600, "hold_queued_after_restart": False}, "field": {"station": FIELD},
             "security": {"auth_required": False}, **extra}
        self.cfg = make_cfg(sub, **k)
        self.make()

    def make(self):
        self.be = Dm32SimBackend(self.cfg, stations=(FIELD,))
        self.gw = Gateway(self.cfg, backend=self.be)
        self.ops: list[int] = []
        self.mute: set[int] = set()
        radio = self.be.world.gateway_radio
        ctl = radio._on_control

        def control(req, now):  # noqa: ANN001
            self.ops.append(req.opcode)
            return None if req.opcode in self.mute else ctl(req, now)
        radio._on_control = control

    async def __aenter__(self):
        await self.gw.start()
        await wait_for(lambda: self.be.state == "connected", timeout=10, what="connected")
        return self

    async def __aexit__(self, *a):
        await self.gw.stop()

    def program(self, owner="updater"):
        return sidecar.hold_port(PORT, owner, "test", run_dir=self.dir, wait_s=2.0)


async def test_release_hand_over_and_resume(make_cfg, tmp_path):
    async with Rig(make_cfg, tmp_path) as r:
        gw, lease = r.gw, r.gw.lease
        assert sidecar.read_sidecar(r.dir, key_for(PORT))["owner"] == "gateway"
        gw.arm_tx("t")
        mid = gw.messages.create(FIELD, "waiting", origin="web")["id"]
        gw.db.execute("UPDATE messages SET next_attempt_at=? WHERE id=?", (2e10, mid))       # it has not left yet
        s = await lease.release("updater", "firmware update", by="alice")
        assert s["state"] == "released" and s["owner"] == "updater" and s["generation"] == 1 and s["lock_dir"] == r.dir
        assert r.be.state == "stopped" and not gw.gate.armed
        assert gw.messages.get(mid)["held"] is True
        assert gw.arm_tx("t").reason == "radio_leased"
        assert gw.scheduler.check().reason == "radio_leased"
        assert gw.status()["radio"]["lease"]["owner"] == "updater"
        with pytest.raises(MessageError) as e:
            await gw.reconnect_radio()
        assert e.value.code == "radio_leased"
        with r.program():
            await wait_for(lambda: lease.state == "held", timeout=5, what="held")
            assert lease.snapshot()["held_by"]["owner"] == "m17link-updater"
            with pytest.raises(radio_lease.LeaseError) as e:
                await lease.resume(1, by="alice")
            assert e.value.code == "port_busy"
        await wait_for(lambda: lease.state == "returned", timeout=5, what="returned")
        await asyncio.sleep(1.2)
        assert (lease.state, r.be.state) == ("returned", "stopped")
        with pytest.raises(radio_lease.LeaseError) as e:
            await lease.cancel(1, by="alice")                                  # the port was used
        assert e.value.code == "lease_used"
        r.ops.clear()
        await lease.resume(1, by="alice")
        await wait_for(lambda: r.be.state == "connected", timeout=10, what="connected again")
        assert lease.state == "gateway" and not gw.gate.armed and gw.gate.hold == ""
        assert gw.messages.get(mid)["held"] is True and gw.messages.get(mid)["state"] == "QUEUED"
        assert sidecar.read_sidecar(r.dir, key_for(PORT))["owner"] == "gateway"


async def test_the_radio_is_disarmed_before_the_port_is_given_away(make_cfg, tmp_path):
    from m17link import kiss as K
    async with Rig(make_cfg, tmp_path) as r:
        r.gw.arm_tx("t")
        r.ops.clear()
        await r.gw.lease.release("cps", "read", by="a")
        assert K.OP_TX_DISARM in r.ops


async def test_unconfirmed_stop_refuses_the_hand_over(make_cfg, tmp_path, monkeypatch):
    from m17link import kiss as K
    monkeypatch.setattr(radio_lease, "STOP_WAIT_S", 2.0)
    async with Rig(make_cfg, tmp_path) as r:
        r.mute = {K.OP_TX_DISARM}
        with pytest.raises(radio_lease.LeaseError) as e:
            await r.gw.lease.release("updater", "x", by="a")
        assert e.value.code == "stop_unconfirmed"
        assert r.gw.lease.state == "gateway" and r.gw.gate.hold == "" and r.be.state == "connected"
        assert not r.gw.gate.armed                                            # disarmed stays disarmed
        r.mute = set()


async def test_contention_and_stale_generation(make_cfg, tmp_path):
    async with Rig(make_cfg, tmp_path) as r:
        lease = r.gw.lease
        a = asyncio.create_task(lease.release("updater", "u", by="a"))
        await asyncio.sleep(0)
        with pytest.raises(radio_lease.LeaseError) as e:
            await lease.release("cps", "c", by="b")
        assert e.value.code == "lease_busy"
        await a
        with pytest.raises(radio_lease.LeaseError) as e:
            await lease.release("cps", "c", by="b")
        assert e.value.code == "lease_busy"
        with pytest.raises(radio_lease.LeaseError) as e:
            await lease.resume(0, by="b")
        assert e.value.code == "stale_lease"
        with pytest.raises(radio_lease.LeaseError) as e:
            await lease.release("thief", "c", by="b")
        assert e.value.code == "bad_owner"
        await lease.cancel(1, by="a")
        assert lease.state == "gateway"


async def test_expiry_keeps_the_port_released_unless_asked(make_cfg, tmp_path):
    async with Rig(make_cfg, tmp_path) as r:
        lease = r.gw.lease
        await lease.release("cps", "c", by="a", claim_within_s=1)
        await wait_for(lambda: lease.state == "expired", timeout=5, what="expired")
        await asyncio.sleep(1.0)
        assert (lease.state, r.be.state) == ("expired", "stopped")
        await lease.resume(1, by="a")
        await wait_for(lambda: r.be.state == "connected", timeout=10, what="back")
        await lease.release("cps", "c", by="a", claim_within_s=1, resume_if_unclaimed=True)
        await wait_for(lambda: lease.state == "gateway", timeout=5, what="resumed at expiry")
        await wait_for(lambda: r.be.state == "connected", timeout=10, what="back")


async def test_a_dead_updater_never_resumes_the_gateway(make_cfg, tmp_path):
    """The holder dies (the kernel drops its lock): the radio's state is unknown, so only an operator takes it back."""
    async with Rig(make_cfg, tmp_path) as r:
        lease = r.gw.lease
        await lease.release("updater", "u", by="a", claim_within_s=1, resume_if_unclaimed=True)
        lk = DeviceLock(r.dir, key_for(PORT), "m17link-updater").acquire()
        lk.release()                                      # taken and gone between two looks
        await asyncio.sleep(2.0)
        assert (lease.state, r.be.state) == ("returned", "stopped")


async def test_cancel_while_the_hand_over_is_running(make_cfg, tmp_path, monkeypatch):
    from m17link import kiss as K
    monkeypatch.setattr(radio_lease, "STOP_WAIT_S", 5.0)
    async with Rig(make_cfg, tmp_path) as r:
        lease = r.gw.lease
        r.mute = {K.OP_TX_DISARM}
        task = asyncio.create_task(lease.release("updater", "u", by="a"))
        await asyncio.sleep(0.3)
        await lease.cancel(1, by="a")
        with pytest.raises(radio_lease.LeaseError) as e:
            await task
        assert e.value.code == "cancelled" and lease.state == "gateway" and r.be.state == "connected"
        r.mute = set()
        r.gw.gate.disarm()
        # a client that goes away during the hand-over: the same
        r.mute = {K.OP_TX_DISARM}
        gone = []
        task = asyncio.create_task(lease.release("updater", "u", by="a", abandoned=lambda: bool(gone)))
        await asyncio.sleep(0.3)
        gone.append(1)
        with pytest.raises(radio_lease.LeaseError):
            await task
        assert lease.state == "gateway"
        r.mute = set()


async def test_usb_removed_then_hand_over(make_cfg, tmp_path):
    async with Rig(make_cfg, tmp_path) as r:
        r.be.sim_action("unplug", True)
        await wait_for(lambda: not r.be.adapter.connected, timeout=10, what="cable gone")
        s = await r.gw.lease.release("updater", "u", by="a")
        assert s["state"] == "released"
        r.be.sim_action("unplug", False)


async def test_restart_during_a_lease_does_not_open_the_radio(make_cfg, tmp_path):
    r = Rig(make_cfg, tmp_path)
    await r.__aenter__()
    await r.gw.lease.release("updater", "u", by="a", resume_if_unclaimed=True, claim_within_s=1)
    await r.gw.stop()
    r.make()
    await r.gw.start()
    try:
        await asyncio.sleep(2.0)
        assert r.gw.lease.active and r.gw.lease.state in ("released", "expired") and r.be.state == "stopped"
        assert r.gw.gate.hold and r.gw.arm_tx("t").reason == "radio_leased"
        await r.gw.lease.resume(1, by="a")
        await wait_for(lambda: r.be.state == "connected", timeout=10, what="connected")
    finally:
        await r.gw.stop()


async def test_a_busy_lock_refuses_the_requester(make_cfg, tmp_path):
    async with Rig(make_cfg, tmp_path) as r:
        await r.gw.lease.release("cps", "c", by="a")
        with r.program("cps"):
            with pytest.raises(DeviceBusy):
                with sidecar.hold_port(PORT, "studio", "x", run_dir=r.dir, wait_s=0):
                    pass


def test_a_simulator_has_no_serial_port(client):
    r = client.get("/api/v1/radio/lease").json()
    assert r["available"] is False and r["state"] == "gateway"
    r = client.post("/api/v1/radio/lease/release", json={"owner": "updater"})
    assert r.status_code == 409 and r.json()["error"] == "no_serial_radio"


def test_lease_api_needs_an_administrator(sim_app):
    gw, app = sim_app("leaseauth", security={"auth_required": True})
    ts = TokenStore(gw.cfg.gateway.data_dir + "/tokens.json")
    admin, viewer = ts.create("a", "admin"), ts.create("v", "viewer")
    with TestClient(app) as c:
        body = {"owner": "updater"}
        assert c.get("/api/v1/radio/lease").status_code == 401
        assert c.post("/api/v1/radio/lease/release", json=body).status_code == 401
        h = {"Authorization": f"Bearer {viewer}"}
        assert c.get("/api/v1/radio/lease", headers=h).status_code == 200
        for path in ("release", "resume", "cancel"):
            assert c.post(f"/api/v1/radio/lease/{path}", json=body | {"generation": 0}, headers=h).status_code == 403
        assert c.post("/api/v1/auth/login", json={"token": admin}).status_code == 200
        r = c.post("/api/v1/radio/lease/release", json=body)
        assert r.status_code == 403 and r.json()["error"] == "csrf"
        r = c.post("/api/v1/radio/lease/release", json=body, headers={"Authorization": f"Bearer {admin}"})
        assert r.status_code == 409 and r.json()["error"] == "no_serial_radio"


def test_lease_over_http(make_cfg, tmp_path):
    r = Rig(make_cfg, tmp_path, "http")
    with TestClient(create_app(r.gw, static_dir="/nonexistent")) as c:
        import time
        end = time.time() + 10
        while r.be.state != "connected" and time.time() < end:
            time.sleep(0.05)
        s = c.post("/api/v1/radio/lease/release", json={"owner": "cps", "purpose": "read codeplug"}).json()
        assert s["state"] == "released" and s["schema"] == "fp31.lease"
        assert c.post("/api/v1/radio/reconnect").json()["error"] == "radio_leased"
        assert c.post("/api/v1/radio/config", json={"values": {}}).json()["error"] == "radio_leased"
        assert c.post("/api/v1/radio/arm").json()["error"] == "radio_leased"
        assert any(e["kind"] == "audit" for e in c.get("/api/v1/diagnostics").json()["events"])
        assert c.post("/api/v1/radio/lease/resume", json={"generation": s["generation"]}).json()["state"] == "gateway"
