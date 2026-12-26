# SPDX-License-Identifier: MIT
"""The updater against S4's real gateway application over real HTTP on loopback, with its real login, lease, lock files
and database; the gateway's radio is its simulated DM32 and the updater's is the pinned flasher's simulated radio.
SIMULATION. Runs only in a tree that holds both branches (docs/fp31/s1/INTEGRATION.md); skipped on S1 alone.

S4-1 (docs/fp31/UPDATER_REVIEW.md) is not in S4's branch yet: it reports contracts.fp31 = 1 and names no extra lock
directories, so today's gateway is refused (test_todays_gateway_is_refused, no stand-in). Every other test uses
``stand_in_for_s4_1``, which adds exactly those two things in this test process. It is NOT S4's implementation and these
results must be repeated against it."""
import json
import os
import pathlib
import socket
import subprocess
import sys
import threading
import time

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
if not (ROOT / "gateway" / "vgw" / "m17link_vgw" / "core" / "radio_lease.py").is_file():
    pytest.skip("S4's lease is not in this tree", allow_module_level=True)
for p in (ROOT / "gateway" / "vgw", ROOT / "gateway", ROOT / "sdr"):
    sys.path.insert(0, str(p))

uvicorn = pytest.importorskip("uvicorn")
import httpx                                                            # noqa: E402

from m17link import kiss as K, lease as sdk_lease                       # noqa: E402
from m17link.devlock import DeviceLock, holder, key_for, lock_path       # noqa: E402
from m17link_updater import lease, service, sim, spool                  # noqa: E402
from m17link_vgw import capabilities                                     # noqa: E402
from m17link_vgw.api import create_app                                  # noqa: E402
from m17link_vgw.config import load                                     # noqa: E402
from m17link_vgw.core import radio_lease                                # noqa: E402
from m17link_vgw.core.gateway import Gateway                            # noqa: E402
from m17link_vgw.radio.dm32.simulated import Dm32SimBackend             # noqa: E402
from m17link_vgw.security import TokenStore                             # noqa: E402
from world import World                                                 # noqa: E402

PORT, FIELD = "/dev/ttyFAKE0", "4X1ABC"
WRITE, SUM = 0x0E, 0x07


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def until(cond, what, s=20):
    end = time.monotonic() + s
    while not cond():
        assert time.monotonic() < end, what
        time.sleep(0.02)


class GatewayProcess:
    """One run of the gateway: its own event loop and HTTP server. A restart is a new one over the same data."""

    def __init__(self, cfg, port):
        self.be = Dm32SimBackend(cfg, stations=(FIELD,))
        self.gw = Gateway(cfg, backend=self.be)
        self.mute, radio = set(), self.be.world.gateway_radio
        real = radio._on_control
        radio._on_control = lambda req, now: None if req.opcode in self.mute else real(req, now)
        self.server = uvicorn.Server(uvicorn.Config(create_app(self.gw, static_dir="/nonexistent"), host="127.0.0.1",
                                                    port=port, log_level="critical", lifespan="on"))
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        until(lambda: self.server.started, "gateway up")

    def stop(self):
        self.server.should_exit = True
        self.thread.join(20)
        assert not self.thread.is_alive()


class Bench:
    def __init__(self, tmp, rf_root):
        self.locks, self.phase10 = str(tmp / "locks"), str(tmp / "phase10")
        (tmp / "phase10").mkdir()
        self.cfg = load(None, {
            "gateway": {"data_dir": str(tmp / "gw"), "callsign": "GW1TST", "latitude": 31.9, "longitude": 35.0},
            "radio": {"backend": "dm32", "tx_enabled": True, "min_tx_gap_s": 0.1, "extra_lock_dirs": [str(tmp / "phase10")],
                      "dm32": {"port": PORT, "lock_dir": self.locks}},
            "simulation": {"time_scale": 100.0}, "telegram": {"enabled": False},
            "messaging": {"hold_queued_after_restart": False}, "field": {"station": FIELD},
            "security": {"auth_required": True}})
        tokens = TokenStore(str(tmp / "gw" / "tokens.json"))
        self.admin, self.viewer = tokens.create("updater", "admin"), tokens.create("v", "viewer")
        self.port = free_port()
        self.url = f"http://127.0.0.1:{self.port}"
        self.g = GatewayProcess(self.cfg, self.port)
        until(lambda: self.g.be.state == "connected", "radio connected")
        self.w = World(tmp / "u", rf_root)
        self.dev = self.w.record["device_id"]
        self.ctl = self.controller()

    def controller(self, token=None, **kw):
        kw.setdefault("restart_wait_s", 20)
        leases = lease.GatewayLease(lease.GatewayClient(self.url, token or self.admin), str(self.w.data))
        return service.Controller(str(self.w.data), tool=self.w.tool, port=PORT, port_factory=self.w.radio.port,
                                  leases=leases, post_check=self.w.answer, power_wait_s=10, only_label="B", **kw)

    def http(self, method, path, **kw):
        return httpx.request(method, self.url + path, headers={"Authorization": "Bearer " + self.admin}, trust_env=False, **kw)

    def state(self):
        return self.http("GET", "/api/v1/radio/lease").json()

    def start(self, kind="update", sha="v2", ctl=None):
        ctl = ctl or self.ctl
        sha = {"v1": self.w.sha1, "v2": self.w.sha2}.get(sha, sha)
        if kind != "update":
            sha = None
        confirm = sha and sha[-8:]
        if kind == "recover":
            d = next(d for d in ctl.status()["devices"] if d["device_id"] == self.dev)
            confirm = d["recovery_confirm"]
            if not confirm:                 # nothing seen to work yet: what was there before, under its own name (S8-44)
                sha, confirm = "before", d["before_confirm"]
        ctl.start(kind, self.dev, sha, confirm)

    def finish(self, answer=True, ctl=None):
        ctl = ctl or self.ctl
        while ctl.busy():
            j = ctl.current_job
            if j.user_action == "radio_off" and not j.off_answered.is_set():
                try:
                    ctl.radio_off(j.id)
                except Exception:
                    pass
            if j.state == "WAIT_RESTART" and answer is not None and not j.restarted.is_set():
                try:
                    ctl.restarted(j.id, answer)
                except Exception:
                    pass
            ctl.thread.join(0.02)
        ctl.wait(30)
        return ctl.current_job

    def gateway_back(self):
        until(lambda: self.state()["state"] == "gateway" and self.g.be.state == "connected", "gateway has the radio again")
        assert not self.g.gw.gate.armed

    def stays_off(self, s=1.5):
        time.sleep(s)
        assert self.state()["state"] in ("released", "returned") and self.g.be.state == "stopped"


def stand_in(monkeypatch):
    """What S4-1 asks of the gateway and S4 has not delivered: the revision and the list of extra lock directories."""
    if capabilities.CONTRACTS["fp31"] >= lease.CONTRACT:
        return                                              # S4 has it: nothing is added
    monkeypatch.setitem(capabilities.CONTRACTS, "fp31", lease.CONTRACT)
    real = radio_lease.RadioLease.snapshot
    monkeypatch.setattr(radio_lease.RadioLease, "snapshot",
                        lambda self: dict(real(self), extra_lock_dirs=[d for d in self.cfg.radio.extra_lock_dirs if d]))


@pytest.fixture
def plain(tmp_path, rf_root, monkeypatch):
    monkeypatch.setenv("M17LINK_RUN_DIR", str(tmp_path / "somewhere-else"))     # the updater's own default, never used
    for k in ("http_proxy", "HTTP_PROXY"):
        monkeypatch.delenv(k, raising=False)
    bench = Bench(tmp_path, rf_root)
    yield bench
    bench.ctl.wait(90)
    bench.g.stop()


@pytest.fixture
def b(monkeypatch, plain):
    stand_in(monkeypatch)
    return plain


def locked(directory):
    return holder(lock_path(directory, key_for(PORT)))


def outcome(job):
    return job.state, job.facts["gateway"]


def test_todays_gateway_is_refused(plain):
    """No stand-in: the real S4 gateway as it is now."""
    if capabilities.CONTRACTS["fp31"] >= lease.CONTRACT:
        pytest.skip("S4 reports contracts 2 now")
    before = dict(plain.w.radio.images)
    plain.start()
    job = plain.finish()
    assert (job.state, job.error["code"]) == ("ABORTED", "gateway_too_old")
    assert plain.w.radio.sessions == 0 and plain.w.radio.images == before
    assert plain.state()["state"] == "gateway" and plain.g.be.state == "connected" and (locked(plain.locks) or {}).get("owner") != "m17link-updater"


def test_successful_update_takes_the_cable_and_gives_it_back(b):
    held = []

    def seen(op, n):
        if op == WRITE and n == 1:
            held.append((b.state(), b.g.be.state, locked(b.locks)["owner"], locked(b.phase10)["owner"]))
    b.w.radio.on_request = seen
    b.start()
    job = b.finish()
    assert outcome(job) == ("DONE", "restored"), job.data()
    state, radio, lock, lock10 = held[0]
    assert state["state"] == "held" and state["held_by"]["pid"] == os.getpid() and radio == "stopped"
    assert lock == lock10 == "m17link-updater"
    assert locked(str(b.w.tmp.parent / "somewhere-else")) is None
    b.gateway_back()
    assert locked(b.phase10)["owner"] != "m17link-updater"      # the gateway has it again
    assert sdk_lease.read_sidecar(b.locks, key_for(PORT))["owner"] == "gateway"


@pytest.mark.parametrize("mode", ["unplugged", "power"])
def test_interrupted_update_keeps_the_gateway_off_until_recovery(b, mode):
    b.w.radio.fault = (WRITE, 2, mode)
    b.start()
    job = b.finish()
    assert outcome(job) == ("UNKNOWN", "not_restored") and job.facts["recovery_required"], job.data()
    b.stays_off()
    with pytest.raises(Exception, match="recovery_required"):
        b.ctl.give_back(b.dev)
    b.w.radio.fault = None
    b.start()
    assert b.finish().error["code"] == "unresolved_job"
    b.start("recover")
    job = b.finish()
    assert outcome(job) == ("DONE", "restored"), job.data()
    b.gateway_back()


def test_cancel_before_writing(b):
    b.w.radio.on_request = lambda op, n: op == SUM and n == 1 and b.ctl.cancel(b.ctl.current_job.id)
    before = dict(b.w.radio.images)
    b.start()
    job = b.finish()
    assert outcome(job) == ("ABORTED", "restored") and b.w.radio.images == before
    b.gateway_back()


def test_restart_timeout_is_not_success_and_check_settles_it(b):
    ctl = b.controller(restart_wait_s=0.3)
    b.start(ctl=ctl)
    job = b.finish(answer=None, ctl=ctl)
    assert (job.state, job.error["code"], job.facts["gateway"]) == ("UNKNOWN", "boot_unconfirmed", "not_restored")
    b.stays_off()
    b.start("check")
    job = b.finish()
    assert outcome(job) == ("DONE", "restored"), job.data()
    b.gateway_back()


def test_operator_reports_that_the_radio_did_not_start(b):
    b.start()
    job = b.finish(answer=False)
    assert (job.state, job.error["code"], job.facts["gateway"]) == ("FAILED", "radio_did_not_start", "not_restored")
    with pytest.raises(Exception, match="recovery_required"):
        b.ctl.give_back(b.dev)
    b.stays_off()


def test_resume_that_the_gateway_refuses(b, monkeypatch):
    other = DeviceLock(b.locks, key_for(PORT), "something-else")
    real, taken = lease.GatewayClient.resume, []

    def resume(self, generation):
        if not taken:
            taken.append(other.acquire(wait_s=2))
        return real(self, generation)
    monkeypatch.setattr(lease.GatewayClient, "resume", resume)
    b.start()
    job = b.finish()
    assert outcome(job) == ("DONE", "not_restored"), job.data()         # the install itself stands
    assert b.g.be.state == "stopped" and not b.ctl.status()["job"]["success"]
    other.release()
    monkeypatch.setattr(lease.GatewayClient, "resume", real)
    assert b.ctl.give_back(b.dev) == {"gateway": "restored"}
    b.gateway_back()


def test_resume_accepted_but_the_radio_stays_away(b, monkeypatch):
    monkeypatch.setattr(lease, "RESTORE_WAIT_S", 3.0)

    def vanish(op, n):
        if op == WRITE and n == 1:
            b.g.mute = set(range(256))
    b.w.radio.on_request = vanish
    b.start()
    job = b.finish()
    assert outcome(job) == ("DONE", "not_restored") and b.state()["state"] == "gateway", job.data()


def test_resume_by_an_administrator_during_the_write(b):
    answers = []

    def intrude(op, n):
        if op == WRITE and n == 1:
            answers.append(b.http("POST", "/api/v1/radio/lease/resume", json={"generation": b.state()["generation"]}))
    b.w.radio.on_request = intrude
    b.start()
    job = b.finish()
    assert answers[0].status_code == 409 and answers[0].json()["error"] == "port_busy"
    assert outcome(job) == ("DONE", "restored"), job.data()


def test_gateway_gone_just_before_the_first_write(b):
    gone = []

    def stop(op, n):
        if op == SUM and n == 1:
            gone.append(b.g.stop())
    b.w.radio.on_request = stop
    before = dict(b.w.radio.images)
    b.start()
    job = b.finish()
    assert (job.state, job.error["code"]) == ("ABORTED", "handover_lost") and b.w.radio.images == before, job.data()
    b.g = GatewayProcess(b.cfg, b.port)


def test_wrong_radio(b):
    radio_a = sim.SimRadio(b.w.tool, "A", app=b.w.v1)
    b.ctl.engine.port_factory = radio_a.port
    before = dict(radio_a.images)
    b.start()
    job = b.finish()
    assert (job.state, job.error["code"], job.facts["gateway"]) == ("ABORTED", "unknown_device", "restored"), job.data()
    assert radio_a.images == before


def test_cps_holds_the_cable(b):
    s = b.http("POST", "/api/v1/radio/lease/release", json={"owner": "cps", "purpose": "read"}).json()
    with sdk_lease.hold_port(PORT, "cps", "read", run_dir=b.locks, generation=s["generation"]):
        b.start()
        job = b.finish()
        assert (job.state, job.error["code"]) == ("ABORTED", "lease_busy") and b.w.radio.sessions == 0
    until(lambda: b.state()["state"] == "returned", "cps gave it up")
    b.start()
    assert b.finish().error["code"] == "lease_busy"          # still the CPS's to give back
    assert b.ctl.give_back(b.dev) == {"gateway": "not_restored"}


def test_gateway_restarts_in_the_middle_of_the_write(b):
    done = []

    def restart(op, n):
        if op == WRITE and n == 2 and not done:
            done.append(1)
            b.g.stop()
            b.g = GatewayProcess(b.cfg, b.port)
            time.sleep(1.0)
            done.append((b.g.be.state, b.state()["state"]))
    b.w.radio.on_request = restart
    b.start()
    job = b.finish()
    assert done == [1, ("stopped", "held")]
    assert outcome(job) == ("DONE", "restored"), job.data()
    b.gateway_back()


def test_gateway_gone_before_the_update_means_no_update(b):
    b.g.stop()
    before = dict(b.w.radio.images)
    b.start()
    job = b.finish()
    assert (job.state, job.error["code"]) == ("ABORTED", "gateway_unreachable") and b.w.radio.sessions == 0
    assert b.w.radio.images == before and job.facts["gateway"] == "unknown"
    b.g = GatewayProcess(b.cfg, b.port)


@pytest.mark.parametrize("token", ["viewer", "wrong"])
def test_authentication(b, token):
    ctl = b.controller(token=b.viewer if token == "viewer" else "nonsense")
    b.start(ctl=ctl)
    job = b.finish(ctl=ctl)
    assert (job.state, job.error["code"]) == ("ABORTED", "gateway_auth")
    assert b.state()["state"] == "gateway" and b.g.be.state == "connected"


def test_unconfirmed_radio_stop_refuses_the_hand_over(b, monkeypatch):
    monkeypatch.setattr(radio_lease, "STOP_WAIT_S", 2.0)
    b.g.mute = {K.OP_TX_DISARM}
    b.start()
    job = b.finish()
    assert (job.state, job.error["code"]) == ("ABORTED", "stop_unconfirmed"), job.data()
    assert b.w.radio.sessions == 0 and b.state()["state"] == "gateway"


CRASH = """
import os, sys
sys.path[:0] = sys.argv[1].split(os.pathsep)
from m17link_updater import lease
lease.GatewayLease(lease.GatewayClient(sys.argv[2], sys.argv[3]), sys.argv[4]).acquire(sys.argv[5], "crash test")
os._exit(9)
"""


def test_updater_process_dies_holding_the_port(b):
    path = str(ROOT / "updater") + ":" + str(ROOT / "host" / "sdk" / "python")
    r = subprocess.run([sys.executable, "-c", CRASH, path, b.url, b.admin, str(b.w.data), PORT], timeout=60)
    assert r.returncode == 9
    until(lambda: b.state()["state"] == "returned", "the dead holder is seen")
    b.stays_off()
    b.start()                                               # the next job recognises the lease as the updater's
    job = b.finish()
    assert outcome(job) == ("DONE", "restored"), job.data()


OTHER_PROCESS = """
import json, sys
sys.path[:0] = sys.argv[1].split(":")
from m17link_updater import lease, service
from world import World
rf, url, token, tmp = sys.argv[2:6]
w = World(tmp, rf)
leases = lease.GatewayLease(lease.GatewayClient(url, token), str(w.data))
c = service.Controller(str(w.data), tool=w.tool, port=sys.argv[6], port_factory=w.radio.port, leases=leases,
                       post_check=w.answer, restart_wait_s=20, power_wait_s=10, only_label="B")
c.start("update", w.record["device_id"], w.sha2, w.sha2[-8:])
while c.busy():
    if c.current_job.user_action == "radio_off" and not c.current_job.off_answered.is_set():
        c.radio_off(c.current_job.id)
    if c.current_job.state == "WAIT_RESTART" and not c.current_job.restarted.is_set():
        c.restarted(c.current_job.id, True)
    c.thread.join(0.05)
print(json.dumps(c.current_job.data()))
"""


def test_whole_update_with_the_updater_in_its_own_process(b, tmp_path, rf_root):
    path = ":".join(str(ROOT / p) for p in ("updater", "host/sdk/python", "tests/fp31_updater"))
    r = subprocess.run([sys.executable, "-c", OTHER_PROCESS, path, str(rf_root), b.url, b.admin, str(tmp_path / "other"), PORT],
                       timeout=120, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-3000:]
    job = json.loads(r.stdout.splitlines()[-1])
    assert job["success"] and job["facts"]["gateway"] == "restored", job
    b.gateway_back()


def test_expired_claim_and_stale_generation(b, monkeypatch):
    monkeypatch.setattr(lease, "CLAIM_WITHIN_S", 1)
    gl = b.ctl.engine.leases
    before = b.state()["generation"]
    gl._note(pending_after=before)
    gl.client.release("an answer that never arrived")
    until(lambda: b.state()["state"] == "expired", "claim expiry")
    held = gl.acquire(PORT, "later")
    assert b.state()["generation"] == before + 1          # the same lease, taken up, not a second one
    held.release(resume=False)
    with pytest.raises(lease.GatewayError) as e:
        gl.client.resume(before)
    assert e.value.code == "stale_lease" and e.value.definite
    assert gl.restore() == "restored"
    b.gateway_back()


def test_the_web_api_is_mounted_by_the_gateway_itself(b, tmp_path, monkeypatch):
    server = spool.Server(str(tmp_path / "spool"), b.ctl)
    server.step()
    monkeypatch.setenv("M17LINK_UPDATER_SPOOL", str(tmp_path / "spool"))
    with httpx.Client(base_url=b.url, trust_env=False) as c:
        h = {"Authorization": "Bearer " + b.admin}
        modules = {m["name"]: m for m in c.get("/api/v1/features", headers=h).json()["modules"]}
        assert modules["update"] == {"name": "update", "available": True, "problem": ""}
        s = c.get("/api/v1/update/status", headers={"Authorization": "Bearer " + b.viewer}).json()
        assert s["installed"] and s["online"] and s["device"]["label"] == "B"
        body = {"kind": "identify", "device_id": b.dev}
        assert c.get("/api/v1/update/status").status_code == 401
        assert c.post("/api/v1/update/jobs", json=body).status_code == 401
        assert c.post("/api/v1/update/jobs", json=body, headers={"Authorization": "Bearer " + b.viewer}).status_code == 403
        assert c.post("/api/v1/auth/login", json={"token": b.admin}).status_code == 200
        r = c.post("/api/v1/update/jobs", json=body)                 # a cookie without its CSRF token
        assert r.status_code == 403 and r.json()["error"] == "csrf"
