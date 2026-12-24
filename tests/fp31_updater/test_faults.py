# SPDX-License-Identifier: MIT
"""Cable removal, power loss, partial writes, failed read-back, crash and restart at every stage (SIMULATION). The rule
under test: before writing, the radio is unchanged and the job is ABORTED; after it, the job is never DONE, nothing is
retried, and 'recover' brings the radio to a verified application."""
import pytest

from m17link_updater import sim, layout
from m17link_updater.errors import UpdateError
from world import World

SPI, CRC, READ, WRITE = 0x05, 0x07, 0x09, 0x0E


@pytest.fixture
def w(tmp_path, rf_root):
    return World(tmp_path, rf_root)


def requests_of_a_clean_run(tmp_path, rf_root):
    ref = World(tmp_path / "ref", rf_root)
    seen = []
    ref.radio.on_request = lambda op, n: seen.append((op, n, ref.engine.jobs and next(iter(ref.engine.jobs.values())).state))
    assert ref.run().state == "DONE"
    return seen


def first_and_last(seen, op, state):
    ns = [n for o, n, s in seen if o == op and s == state]
    assert ns, (op, state)
    return sorted({ns[0], ns[-1]})


BEFORE_WRITE = [(SPI, "WAIT_POWER"), (READ, "WAIT_POWER"), (CRC, "WAIT_POWER"), (CRC, "BACKED_UP")]
AFTER_WRITE = [(WRITE, "WRITING"), (READ, "VERIFYING")]


@pytest.mark.parametrize("mode", ["unplugged", "silent", "power"])
@pytest.mark.parametrize("op,state", BEFORE_WRITE)
def test_loss_before_writing_leaves_the_radio_unchanged(tmp_path, rf_root, mode, op, state):
    seen = requests_of_a_clean_run(tmp_path, rf_root)
    w = World(tmp_path / "w", rf_root)
    for n in first_and_last(seen, op, state):
        before = dict(w.radio.images)
        w.radio.fault = (op, n, mode)
        job = w.run()
        assert (job.state, job.error["outcome"]) == ("ABORTED", "not_started"), job.error
        assert w.radio.images == before
    w.radio.fault = None
    assert w.run().state == "DONE"


@pytest.mark.parametrize("mode", ["unplugged", "silent", "power", "torn"])
@pytest.mark.parametrize("op,state", AFTER_WRITE)
def test_loss_after_writing_started_is_never_success_and_recovers(tmp_path, rf_root, mode, op, state):
    seen = requests_of_a_clean_run(tmp_path, rf_root)
    for i, n in enumerate(first_and_last(seen, op, state)):
        w = World(tmp_path / f"w{i}", rf_root)
        w.radio.fault = (op, n, mode)
        job = w.run()
        assert job.state in ("UNKNOWN", "FAILED"), (job.state, job.error)
        assert not job.verified and job.result.get("post_check") is None
        w.radio.fault = None
        blocked = w.run()
        assert blocked.error["code"] == "unresolved_job"
        back = w.run("recover", sha="v2" if i else "v1")
        assert back.state == "DONE", back.error
        assert w.app_region() == layout.pad_app(w.v2 if i else w.v1)
        assert w.radio.images["progmem"][:layout.APP_BASE] == w.radio.boot
        assert w.radio.images["progmem"][layout.CODEC_SLOT:] == w.radio.slot
        assert w.run().state == "DONE"                              # and routine updates are open again


def test_loss_while_the_tool_compares_before_and_after_writing(tmp_path, rf_root):
    """Inside the tool's write: its CRC comparison before the first erase (nothing written) and its verify after the last."""
    seen = requests_of_a_clean_run(tmp_path, rf_root)
    first, last = first_and_last(seen, CRC, "WRITING")
    a = World(tmp_path / "a", rf_root)
    before = dict(a.radio.images)
    a.radio.fault = (CRC, first, "power")
    job = a.run()
    assert (job.state, job.error["outcome"]) == ("ABORTED", "not_started") and a.radio.images == before
    b = World(tmp_path / "b", rf_root)
    b.radio.fault = (CRC, last, "power")
    job = b.run()
    assert (job.state, job.error["outcome"]) == ("UNKNOWN", "unknown") and not job.verified


def test_partial_write_that_the_radio_reports(w):
    w.radio.bad_write = 3                       # three reads back wrong in a row: the tool gives up on that sector
    job = w.run()
    assert (job.state, job.error["outcome"]) == ("UNKNOWN", "unknown"), job.error
    assert w.run("recover").state == "DONE" and w.app_region() == layout.pad_app(w.v2)


def test_failed_readback(w):
    def corrupt(op, n):
        job = list(w.engine.jobs.values())[-1]
        if op == READ and job.state == "VERIFYING" and not corrupted:
            pm = w.radio.images["progmem"]
            w.radio.images["progmem"] = pm[:0x20000] + b"\0" * 16 + pm[0x20010:]
            corrupted.append(1)
    corrupted = []
    w.radio.on_request = corrupt
    job = w.run()
    assert (job.state, job.error["code"], job.error["outcome"]) == ("FAILED", "readback_mismatch", "failed")
    assert not job.verified and w.store.installed_versions(w.record["device_id"]) == []


def test_radio_never_answers(w):
    w.radio.never_answers = True
    job = w.run()
    assert (job.state, job.error["code"]) == ("ABORTED", "radio_no_answer"), job.error


def test_cancel_before_writing(w):
    def cancel(op, n):
        if op == CRC and n == 1:
            w.engine.cancel(list(w.engine.jobs)[-1])
    w.radio.on_request = cancel
    before = dict(w.radio.images)
    job = w.run()
    assert (job.state, job.error["code"]) == ("ABORTED", "cancelled") and w.radio.images == before


def test_cancel_while_writing_is_refused_and_the_write_finishes(w):
    refused = []

    def cancel(op, n):
        if op == WRITE and n == 2:
            with pytest.raises(UpdateError, match="cancel_refused_writing"):
                w.engine.cancel(list(w.engine.jobs)[-1])
            refused.append(1)
    w.radio.on_request = cancel
    assert w.run().state == "DONE" and refused


class Crash(BaseException):
    """the process dies: nothing after this line of the engine runs its handlers"""


@pytest.mark.parametrize("at,state,recorded", [("WAIT_POWER", "ABORTED", False), ("BACKED_UP", "ABORTED", False),
                                              ("WRITING", "UNKNOWN", True), ("VERIFYING", "UNKNOWN", True),
                                              ("WAIT_RESTART", "UNKNOWN", True)])
def test_process_crash_and_restart(w, at, state, recorded):
    job = w.engine.create("update", w.record["device_id"], "COM4", w.sha2)
    real = w.engine._emit

    def emit(j, type_, journal=True):
        real(j, type_, journal)
        if j.state == at:
            raise Crash()
    w.engine._emit = emit
    w.engine._fail = lambda *a: (_ for _ in ()).throw(Crash())
    with pytest.raises(Crash):
        w.engine.run(job)
    fresh = w.new_engine()                      # the service restarts
    assert fresh.recover_jobs() == [job.id]
    s = w.journal.summary(job.id)
    assert s["state"] == state and s["error"]["code"] == ("boot_unconfirmed" if at == "WAIT_RESTART" else "interrupted")
    assert bool(w.journal.unresolved(w.record["device_id"])) == recorded
    assert fresh.recover_jobs() == []
    assert not fresh.jobs                       # nothing is queued or resumed


def test_torn_journal_line_is_ignored(w):
    job = w.run()
    with open(w.data / "jobs" / f"{job.id}.jsonl", "ab") as f:
        f.write(b'{"seq": 1, "ts"')
    assert w.journal.summary(job.id)["state"] == "DONE"


def test_recovery_of_an_interrupted_job_does_not_need_the_application(w):
    pm = w.radio.images["progmem"]
    w.radio.images["progmem"] = pm[:layout.APP_BASE] + b"\xff" * 8192 + pm[layout.APP_BASE + 8192:]
    job = w.run("recover")
    assert job.state == "DONE" and w.app_region() == layout.pad_app(w.v2)


def info(**kw):
    out = {"capabilities": 0, "callsign": "SHAHARG1", "firmware": "x", "profile": "y"}
    out.update(kw)
    return out


def test_post_restart_check(tmp_path, rf_root):
    w = World(tmp_path, rf_root, post_check=lambda port: info(callsign="SHAHAR-1"))
    job = w.run()
    assert (job.state, job.error["code"], job.next) == ("FAILED", "post_check_failed", "operator") and job.verified
    assert w.journal.unresolved(w.record["device_id"])["job_id"] == job.id         # nothing else starts over this


def test_post_restart_check_passes_and_says_what_was_checked(tmp_path, rf_root):
    w = World(tmp_path, rf_root)
    job = w.run()
    assert job.state == "DONE" and w.asked and job.facts == {
        "flash": "verified", "boot": "confirmed", "identity": "verified", "boot_evidence": "get_info",
        "gateway": "not_applicable", "recovery_required": False}


def test_a_radio_that_does_not_start_is_never_done_and_can_go_back(tmp_path, rf_root):
    w = World(tmp_path, rf_root, restart="no")
    job = w.run()
    assert (job.state, job.error["code"], job.error["outcome"]) == ("FAILED", "radio_did_not_start", "failed") and job.verified
    assert job.facts["recovery_required"] and w.sha2 not in w.store.installed_versions(w.record["device_id"])
    w.engine = w.new_engine("yes")
    assert w.run().error["code"] == "unresolved_job"
    assert w.run("recover", sha="v1").state == "DONE"


def test_no_answer_about_the_restart_is_never_success(tmp_path, rf_root):
    w = World(tmp_path, rf_root, restart=None)
    job = w.run()
    assert (job.state, job.error["code"], job.error["outcome"]) == ("UNKNOWN", "boot_unconfirmed", "unknown")
    assert job.verified and (job.facts["boot"], job.facts["identity"], job.next) == ("unconfirmed", "unknown", "check")
    rec = w.registry.get(w.record["device_id"])
    assert rec["library"]["installed"]["artifact"] == w.sha2 and rec["library"]["confirmed"] is None
    assert w.sha2 not in w.store.installed_versions(rec["device_id"])
    assert w.journal.unresolved(rec["device_id"])["job_id"] == job.id


@pytest.mark.parametrize("answer,identity,state,code", [
    (info(profile="other"), "mismatch", "FAILED", "post_check_failed"),
    (info(callsign="SHAHAR-1"), "mismatch", "FAILED", "post_check_failed"),
    (info(callsign=None, profile="m17link"), "unknown", "UNKNOWN", "identity_unconfirmed"),
    (None, "unknown", "UNKNOWN", "boot_unconfirmed")])
def test_get_info_that_contradicts_or_stays_silent(tmp_path, rf_root, answer, identity, state, code):
    def check(port):
        if answer is None:
            raise UpdateError("post_check_no_answer", "silent (radio left in the boot loader)", "unknown")
        return dict({"profile": "m17link"}, **answer) if answer["profile"] == "y" else answer
    w = World(tmp_path, rf_root, post_check=check)
    man, app = sim.artifact(sim.fixture_app(w.radio.st, seed=8, base=w.v1, changed_sectors=2), 3)
    man["expected_info"] = {"profile": "m17link"}
    sha = w.store.add(man, app)
    w.store.authorize(sha, w.record["device_id"], sha[-8:])
    job = w.run(sha=sha)
    assert (job.state, job.facts["identity"], job.error["code"]) == (state, identity, code)
    assert w.registry.get(w.record["device_id"])["library"]["confirmed"] is None


def test_a_recovery_to_a_saved_image_still_asks_the_radio(tmp_path, rf_root):
    w = World(tmp_path, rf_root)
    assert w.run().state == "DONE"
    w.asked.clear()
    assert w.run("recover", sha=None).state == "DONE" and w.asked          # no package, the operator's yes is not enough


def test_an_image_without_a_host_interface_takes_the_operators_word(tmp_path, rf_root):
    def check(port):
        raise AssertionError("not asked")
    w = World(tmp_path, rf_root, post_check=check)
    man, app = sim.artifact(sim.fixture_app(w.radio.st, seed=8, base=w.v1, changed_sectors=2), 3)
    man["get_info"] = False
    sha = w.store.add(man, app)
    w.store.authorize(sha, w.record["device_id"], sha[-8:])
    job = w.run(sha=sha)
    assert job.state == "DONE" and (job.facts["identity"], job.facts["boot_evidence"]) == ("not_applicable", "operator")
