# SPDX-License-Identifier: MIT
"""S7 gate for fp31.lease (SHARED_CONTRACTS C3): the other program is another PROCESS that uses the SDK's own
``m17link.lease.hold_port``, and it is killed. SIMULATION: the simulated DM32 (no port, no RF); the locks are real."""
from __future__ import annotations

import asyncio
import subprocess
import sys

import pytest
from starlette.websockets import WebSocketDisconnect
from fastapi.testclient import TestClient
from test_fp31_s4_lease import FIELD, PORT, Rig
from vgw_fakes import wait_for

from m17link import kiss as K
from m17link import lease as sidecar
from m17link.devlock import key_for
from m17link_vgw.core.radio_lease import LeaseError
from m17link_vgw.security import TokenStore

pytestmark = pytest.mark.integration
READS = {K.OP_PING, K.OP_GET_INFO, K.OP_GET_STATUS}
HOLDER = """
import sys, time
from m17link import lease
from m17link.devlock import DeviceBusy
try:
    with lease.hold_port(sys.argv[1], "updater", "firmware update", run_dir=sys.argv[2], generation=int(sys.argv[3]), wait_s=0):
        print("held", flush=True)
        time.sleep(120)
except DeviceBusy as e:
    print("busy", e, flush=True)
"""


class Holder:
    def __init__(self, run_dir, generation):
        self.p = subprocess.Popen([sys.executable, "-c", HOLDER, PORT, run_dir, str(generation)], stdout=subprocess.PIPE, text=True)

    async def says(self):
        return (await asyncio.wait_for(asyncio.to_thread(self.p.stdout.readline), 20)).strip()

    def kill(self):
        self.p.kill()
        self.p.wait(10)
        self.p.stdout.close()


async def test_another_process_holds_the_port_and_is_killed(make_cfg, tmp_path):
    async with Rig(make_cfg, tmp_path) as r:
        gw, lease = r.gw, r.gw.lease
        mid = gw.messages.create(FIELD, "waiting", origin="web")["id"]
        gw.db.execute("UPDATE messages SET next_attempt_at=? WHERE id=?", (2e10, mid))
        s = await lease.release("updater", "firmware update", by="alice")
        first, second = Holder(s["lock_dir"], s["generation"]), None
        try:
            assert await first.says() == "held"
            await wait_for(lambda: lease.state == "held", timeout=5, what="held")
            assert lease.snapshot()["held_by"]["pid"] == first.p.pid
            second = Holder(s["lock_dir"], s["generation"])
            assert (await second.says()).startswith("busy")                  # never stolen, not even with the same lease
            with pytest.raises(LeaseError) as e:
                await lease.resume(s["generation"], by="alice")
            assert e.value.code == "port_busy"
            first.kill()
            await wait_for(lambda: lease.state == "returned", timeout=5, what="returned")
            left = sidecar.read_sidecar(s["lock_dir"], key_for(PORT))
            assert left["owner"] == "updater" and left["pid"] == first.p.pid  # stale: nobody cleaned up, and nobody believes it
            await asyncio.sleep(1.5)
            assert (lease.state, r.be.state) == ("returned", "stopped")
            r.ops.clear()
            await lease.resume(s["generation"], by="alice")
            await wait_for(lambda: r.be.state == "connected" and K.OP_TX_DISARM in r.ops, timeout=10, what="disarmed")
            assert set(r.ops[:r.ops.index(K.OP_TX_DISARM)]) <= READS, r.ops
            assert not gw.gate.armed and gw.messages.get(mid)["state"] == "QUEUED" and gw.messages.get(mid)["held"] is True
        finally:
            for h in (first, second):
                if h and h.p.poll() is None:
                    h.kill()


async def test_the_gateway_restarts_while_another_process_holds_the_port(make_cfg, tmp_path):
    r = Rig(make_cfg, tmp_path)
    await r.__aenter__()
    s = await r.gw.lease.release("updater", "firmware update", by="a")
    h = Holder(s["lock_dir"], s["generation"])
    try:
        assert await h.says() == "held"
        await r.gw.stop()
        r.make()
        await r.gw.start()
        await wait_for(lambda: r.gw.lease.state == "held", timeout=5, what="held after the restart")
        assert r.be.state == "stopped" and r.gw.lease.generation == s["generation"]
        with pytest.raises(LeaseError) as e:
            await r.gw.lease.resume(s["generation"], by="a")
        assert e.value.code == "port_busy"
    finally:
        h.kill()
        await r.gw.stop()


def test_event_socket_without_an_origin_still_needs_a_login(sim_app):
    gw, app = sim_app("s7origin", security={"auth_required": True})
    token = TokenStore(gw.cfg.gateway.data_dir + "/tokens.json").create("v", "viewer")
    with TestClient(app) as c:
        with pytest.raises(WebSocketDisconnect) as e:
            with c.websocket_connect("/api/v1/ws") as s:
                s.receive_json()
        assert e.value.code == 4401
        with c.websocket_connect("/api/v1/ws", headers={"Authorization": f"Bearer {token}"}) as s:
            assert s.receive_json()["type"] == "hello"
