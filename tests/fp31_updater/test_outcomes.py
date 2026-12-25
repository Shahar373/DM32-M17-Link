# SPDX-License-Identifier: MIT
"""Every row of the coordinator's docs/fp31/examples/update_outcomes.json, produced by the updater itself: a job is run
into that situation and its final facts, state, next step, automatic resume and success are compared. The gateway here is
the model of test_lease (the real one is in test_s4_integration.py). SIMULATION."""
import json
import pathlib

import pytest

from m17link_updater import facts, lease, sim
from m17link_updater.errors import UpdateError
from test_lease import PORT, Model, lost
from world import World

CASES = json.loads((pathlib.Path(__file__).resolve().parents[2] / "docs/fp31/examples/update_outcomes.json")
                   .read_text(encoding="utf-8"))["cases"]
WRITE, READ = 0x0E, None


def answer(**kw):
    return dict({"capabilities": (1 << 64) - 1, "callsign": "SHAHARG1", "firmware": "sim", "profile": "sim"}, **kw)


class Scene:
    def __init__(self, tmp, rf_root, monkeypatch, managed=True, restart="yes", post_check=None):
        monkeypatch.setattr(lease, "CONFIRM_S", 0.05)
        monkeypatch.setattr(lease, "RESTORE_WAIT_S", 0.05)
        self.w = World(tmp, rf_root, restart=restart, post_check=post_check)
        self.m = Model(tmp / "locks")
        if managed:
            self.w.leases = lease.GatewayLease(self.m, str(tmp / "data"), sleep=lambda s: None)
        self.w.engine = self.w.new_engine(restart, post_check)
        self.resumed = []
        real = self.m.resume
        self.m.resume = lambda g: self.resumed.append(g) or real(g)

    def run(self, kind="update", sha="v2", on=None):
        sha = {"v1": self.w.sha1, "v2": self.w.sha2}.get(sha, sha)
        job = self.w.engine.create(kind, self.w.record["device_id"], PORT, sha if kind == "update" else None)
        if on:
            self.w.radio.on_request = lambda op, n: on(job, op, n)
        self.w.engine.run(job)
        return job


def silent(port):
    raise UpdateError("post_check_no_answer", "silent", "unknown")


def scenario(case, tmp, rf_root, mp):
    s = lambda **kw: Scene(tmp, rf_root, mp, **kw)                          # noqa: E731
    if case == "cancelled while waiting for power":
        x = s()
        x.w.radio.fault = None
        x.w.engine.emit_cb = lambda t, d: d["state"] == "WAIT_POWER" and x.w.engine.jobs[d["job_id"]].cancel_flag.set()
        return x, x.run()
    if case == "the gateway cannot be reached before the hand-over":
        x = s()
        x.m.faults["contract"] = [("before", lost())]
        return x, x.run()
    if case == "the read-back differs":
        x = s()

        def damage(job, op, n):
            if job.state == "VERIFYING":
                pm = bytearray(x.w.radio.images["progmem"])
                pm[0xC000 + 5000] ^= 0xFF
                x.w.radio.images["progmem"] = bytes(pm)
                x.w.radio.on_request = None
        return x, x.run(on=damage)
    if case == "the cable was lost while writing (simulated)":
        x = s()
        x.w.radio.fault = (WRITE, 2, "unplugged")
        return x, x.run()
    if case == "the operator says that the radio did not start":
        x = s(restart="no")
        return x, x.run()
    if case == "nobody confirmed the restart in time":
        x = s(restart=None)
        return x, x.run()
    if case == "the operator restarted it, GET_INFO is not answered":
        x = s(post_check=silent)
        return x, x.run()
    if case == "the updater was killed after the read-back":
        x = s(restart=None)

        class Killed(BaseException):
            pass
        real = x.w.engine._emit

        def emit(job, type_, journal=True):
            real(job, type_, journal)
            if job.state == "WAIT_RESTART":
                raise Killed()
        x.w.engine._emit = emit
        job = x.w.engine.create("update", x.w.record["device_id"], PORT, x.w.sha2)
        with pytest.raises(Killed):
            x.w.engine.run(job)
        assert x.w.new_engine().recover_jobs() == [job.id]
        row = x.w.journal.summary(job.id)
        job.state, job.facts, job.next = row["state"], row["facts"], row["next"]
        return x, job
    if case in ("a capability bit is missing", "another callsign answers", "no callsign is reported"):
        said = {"a capability bit is missing": answer(capabilities=0), "another callsign answers": answer(callsign="SHAHAR-1"),
                "no callsign is reported": answer(callsign=None)}[case]
        x = s(post_check=lambda port: said)
        man, app = sim.artifact(sim.fixture_app(x.w.radio.st, seed=8, base=x.w.v1, changed_sectors=2), 3)
        man["capabilities"] = [1]
        sha = x.w.store.add(man, app)
        x.w.store.authorize(sha, x.w.record["device_id"], sha[-8:])
        return x, x.run(sha=sha)
    if case == "update with a gateway":
        x = s()
        return x, x.run()
    if case == "update without a gateway":
        x = s(managed=False)
        return x, x.run()
    if case == "resume accepted, the radio does not connect":
        x = s()
        x.m.radio_now = ("reconnecting", False)
        return x, x.run()
    if case == "the gateway went away during the write":
        x = s()

        def gone(job, op, n):
            if op == WRITE and n == 1:
                x.m.faults = {k: [("before", lost())] * 10**6 for k in ("state", "resume", "radio")}
        return x, x.run(on=gone)
    if case == "stock restored, the operator says that it started":
        x = s()
        x.w.registry.import_kit(x.w.radio.kit_folder(str(tmp / "kit2"), stock=True), "B", codec_valid=x.w.tool.codec_slot_valid)
        return x, x.run("restore_stock")
    raise AssertionError(f"no scenario for the new case {case!r}")


@pytest.mark.parametrize("case", CASES, ids=[c["case"] for c in CASES])
def test_the_updater_produces_this_outcome(case, tmp_path, rf_root, monkeypatch):
    x, job = scenario(case["case"], tmp_path, rf_root, monkeypatch)
    assert job.facts == case["facts"], job.error
    assert (job.state, job.next) == (case["state"], case["next"])
    said = facts.answers(job.state, job.facts)
    assert said == {k: case[k] for k in ("success", "firmware_installed", "gateway_next")}
    if case["facts"]["gateway"] != "not_applicable" and case["case"] != "the gateway cannot be reached before the hand-over":
        # "the gateway went away" asks for the resume, which is all an automatic resume can do
        assert bool(x.resumed) == case["auto_resume"]
