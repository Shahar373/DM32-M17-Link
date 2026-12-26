# SPDX-License-Identifier: MIT
"""The mandatory scenarios of S1 and S4 together (docs/fp31/UPDATE_ARCHITECTURE.md): S1's updater, S4's gateway, real HTTP, real locks.

SIMULATION. The updater's radio is the pinned flasher's simulated one, the gateway's radio is its own simulated one, and GET_INFO is answered by a function:
no simulator is both. The bench is S1's (tests/fp31_updater); the expectations are S7's. Collected only where the updater is (conftest.py).
Without the flasher (M17LINK_RF_TOOL) this fails, it does not skip."""
import io
import json
import os
import subprocess
import sys
import threading
import time
import urllib.error

import pytest
import rig

sys.path[:0] = [str(rig.ROOT / p) for p in ("updater", "tests/fp31_updater", "sdr")]
import test_s4_integration as s1  # noqa: E402
from m17link.devlock import DeviceLock, key_for  # noqa: E402
from m17link_updater import lease, service, spool  # noqa: E402
from m17link_updater.errors import UNKNOWN, UpdateError  # noqa: E402
from m17link_vgw import capabilities  # noqa: E402
from m17link_vgw.core import radio_lease  # noqa: E402

PORT, WRITE, SUM = s1.PORT, s1.WRITE, s1.SUM
CASES = {c["case"]: c for c in json.loads((rig.ROOT / "docs/fp31/examples/update_outcomes.json").read_text(encoding="utf-8"))["cases"]}


@pytest.fixture
def b(tmp_path, monkeypatch):
    assert os.environ.get("M17LINK_RF_TOOL"), "set M17LINK_RF_TOOL to the pinned flasher: a skipped mandatory scenario is not a pass"
    assert capabilities.CONTRACTS["fp31"] >= 2, "S4's lease fixes are not in this tree; no stand-in is used here"
    monkeypatch.setenv("M17LINK_RUN_DIR", str(tmp_path / "elsewhere"))
    bench = s1.Bench(tmp_path, os.environ["M17LINK_RF_TOOL"])
    yield bench
    bench.ctl.wait(90)
    bench.g.stop()
    assert not bench.ctl.busy(), "a job is still waiting for an answer that this scenario does not give"


def is_case(job, name):
    """All facts, the state, the next step and the two answers of revision 3 as in update_outcomes.json"""
    c = CASES[name]
    told = job.data()
    assert (told.get("firmware_installed"), told.get("gateway_next")) == (c["firmware_installed"], c["gateway_next"]), "contracts revision 3 (S1-12)"
    assert {k: job.facts[k] for k in c["facts"]} == c["facts"] and (job.state, job.next) == (c["state"], c["next"]), job.data()


def answers(b, change):
    """`change(path, answer or None)` sees every request of the updater to the gateway: it may raise, or return bytes to give instead."""
    client = b.ctl.engine.leases.client
    real = client.opener

    def opener(req, timeout=None):
        path = req.full_url.split("/api/v1", 1)[1]
        early = change(path, None)
        if early is not None:
            return io.BytesIO(early)
        with real(req, timeout=timeout) as r:
            body = r.read()
        return io.BytesIO(change(path, json.loads(body)) or body)
    client.opener = opener


def refuse(status):
    raise urllib.error.HTTPError("http://gateway", status, "refused", {}, io.BytesIO(b'{"error": "test", "detail": "test"}'))


def untouched(b, job, before):
    assert job.state == "ABORTED" and job.next == "none", job.data()
    assert b.w.radio.images == before and b.w.radio.sessions == 0, "the updater opened the port"
    for d in (b.locks, b.phase10):
        assert (s1.locked(d) or {}).get("owner") != "m17link-updater"


def test_i1_whole_update(b):
    seen = []
    b.w.radio.on_request = lambda op, n: seen.append(b.state()) if op == WRITE and n == 1 else None
    b.start()
    job = b.finish()
    assert seen[0]["state"] == "held" and seen[0]["owner"] == "updater" and seen[0]["held_by"]["pid"] == os.getpid()
    is_case(job, "update with a gateway")
    b.gateway_back()
    assert b.w.app_region()[:len(b.w.v2)] == b.w.v2


FAULTS = {"unreachable": lambda: (_ for _ in ()).throw(urllib.error.URLError(ConnectionRefusedError(111, "refused"))),
          "timeout": lambda: (_ for _ in ()).throw(TimeoutError("timed out")), "not JSON": lambda: b"<html>",
          **{str(n): (lambda n=n: refuse(n)) for n in (401, 403, 404, 409, 422, 500)}}


@pytest.mark.parametrize("where", ["at once", "at the release"])
@pytest.mark.parametrize("fault", FAULTS)
def test_i2_a_gateway_that_does_not_answer_well(b, fault, where):
    answers(b, lambda path, a: FAULTS[fault]() if a is None and (where == "at once" or path.endswith("/release")) else None)
    before = dict(b.w.radio.images)
    b.start()
    untouched(b, b.finish(), before)
    assert b.g.be.state == "connected" and b.state()["state"] == "gateway"


def test_i3_unconfirmed_stop(b, monkeypatch):
    monkeypatch.setattr(radio_lease, "STOP_WAIT_S", 1.5)
    b.g.mute = {s1.K.OP_TX_DISARM}
    before = dict(b.w.radio.images)
    b.start()
    job = b.finish()
    untouched(b, job, before)
    assert job.error["code"] == "stop_unconfirmed" and b.state()["state"] == "gateway"


def test_i4_locks_where_the_gateway_says(b, tmp_path):
    seen = []
    b.w.radio.on_request = lambda op, n: seen.append((s1.locked(b.locks), s1.locked(str(tmp_path / "elsewhere")), b.state()["state"])) if op == WRITE and n == 1 else None
    b.start()
    assert b.finish().state == "DONE"
    assert seen[0][0]["owner"] == "m17link-updater" and seen[0][1] is None and seen[0][2] == "held"


def test_i5_resume_by_an_administrator_during_the_write(b):
    said = []
    b.w.radio.on_request = lambda op, n: said.append(b.http("POST", "/api/v1/radio/lease/resume", json={"generation": b.state()["generation"]})) if op == WRITE and n == 2 else None
    b.start()
    job = b.finish()
    assert (said[0].status_code, said[0].json()["error"]) == (409, "port_busy")
    is_case(job, "update with a gateway")


@pytest.mark.parametrize("what", ["the generation changes", "another program has the lock"])
def test_i6_the_lease_is_lost_before_the_first_write(b, what):
    other, late = DeviceLock(b.locks, key_for(PORT), "something-else"), []
    if what == "another program has the lock":
        def change(path, a):
            if a and path.endswith("/release"):
                other.acquire(wait_s=2)
    else:
        b.w.radio.on_request = lambda op, n: late.append(1) if op == SUM else None

        def change(path, a):
            if a and path == "/radio/lease" and late:
                return json.dumps(dict(a, generation=a["generation"] + 1)).encode()
    answers(b, change)
    before = dict(b.w.radio.images)
    b.start()
    job = b.finish()
    assert job.state == "ABORTED" and not job.facts["recovery_required"] and b.w.radio.images == before, job.data()
    assert job.error["code"] in ("port_busy", "handover_lost") and job.facts["gateway"] != "restored"
    if what == "another program has the lock":
        assert b.w.radio.sessions == 0
        other.release()


def test_i7_the_gateway_restarts_during_the_write(b):
    done = []

    def restart(op, n):
        if op == WRITE and n == 2 and not done:
            b.g.stop()
            b.g = s1.GatewayProcess(b.cfg, b.port)
            time.sleep(1.5)
            done.append((b.g.be.state, b.state()["state"]))
    b.w.radio.on_request = restart
    b.start()
    job = b.finish()
    assert done == [("stopped", "held")]
    is_case(job, "update with a gateway")
    b.gateway_back()


DIES = s1.OTHER_PROCESS.replace('c.start(', '''import os
where = sys.argv[7]
if where != "after":
    op, n = (0x07, 1) if where == "before" else (0x0E, 2)
    w.radio.on_request = lambda o, i: os._exit(9) if (o, i) == (op, n) else None
c.start(''').replace('''        c.restarted(c.current_job.id, True)''', '''        os._exit(9)''')


@pytest.mark.parametrize("where,state,code", [("before", "ABORTED", "interrupted"), ("during", "UNKNOWN", "interrupted"), ("after", "UNKNOWN", "boot_unconfirmed")])
def test_i8_the_updater_is_killed(b, tmp_path, where, state, code):
    path = ":".join(str(rig.ROOT / p) for p in ("updater", "host/sdk/python", "tests/fp31_updater"))
    r = subprocess.run([sys.executable, "-c", DIES, path, os.environ["M17LINK_RF_TOOL"], b.url, b.admin, str(tmp_path / "other"), PORT, where],
                       timeout=120, capture_output=True, text=True)
    assert r.returncode == 9, r.stderr[-2000:]
    s1.until(lambda: b.state()["state"] == "returned", "the gateway sees that the holder is gone")
    b.g.stop()
    b.g = s1.GatewayProcess(b.cfg, b.port)
    b.stays_off(2.0)                                            # nobody resumes by itself, also not after a restart
    data = tmp_path / "other" / "data"
    ctl = service.Controller(str(data), tool=b.w.tool, port=PORT, port_factory=b.w.radio.port, only_label="B",
                             leases=lease.GatewayLease(lease.GatewayClient(b.url, b.admin), str(data)), post_check=b.w.answer)
    ctl.engine.recover_jobs()
    job = ctl.journal.jobs()[-1]
    assert (job["state"], job["error"]["code"]) == (state, code), job
    assert not ctl.busy() and b.state()["state"] == "returned"


@pytest.mark.parametrize("silent", ["the operator", "GET_INFO"])
def test_i9_no_confirmed_start(b, silent):
    ctl = b.controller(restart_wait_s=0.5) if silent == "the operator" else b.ctl
    if silent == "GET_INFO":
        def nothing(port):
            raise UpdateError("post_check_no_answer", "no answer", UNKNOWN, retryable=True)
        ctl.engine.post_check = nothing
    b.start(ctl=ctl)
    job = b.finish(answer=None if silent == "the operator" else True, ctl=ctl)
    is_case(job, "nobody confirmed the restart in time" if silent == "the operator" else "the operator restarted it, GET_INFO is not answered")
    assert job.error["code"] == "boot_unconfirmed"
    b.stays_off()
    b.ctl.engine.post_check = b.w.answer
    b.start("check")
    job = b.finish()
    assert (job.state, job.facts["gateway"]) == ("DONE", "restored"), job.data()
    b.gateway_back()


@pytest.mark.parametrize("case,change", [("another callsign answers", {"callsign": "OTHER1"}), ("no callsign is reported", {"callsign": None}),
                                         ("a capability bit is missing", {"capabilities": 0})])
def test_i10_the_wrong_or_an_unnamed_radio_answers(b, case, change):
    b.ctl.engine.post_check = lambda port: dict(b.w.answer(port), **change)
    man, app = s1.sim.artifact(s1.sim.fixture_app(b.w.radio.st, seed=8, base=b.w.v1, changed_sectors=2), 3)     # the store keeps one manifest for each image
    man["capabilities"] = [0, 9]
    sha = b.w.store.add(man, app)
    b.w.store.authorize(sha, b.dev, sha[-8:])
    b.start(sha=sha)
    is_case(b.finish(), case)
    b.stays_off()


def test_i11_the_gateway_is_not_back_after_a_good_installation(b, monkeypatch):
    monkeypatch.setattr(lease, "RESTORE_WAIT_S", 3.0)
    b.w.radio.on_request = lambda op, n: setattr(b.g, "mute", set(range(256))) if op == WRITE and n == 1 else None
    b.start()
    job = b.finish()
    is_case(job, "resume accepted, the radio does not connect")
    assert job.error is None and not job.facts["recovery_required"]
    s = b.ctl.status()
    assert not s["needs_recovery"] and not s["job"]["success"]
    print("SHOWN", json.dumps(s["job"], ensure_ascii=False))                # for the review of the words
    b.w.radio.on_request, writes = None, b.w.radio.sessions
    b.g.mute = set()
    s1.until(lambda: b.ctl.give_back(b.dev) == {"gateway": "restored"} and b.g.be.state == "connected", "the gateway comes back", 60)
    assert b.w.radio.sessions == writes                         # without touching the firmware again


def test_i12_a_message_queued_before_is_held(b):
    b.g.gw.disarm_tx("test")
    r = b.http("POST", "/api/v1/messages", json={"station": s1.FIELD, "text": "queued before"})
    assert r.status_code == 201, r.text
    mid = r.json()["id"]
    b.start()
    assert b.finish().state == "DONE"
    b.gateway_back()
    b.g.gw.arm_tx("test")                                        # even with TX armed again it waits for a person
    time.sleep(3)
    m = b.g.gw.messages.get(mid)
    assert m["held"] is True and m["state"] == "QUEUED", m


def test_i13_the_phase_10_folder_is_locked_all_the_time(b):
    seen = []
    b.w.radio.on_request = lambda op, n: seen.append((s1.locked(b.phase10) or {}).get("owner"))
    b.start()
    assert b.finish().state == "DONE"
    assert len(seen) > 10 and set(seen) == {"m17link-updater"}


def bad_folder(tmp_path, kind):
    """A folder that the gateway names and that this process cannot lock. The container and CI may run as root, so no mode bits."""
    if kind == "is a file":
        (tmp_path / "file").write_text("")
        return str(tmp_path / "file")
    if kind == "cannot be reached":
        (tmp_path / "file").write_text("")
        return str(tmp_path / "file" / "run")
    if kind == "is a broken link":
        (tmp_path / "link").symlink_to(tmp_path / "file" / "nowhere")
        (tmp_path / "file").write_text("")
        return str(tmp_path / "link")
    if kind == "exists but refuses files":
        return "/sys/kernel"                                    # a real folder in which nobody can make a file, root included
    return str(tmp_path / "held")


@pytest.mark.parametrize("which", ["lock_dir", "extra_lock_dirs"])
@pytest.mark.parametrize("kind", ["is a file", "cannot be reached", "is a broken link", "exists but refuses files", "is held"])
def test_i15_a_required_folder_that_cannot_be_locked(b, tmp_path, which, kind):
    """C3, rule 3: every folder that the gateway names is required. One that cannot be locked counts as held: the updater refuses
    before it opens or writes, keeps no lock, and says which folder. Not being able to look is no proof that nobody is there (S1-11)."""
    folder, other = bad_folder(tmp_path, kind), None
    if kind == "is held":
        other = DeviceLock(folder, key_for(PORT), "phase-10-gateway").acquire()
    named = (lambda a: {"lock_dir": folder}) if which == "lock_dir" else (lambda a: {"extra_lock_dirs": a["extra_lock_dirs"] + [folder]})
    answers(b, lambda path, a: json.dumps(dict(a, **named(a))).encode() if a and path.startswith("/radio/lease") else None)
    before = dict(b.w.radio.images)
    b.start()
    job = b.finish()
    untouched(b, job, before)
    assert folder in job.error["detail"], job.error             # an operator can find it
    if other:
        assert s1.locked(folder)["owner"] == "phase-10-gateway"
        other.release()


def test_i16_recovery_required_is_said_and_ends_with_a_recovery(b):
    b.w.radio.fault = (WRITE, 2, "unplugged")
    b.start()
    is_case(b.finish(), "the cable was lost while writing (simulated)")
    b.stays_off()                                               # the gateway does not take a half-written radio back
    b.w.radio.fault = None
    b.start()
    job = b.finish()
    assert (job.state, job.error["code"]) == ("ABORTED", "unresolved_job")       # no routine update over it
    b.start("recover")
    job = b.finish()
    assert (job.state, job.facts["recovery_required"], job.facts["flash"]) == ("DONE", False, "verified"), job.data()
    b.gateway_back()


LINES = ["installation", "flash", "boot", "identity", "gateway"]


@pytest.mark.parametrize("case,states,again", [
    ("all well", ["installed", "verified", "confirmed", "verified", "restored"], None),
    ("the gateway does not come back", ["installed", "verified", "confirmed", "verified", "not_restored"], False),
    ("nobody knows whether it started", ["unknown", "verified", "unconfirmed", "unknown", "not_restored"], None),
    ("the cable is lost while writing", ["unknown", "unknown", "unconfirmed", "unknown", "not_restored"], True)])
def test_i17_five_lines_for_the_operator(b, monkeypatch, case, states, again):
    """C7, revision 3: installation, read-back, start, identity and gateway are five lines, each with its own state and Hebrew text. After a
    good installation nothing on the screen invites another write; after a lost cable the way to a recovery is open."""
    ctl = b.ctl
    if "come back" in case:
        monkeypatch.setattr(lease, "RESTORE_WAIT_S", 3.0)
        b.w.radio.on_request = lambda op, n: setattr(b.g, "mute", set(range(256))) if op == WRITE and n == 1 else None
    elif "started" in case:
        ctl = b.controller(restart_wait_s=0.5)
    elif "lost" in case:
        b.w.radio.fault = (WRITE, 2, "unplugged")
    b.start(ctl=ctl)
    b.finish(answer=None if "started" in case else True, ctl=ctl)
    s = ctl.status()
    job = s["job"]
    assert [x["key"] for x in job["lines"]] == LINES
    assert [x["state"] for x in job["lines"]] == states
    assert all(x["label_he"].strip() and x["text_he"].strip() for x in job["lines"]) and len({x["label_he"] for x in job["lines"]}) == 5
    assert bool(job["success_he"]) == (case == "all well") and job["firmware_installed"] == (states[0] == "installed")
    if again is not None:
        assert (s["offer_recovery"], s["needs_recovery"]) == (again, again)
    if case == "the gateway does not come back":
        assert job["installed_he"] and "לצרוב שוב" in job["gateway_next_he"] and s["can_give_back"]
    if "started" in case:
        assert s["can_check"] and not s["can_give_back"]


def test_i14_the_router(b, tmp_path, monkeypatch):
    server = spool.Server(str(tmp_path / "spool"), b.ctl)
    server.step()
    monkeypatch.setenv("M17LINK_UPDATER_SPOOL", str(tmp_path / "spool"))
    mods = {m["name"]: m for m in b.http("GET", "/api/v1/features").json()["modules"]}
    assert mods["update"]["available"] and not mods["update"]["problem"]
    body = {"kind": "identify", "device_id": b.dev}
    with s1.httpx.Client(base_url=b.url, trust_env=False) as c:
        assert c.post("/api/v1/update/jobs", json=body).status_code == 401
        assert c.post("/api/v1/update/jobs", json=body, headers={"Authorization": "Bearer " + b.viewer}).status_code == 403
        assert c.post("/api/v1/auth/login", json={"token": b.admin}).status_code == 200
        r = c.post("/api/v1/update/jobs", json=body)
        assert (r.status_code, r.json()["error"]) == (403, "csrf")
    said, real = [], b.g.gw.log
    monkeypatch.setattr(b.g.gw, "log", lambda level, source, text, *a, **k: (said.append((source, text)), real(level, source, text, *a, **k))[1])
    end = threading.Event()                                      # the updater's service, as it runs beside the gateway

    def serve():
        while not end.wait(0.05):
            server.step()
    t = threading.Thread(target=serve, daemon=True)
    t.start()
    try:
        for off, state in ((False, "ABORTED"), (True, "DONE")):    # "not off": nothing is opened. Without an answer the job waits (S8-41)
            assert b.http("POST", "/api/v1/update/jobs", json=body, timeout=30).status_code in (200, 201, 202)
            s1.until(lambda: b.ctl.current_job and b.ctl.current_job.user_action == "radio_off", "the question whether the radio is off", 30)
            assert b.http("POST", f"/api/v1/update/jobs/{b.ctl.current_job.id}/radio-off", json={"ok": off}, timeout=30).status_code == 200
            b.ctl.thread.join(60)
            assert not b.ctl.busy() and b.ctl.current_job.state == state, b.ctl.current_job.error
    finally:
        end.set()
        t.join(10)
    assert any(source == "audit" and "update: asked for identify" in text for source, text in said), said
