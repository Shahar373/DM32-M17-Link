# SPDX-License-Identifier: MIT
"""m17link.domain.lease against Session 4's real gateway application and lease state machine. SIMULATION: the simulated
DM32 (no port is opened, no RF). Needs Session 4's code; skipped in a tree without it (the fp31-s2-studio workflow
runs it on a temporary merge of Session 4's enabling commit)."""
from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

pytest.importorskip("m17link_vgw.core.radio_lease")

from fastapi.testclient import TestClient  # noqa: E402
from vgw_fakes import wait_for  # noqa: E402

from m17link import lease as sdk  # noqa: E402
from m17link.devlock import DeviceBusy, DeviceLock, key_for  # noqa: E402
from m17link.domain.lease import (GatewayHandover, LeaseError, SerialLease, gateway_port, pending_lease,  # noqa: E402
                                  resume_pending)
from m17link_vgw.api import create_app  # noqa: E402
from m17link_vgw.core.gateway import Gateway  # noqa: E402
from m17link_vgw.radio.dm32.simulated import Dm32SimBackend  # noqa: E402

pytestmark = pytest.mark.integration
FIELD, PORT = "4X1ABC", "/dev/ttyFAKE0"


class Rig:
    """The real app over its own event loop (TestClient), a simulated radio and a real lock directory."""

    def __init__(self, make_cfg, tmp_path, sub="s2lease", auth=False):
        self.dir, self.state = str(tmp_path / "locks"), str(tmp_path / "cps-state")
        self.cfg = make_cfg(sub, radio={"backend": "dm32", "tx_enabled": True, "min_tx_gap_s": 0.1,
                                        "extra_lock_dirs": [], "dm32": {"port": PORT, "lock_dir": self.dir}},
                            field={"station": FIELD}, security={"auth_required": auth})
        self.tokens = {}

    def __enter__(self):
        self.gw = Gateway(self.cfg, backend=Dm32SimBackend(self.cfg, stations=(FIELD,)))
        self.app = create_app(self.gw)
        self.client = TestClient(self.app)
        self.client.__enter__()
        self.client.portal.call(self._connected)
        return self

    def __exit__(self, *a):
        self.client.__exit__(None, None, None)

    async def _connected(self):
        await wait_for(lambda: self.gw.backend.state == "connected", timeout=10, what="connected")

    def wait_state(self, state):
        async def go():
            await wait_for(lambda: self.gw.lease.state == state, timeout=6, what=state)
        self.client.portal.call(go)

    def request(self, headers=None):
        def send(method, path, body=None):
            r = self.client.request(method, path, json=body, headers=headers or {})
            return r.status_code, r.json()
        return send

    def handover(self, headers=None):
        return GatewayHandover(self.request(headers))


def test_hand_over_uses_the_gateways_generation_directory_and_lock_format(make_cfg, tmp_path):
    with Rig(make_cfg, tmp_path) as r:
        for expected in (1, 2):
            with gateway_port(r.handover(), "cps", "read configuration", state_dir=r.state, expected_port=PORT) as held:
                assert (held.generation, held.port, held.dirs, held.owner) == (expected, PORT, [r.dir], "cps")
                side = sdk.read_sidecar(r.dir, key_for(PORT))        # Session 4's own reader
                assert (side["owner"], side["generation"]) == ("cps", expected)
                r.wait_state("held")
                assert r.gw.lease.snapshot()["held_by"]["owner"] == "m17link-cps"
                assert pending_lease(r.state)["generation"] == expected
                with pytest.raises(DeviceBusy):
                    with sdk.hold_port(PORT, "updater", "x", run_dir=r.dir, wait_s=0.2):
                        pass
            assert r.gw.lease.state == "gateway" and pending_lease(r.state) is None
            assert sdk.read_sidecar(r.dir, key_for(PORT))["owner"] == "gateway"
        with gateway_port(r.handover(), "studio", "x", state_dir=r.state):
            pass


def test_an_error_inside_still_returns_the_cable(make_cfg, tmp_path):
    with Rig(make_cfg, tmp_path) as r:
        with pytest.raises(KeyError):
            with gateway_port(r.handover(), "cps", "x", state_dir=r.state):
                raise KeyError("boom")
        assert r.gw.lease.state == "gateway" and pending_lease(r.state) is None


def test_missing_and_stale_generation(make_cfg, tmp_path):
    with Rig(make_cfg, tmp_path) as r:
        h = r.handover()
        s = h.release("cps", "x")
        for body in ({}, None):
            assert r.request()("POST", "/api/v1/radio/lease/resume", body)[0] == 422
        with pytest.raises(LeaseError) as e:
            h.resume(s["generation"] - 1)
        assert (e.value.code, e.value.restored, e.value.state) == ("stale_lease", False, "released")
        h.cancel(s["generation"])
        assert h.state()["state"] == "gateway"


def test_concurrent_updater_keeps_its_lease_and_ours_is_refused(make_cfg, tmp_path):
    with Rig(make_cfg, tmp_path) as r:
        h = r.handover()
        s = h.release("updater", "firmware")
        with pytest.raises(LeaseError) as e:
            with gateway_port(r.handover(), "cps", "x", state_dir=r.state):
                raise AssertionError("must not get the port")
        assert e.value.code == "lease_busy" and h.state()["owner"] == "updater" and pending_lease(r.state) is None
        h.cancel(s["generation"])


def test_somebody_takes_the_lock_between_release_and_claim(make_cfg, tmp_path):
    with Rig(make_cfg, tmp_path) as r:
        real = r.handover()
        other = DeviceLock(r.dir, key_for(PORT), "flash-tool")

        class Racing(GatewayHandover):
            calls = 0

            def state(self):
                s = super().state()
                Racing.calls += 1
                if Racing.calls == 1:
                    other.acquire(wait_s=2)
                return s
        try:
            with pytest.raises(LeaseError) as e:
                with gateway_port(Racing(real.request), "cps", "x", state_dir=r.state, wait_s=0.2):
                    raise AssertionError("must not get the port")
            assert e.value.code == "lease_busy" and e.value.restored is False
            r.wait_state("held")                          # neither cancelled nor resumed under the other program
        finally:
            other.release()


def test_a_lost_answer_cancels_only_our_own_lease(make_cfg, tmp_path):
    with Rig(make_cfg, tmp_path) as r:
        send = r.request()

        def lossy(method, path, body=None):
            status, data = send(method, path, body)
            if path.endswith("/release"):
                raise OSError("connection reset")
            return status, data
        with pytest.raises(LeaseError) as e:
            GatewayHandover(lossy).release("cps", "x")
        assert (e.value.code, e.value.restored) == ("gateway_unreachable", True) and r.gw.lease.state == "gateway"


def test_unreachable_gateway_never_leads_to_direct_access(tmp_path):
    def down(method, path, body=None):
        raise ConnectionRefusedError()
    with pytest.raises(LeaseError) as e:
        with gateway_port(GatewayHandover(down), "cps", "x", state_dir=str(tmp_path / "s")):
            raise AssertionError("must not get the port")
    assert e.value.code == "lease_unknown" and e.value.restored is None
    assert not list(tmp_path.rglob("*.lock"))


def test_gateway_gone_before_resume_is_reported_and_stays_pending(make_cfg, tmp_path):
    with Rig(make_cfg, tmp_path) as r:
        send, down = r.request(), []

        def flaky(method, path, body=None):
            if down:
                raise OSError("gone")
            return send(method, path, body)
        with pytest.raises(LeaseError) as e:
            with gateway_port(GatewayHandover(flaky), "cps", "x", state_dir=r.state):
                down.append(1)
        assert (e.value.code, e.value.restored) == ("gateway_not_restored", None)
        assert pending_lease(r.state)["generation"] == 1
        with pytest.raises(LeaseError) as e:
            with gateway_port(r.handover(), "cps", "y", state_dir=r.state):
                pass
        assert e.value.code == "lease_pending"
        down.clear()
        resume_pending(r.handover(), r.state)
        assert r.gw.lease.state == "gateway" and pending_lease(r.state) is None


def test_gateway_restart_during_a_hand_over(make_cfg, tmp_path):
    with Rig(make_cfg, tmp_path) as r:
        h = r.handover()
        s = h.release("cps", "x")
        mine = SerialLease(s["port"], "x", run_dir=s["lock_dir"], generation=s["generation"]).acquire()
    try:
        with _again(r) as r2:
            assert r2.handover().state()["generation"] == s["generation"]
            assert r2.gw.lease.state != "gateway" and r2.gw.backend.state != "connected"
            with pytest.raises(LeaseError) as e:
                r2.handover().resume(s["generation"])
            assert e.value.code == "port_busy"
            mine.release()
            r2.wait_state("returned")
            r2.handover().resume(s["generation"])
            assert r2.gw.lease.state == "gateway"
    finally:
        mine.release()


class _again:
    """The same configuration and database, a new gateway process."""

    def __init__(self, rig):
        self.rig = rig

    def __enter__(self):
        r = self.rig
        r.gw = Gateway(r.cfg, backend=Dm32SimBackend(r.cfg, stations=(FIELD,)))
        r.client = TestClient(create_app(r.gw))
        r.client.__enter__()
        return r

    def __exit__(self, *a):
        self.rig.client.__exit__(None, None, None)


def test_a_client_that_crashes_leaves_the_cable_until_a_person_resumes(make_cfg, tmp_path):
    with Rig(make_cfg, tmp_path) as r:
        h = r.handover()
        s = h.release("cps", "x")
        os.makedirs(r.state)
        with open(os.path.join(r.state, "pending-lease.json"), "w", encoding="utf-8") as f:
            json.dump({"generation": s["generation"]}, f)
        code = ("import os,sys\nfrom m17link.domain.lease import SerialLease\n"
                "SerialLease(sys.argv[1],'x',run_dir=sys.argv[2],generation=1,wait_s=2).acquire()\nos._exit(9)\n")
        assert subprocess.run([sys.executable, "-c", code, PORT, r.dir], env=dict(os.environ)).returncode == 9
        r.wait_state("returned")
        assert r.gw.backend.state == "stopped"             # no resume by itself
        resume_pending(h, r.state)
        assert r.gw.lease.state == "gateway"


def test_expired_claim_is_refused_and_given_back(make_cfg, tmp_path):
    with Rig(make_cfg, tmp_path) as r:
        real = r.handover()

        class Slow(GatewayHandover):
            waited = False

            def state(self):
                if not Slow.waited:
                    Slow.waited = True
                    r.wait_state("expired")
                return super().state()
        with pytest.raises(LeaseError) as e:
            with gateway_port(Slow(real.request), "cps", "x", state_dir=r.state, claim_within_s=1):
                raise AssertionError("must not get the port")
        assert (e.value.code, e.value.restored) == ("lease_expired", True)


def test_a_lock_directory_that_is_not_here_is_refused_and_given_back(make_cfg, tmp_path):
    with Rig(make_cfg, tmp_path) as r:
        send = r.request()

        def elsewhere(method, path, body=None):
            status, data = send(method, path, body)
            if path.endswith("/release"):
                data["lock_dir"] = str(tmp_path / "another-computer")
            return status, data
        with pytest.raises(LeaseError) as e:
            with gateway_port(GatewayHandover(elsewhere), "cps", "x", state_dir=r.state):
                raise AssertionError("must not get the port")
        assert (e.value.code, e.value.restored) == ("lease_not_local", True)


def test_authentication_and_csrf(make_cfg, tmp_path):
    with Rig(make_cfg, tmp_path, auth=True) as r:
        def fails(headers, code):
            with pytest.raises(LeaseError) as e:
                r.handover(headers).release("cps", "x")
            assert e.value.code in code, e.value.code
            assert r.gw.lease.state == "gateway"
        fails(None, ("lease_unknown", "lease_unauthorized"))
        admin, viewer = r.app.state.tokens.create("a", "admin"), r.app.state.tokens.create("v", "viewer")
        fails({"Authorization": f"Bearer {viewer}"}, ("lease_forbidden", "forbidden"))
        login = r.client.post("/api/v1/auth/login", json={"token": admin})
        assert login.status_code == 200
        fails(None, ("lease_forbidden",))                                  # cookie without the CSRF token
        csrf = {"X-CSRF-Token": login.json()["csrf"]}
        with gateway_port(r.handover(csrf), "cps", "x", state_dir=r.state):
            pass
        r.client.cookies.clear()
        with gateway_port(r.handover({"Authorization": f"Bearer {admin}"}), "cps", "x", state_dir=r.state):
            pass
