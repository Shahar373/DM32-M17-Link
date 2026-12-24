# SPDX-License-Identifier: MIT
"""Findings S4-1 to S4-4 of docs/fp31/UPDATER_REVIEW.md. SIMULATION: the simulated DM32 (no port, no RF); the locks are
real, and the other program is another process."""
from __future__ import annotations

import os
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient
from test_fp31_s4_lease import PORT, Rig
from vgw_fakes import wait_for

from m17link import kiss as K
from m17link.devlock import DeviceBusy, DeviceLock, key_for
from m17link_vgw.api import create_app
from m17link_vgw.core.radio_lease import LeaseError

pytestmark = pytest.mark.integration

# a requester that does what C3 rule 3 says with the gateway's answer
REQUESTER = """
import json, sys, time
from m17link import lease
s = json.loads(sys.argv[1])
with lease.hold_port(s["port"], "updater", "u", run_dir=s["lock_dir"], extra_lock_dirs=s["extra_lock_dirs"],
                     generation=s["generation"], wait_s=0):
    print("held", flush=True)
    time.sleep(120)
"""
# a Phase 10 gateway: it locks its own directory only, under the same key
PHASE10 = """
import sys
from m17link.devlock import DeviceBusy, DeviceLock, key_for
try:
    DeviceLock(sys.argv[1], key_for(sys.argv[2]), "m17link-gateway").acquire()
    print("opened", flush=True)
except DeviceBusy:
    print("refused", flush=True)
"""


def run(code, *args):
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(p for p in sys.path if p)}       # the SDK of this checkout
    p = subprocess.Popen([sys.executable, "-c", code, *args], stdout=subprocess.PIPE, text=True, env=env)
    return p, p.stdout.readline().strip()


def rig_with_phase10(make_cfg, tmp_path, sub):
    legacy = tmp_path / "phase10-run"
    legacy.mkdir()
    r = Rig(make_cfg, tmp_path, sub)
    r.cfg.radio.extra_lock_dirs = [str(legacy), str(tmp_path / "not-installed")]
    return r, str(legacy)


# ---- S4-1 -----------------------------------------------------------------------------------------------------------
async def test_the_answer_names_every_lock_directory_and_phase10_stays_out(make_cfg, tmp_path):
    import json
    r, legacy = rig_with_phase10(make_cfg, tmp_path, "s41")
    async with r:
        s = await r.gw.lease.release("updater", "u", by="a")
        assert s["extra_lock_dirs"] == [legacy] and s["lock_dir"] == r.dir
        holder, said = run(REQUESTER, json.dumps(s))
        try:
            assert said == "held"
            old, said = run(PHASE10, legacy, PORT)
            old.wait(10)
            assert said == "refused"
            await wait_for(lambda: r.gw.lease.state == "held", timeout=5, what="held")
        finally:
            holder.kill()
            holder.wait()
        await wait_for(lambda: r.gw.lease.state == "returned", timeout=5, what="returned")


async def test_a_phase10_gateway_holding_the_port_blocks_the_hand_back(make_cfg, tmp_path):
    r, legacy = rig_with_phase10(make_cfg, tmp_path, "s41b")
    async with r:
        await r.gw.lease.release("updater", "u", by="a")
        lk = DeviceLock(legacy, key_for(PORT), "m17link-gateway").acquire()
        try:
            with pytest.raises(LeaseError) as e:
                await r.gw.lease.resume(1, by="a")
            assert e.value.code == "port_busy" and r.be.state == "stopped"
        finally:
            lk.release()


def test_features_and_snapshot_report_revision_2(make_cfg, tmp_path):
    r = Rig(make_cfg, tmp_path, "rev")
    with TestClient(create_app(r.gw, static_dir="/nonexistent")) as c:
        assert c.get("/api/v1/features").json()["contracts"]["fp31"] == 2
        assert c.get("/api/v1/radio/lease").json()["extra_lock_dirs"] == []


# ---- S4-2 -----------------------------------------------------------------------------------------------------------
async def test_hddata_that_fails_to_start_does_not_leave_the_lease_resuming(make_cfg, tmp_path, monkeypatch):
    async with Rig(make_cfg, tmp_path, "s42") as r:
        await r.gw.lease.release("updater", "u", by="a")

        def boom():
            raise RuntimeError("injected")
        monkeypatch.setattr(r.gw.hddata, "start", boom)
        s = await r.gw.lease.resume(1, by="a")
        assert s["state"] == "gateway" and not r.gw.gate.hold and not r.gw.gate.armed
        await wait_for(lambda: r.be.state == "connected", timeout=10, what="connected")
        monkeypatch.undo()
        assert (await r.gw.lease.release("cps", "c", by="a"))["state"] == "released"


async def test_a_radio_start_that_raises_leaves_a_lease_that_can_be_resumed(make_cfg, tmp_path, monkeypatch):
    async with Rig(make_cfg, tmp_path, "s42b") as r:
        await r.gw.lease.release("updater", "u", by="a")

        async def boom():
            raise RuntimeError("injected")
        monkeypatch.setattr(r.gw, "start_radio_for_lease", boom)
        with pytest.raises(LeaseError) as e:
            await r.gw.lease.resume(1, by="a")
        assert e.value.code == "resume_failed" and r.gw.lease.state == "released" and r.gw.gate.hold
        assert r.be.state == "stopped" and not r.gw.claim.held
        monkeypatch.undo()
        assert (await r.gw.lease.resume(1, by="a"))["state"] == "gateway"
        await wait_for(lambda: r.be.state == "connected", timeout=10, what="connected")
