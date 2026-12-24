# SPDX-License-Identifier: MIT
"""One cable, three users: the gateway, the updater (S1) and the CPS (S2), with their own lock code. SIMULATION: the
simulated DM32 and real DeviceLocks on a port that does not exist. Skipped where S1 or S2 is not in the build."""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient
from test_fp31_s4_lease import PORT, Rig

from m17link_vgw.api import create_app

updater = pytest.importorskip("m17link_updater.lease")
cps = pytest.importorskip("m17link.domain.lease")
from m17link_updater.errors import UpdateError  # noqa: E402

pytestmark = pytest.mark.integration


def client(rig):
    c = TestClient(create_app(rig.gw, static_dir="/nonexistent"))
    return c


def connected(rig):
    import time
    end = time.time() + 10
    while rig.be.state != "connected" and time.time() < end:
        time.sleep(0.05)
    assert rig.be.state == "connected"


def release(c, owner):
    return c.post("/api/v1/radio/lease/release", json={"owner": owner, "purpose": "test"})


def test_neither_program_takes_a_port_the_gateway_uses(tmp_path):
    """The simulated radio has no port, so this is the gateway's real serial transport, on a pseudo terminal."""
    pytest.importorskip("serial")
    import os

    from m17link_gateway.radio import ExclusiveSerialTransport

    main, far = os.openpty()
    port, run_dir = os.ttyname(far), str(tmp_path / "locks")
    gateway = ExclusiveSerialTransport(port, lock_dir=run_dir)
    gateway.open()
    try:
        with pytest.raises(UpdateError, match="port_busy"):
            updater.LocalLease(run_dir).acquire(port, "update")
        with pytest.raises(cps.LeaseError) as e:
            cps.SerialLease(port, "read", run_dir=run_dir).acquire()
        assert e.value.code == "lease_busy"
    finally:
        gateway.close()
        os.close(main)
        os.close(far)
    updater.LocalLease(run_dir).acquire(port, "update")()


@pytest.mark.parametrize("first", ["updater", "cps"])
def test_after_a_hand_over_only_one_program_gets_the_cable(make_cfg, tmp_path, first):
    r = Rig(make_cfg, tmp_path, first)
    with client(r) as c:
        connected(r)
        s = release(c, first).json()
        assert s["state"] == "released"
        other = release(c, "cps" if first == "updater" else "updater")
        assert other.status_code == 409 and other.json()["error"] == "lease_busy"
        up, conf = updater.LocalLease(r.dir), cps.SerialLease(PORT, "write", run_dir=r.dir)
        if first == "updater":
            unlock = up.acquire(PORT, "update")
            with pytest.raises(cps.LeaseError):
                conf.acquire()
        else:
            conf.acquire()
            unlock = lambda: conf.release()  # noqa: E731
            with pytest.raises(UpdateError, match="port_busy"):
                up.acquire(PORT, "update")
        busy = c.post("/api/v1/radio/lease/resume", json={"generation": s["generation"]})
        assert busy.status_code == 409 and busy.json()["error"] == "port_busy"
        unlock()
        assert c.post("/api/v1/radio/lease/resume", json={"generation": s["generation"]}).json()["state"] == "gateway"


# ---- the programs' own hand-over clients ----------------------------------------------------------------------------
@pytest.mark.xfail(reason="outstanding (S1): its release sends no owner, so the gateway refuses it", strict=False)
def test_the_updaters_own_client_gets_the_cable_and_returns_it(make_cfg, tmp_path):
    r = Rig(make_cfg, tmp_path, "s1client")
    with client(r) as c:
        connected(r)

        class Api:
            def release(self, purpose):
                import urllib.error
                res = c.post("/api/v1/radio/lease/release", json={"purpose": purpose})
                if res.status_code != 200:
                    raise urllib.error.HTTPError("x", res.status_code, "refused", {}, None)
                return res.json()

            def resume(self, generation):
                assert c.post("/api/v1/radio/lease/resume", json={"generation": generation}).status_code == 200

        done = updater.GatewayLease(Api(), updater.LocalLease(r.dir)).acquire(PORT, "update")
        done(resume=True)
        assert c.get("/api/v1/radio/lease").json()["state"] == "gateway"


@pytest.mark.xfail(reason="outstanding (S2): no owner on release, no generation on resume", strict=False)
def test_the_cps_own_client_hands_over_and_back(make_cfg, tmp_path):
    r = Rig(make_cfg, tmp_path, "s2client")
    with client(r) as c:
        connected(r)

        def post(path, body):
            res = c.post(path, json=body)
            return res.status_code, json.loads(res.text)

        h = cps.GatewayHandover(post)
        h.release("read")
        h.resume()
        assert c.get("/api/v1/radio/lease").json()["state"] == "gateway"
