# SPDX-License-Identifier: MIT
"""A program nobody here knows is never the way back (S8-44), and what S8-58 and S8-59 ask. SIMULATION."""
import shutil

import pytest

from m17link_updater import device, journal, layout, store, texts_he
from test_controller import controller, finish
from world import World

WRITE = 0x0E


@pytest.fixture
def w(tmp_path, rf_root):
    return World(tmp_path, rf_root)


def interrupted_on_one_computer(w, tmp_path):
    """A write is cut on the PC; then a Pi that has never updated this radio takes over. -> the half-written image"""
    pi = tmp_path / "pi"
    shutil.copytree(w.data, pi)
    w.radio.fault = (WRITE, 2, "power")
    assert w.run().state == "UNKNOWN"
    w.radio.fault = None
    w.data = pi
    w.store, w.registry, w.journal = store.Store(pi), device.Registry(pi), journal.Journal(pi)
    w.engine = w.new_engine()
    return layout.sha256(bytes(w.app_region()))


def test_the_second_computer_does_not_go_back_to_the_half_written_program(w, tmp_path):
    half = interrupted_on_one_computer(w, tmp_path)
    c, dev = controller(w), w.record["device_id"]
    c.start("update", dev, w.sha1, w.sha1[-8:])
    job = finish(c)
    assert job["state"] == "DONE" and job["warning_he"] == texts_he.UNKNOWN_PROGRAM
    assert (w.registry.get(dev).get("previous_app") or {}).get("sha256") != half
    assert c.status()["device"]["before_confirm"] is None
    back = w.run("recover", "before")
    assert (back.state, back.error["code"]) == ("ABORTED", "no_recovery_image")
    # the file itself is kept
    assert (w.data / "images" / dev / (half + ".app-region.bin")).is_file()


def test_when_the_second_write_is_cut_too_recovery_is_with_a_chosen_package(w, tmp_path):
    half = interrupted_on_one_computer(w, tmp_path)
    c, dev = controller(w), w.record["device_id"]
    w.radio.fault = (WRITE, 2, "power")
    c.start("update", dev, w.sha1, w.sha1[-8:])
    finish(c)
    w.radio.fault = None
    s = c.status()
    assert s["needs_recovery"] and s["device"]["recovery_confirm"] is None and s["device"]["before_confirm"] is None
    assert s["no_way_back_he"] == texts_he.NO_WAY_BACK
    plain = w.run("recover", None)
    assert (plain.state, plain.error["code"]) == ("ABORTED", "no_recovery_image")
    assert layout.sha256(bytes(w.app_region())) != half
    c.start("recover", dev, w.sha1, w.sha1[-8:])
    assert finish(c)["state"] == "DONE"


def test_only_a_version_seen_to_work_is_called_the_last_that_worked(w):
    c, dev = controller(w), w.record["device_id"]
    c.start("update", dev, w.sha1, w.sha1[-8:])
    finish(c, works=False)                              # written, never started
    s = c.status()
    assert s["device"]["recovery_confirm"] is None


def test_a_good_check_answers_for_the_damaged_file_its_recovery_covered(w):
    w.radio.fault = (WRITE, 2, "power")
    job = w.run()
    w.radio.fault = None
    (w.data / "jobs" / f"{job.id}.jsonl").write_bytes(b"")
    w.engine = w.new_engine(restart=None)
    w.engine.restart_wait_s = 0.1
    assert w.run("recover", "v2").state == "UNKNOWN"
    assert w.new_engine().journal.unresolved(w.record["device_id"])
    w.engine = w.new_engine()
    assert w.run("check").state == "DONE"
    assert not w.journal.unresolved(w.record["device_id"]) and not w.journal.any_unresolved()


def test_the_cable_is_confirmed_again_after_the_wait_for_off(w):
    real = w.leases.acquire

    def acquire(*a, **kw):
        lease = real(*a, **kw)

        def lost():
            raise RuntimeError("the cable is not ours any more")
        lease.confirm = lost
        return lease
    w.leases.acquire = acquire
    opened = []
    port = w.engine.port_factory
    w.engine.port_factory = lambda p: (opened.append(p), port(p))[1]
    assert w.run().state == "ABORTED" and not opened


def test_a_backup_that_does_not_read_back_is_not_announced(w, monkeypatch):
    real = layout.write_atomic
    monkeypatch.setattr(layout, "write_atomic",
                        lambda p, data: real(p, data[:-1] if p.endswith(".app-region.bin") else data))
    monkeypatch.setattr(w.engine, "current_version", lambda crcs: None)
    job = w.run()
    assert (job.state, job.error["code"]) == ("ABORTED", "integrity_mismatch") and "BACKED_UP" not in w.states()
    assert not w.radio.counts.get(WRITE)


def test_one_radios_write_does_not_answer_for_anothers_damaged_file(tmp_path):
    j = journal.Journal(str(tmp_path))
    (tmp_path / "jobs" / "lost.jsonl").parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / "jobs" / "lost.jsonl").write_bytes(b"")
    j.append("a", "update.state", {"state": "DONE", "kind": "update", "device_id": "A", "settles_damaged": ["lost"]})
    j.append("b", "update.state", {"state": "DONE", "kind": "identify", "device_id": "B"})
    assert j.unresolved("A") is None
    j2 = journal.Journal(str(tmp_path))
    assert j2.any_unresolved() is None
    assert j2.unresolved("B")["job_id"] == "lost"
