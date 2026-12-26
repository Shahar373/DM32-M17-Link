# SPDX-License-Identifier: MIT
"""What the journal and the engine keep when the clock, the disk, a file or another computer is against them
(S8-42, 43, 44, 45, 50). SIMULATION."""
import errno
import time

import pytest

from m17link import devlock
from m17link_updater import journal, layout, library, sim, texts_he
from test_controller import controller, finish
from world import World

WRITE = 0x0E


@pytest.fixture
def w(tmp_path, rf_root):
    return World(tmp_path, rf_root)


def interrupted(w, **kw):
    w.radio.fault = (WRITE, 2, "power")
    job = w.run(**kw)
    w.radio.fault = None
    assert job.state == "UNKNOWN"
    return job


def whole(w, image):
    return image in (layout.pad_app(w.v1), layout.pad_app(w.v2))


def test_a_clock_set_back_hides_nothing(w, monkeypatch):
    assert w.run().state == "DONE"
    real = time.time

    class Behind:
        def __getattr__(self, name):
            return getattr(time, name)

        def time(self):
            return real() - 3600

        def time_ns(self):
            return int(self.time() * 1e9)
    monkeypatch.setattr(journal, "time", Behind())
    half = interrupted(w, sha="v1")
    dev = w.record["device_id"]
    assert w.journal.unresolved(dev)["job_id"] == half.id and w.journal.any_unresolved()
    s = controller(w).status()
    assert s["needs_recovery"] and s["job"]["job_id"] == half.id
    assert w.run(sha="v1").error["code"] == "unresolved_job"


@pytest.mark.parametrize("damage", ["zeros", "empty", "cut inside"])
def test_a_damaged_journal_is_an_open_installation(w, damage):
    job = interrupted(w)
    path = w.data / "jobs" / f"{job.id}.jsonl"
    good = path.read_bytes()
    if damage == "zeros":
        path.write_bytes(b"\0" * len(good))
    elif damage == "empty":
        path.write_bytes(b"")
    else:
        rows = good.split(b"\n")
        i = next(k for k, r in enumerate(rows) if b'"WRITING"' in r)
        path.write_bytes(b"\n".join(rows[:i]) + b"\n" + b"\0" * sum(map(len, rows[i:])))
    dev = w.record["device_id"]
    for _ in range(2):                                  # also after another start of the program
        s = controller(w).status()
        assert s["needs_recovery"] and w.journal.unresolved(dev) and s["offer_recovery"]
        if s["job"]:
            assert s["job"]["recovery"] == "recover"
        else:                                           # nothing in the file can be read at all
            assert s["needs_recovery_he"] == texts_he.JOURNAL_LOST
    assert w.run(sha="v1").error["code"] == "unresolved_job"
    back = w.run("recover", "v2")
    assert back.state == "DONE", back.error
    assert not w.journal.unresolved(dev) and not w.journal.any_unresolved() and w.run(sha="v1").state == "DONE"


def test_a_line_cut_by_a_power_failure_does_not_swallow_the_next(w):
    w.radio.fault = (WRITE, 2, "power")
    job = w.run()
    path = w.data / "jobs" / f"{job.id}.jsonl"
    path.write_bytes(path.read_bytes() + b'{"seq": 1, "ts": 17, "type": "upd')
    w.journal.append(job.id, "update.gateway", {"state": job.state})
    assert w.journal.events(job.id)[-1]["type"] == "update.gateway"


@pytest.mark.parametrize("at", ["WAIT_POWER", "WRITING", "VERIFYING", "DONE"])
def test_a_full_disk_gives_the_port_back_and_claims_nothing(w, at):
    c, dev = controller(w), w.record["device_id"]
    real, full = c.journal.append, []

    def append(job_id, type_, data):
        if data["state"] == at:
            full.append(1)
        if full:
            raise OSError(errno.ENOSPC, "No space left on device")
        return real(job_id, type_, data)
    c.journal.append = append
    c.start("update", dev, w.sha2, w.sha2[-8:])
    job = finish(c)
    assert job["state"] != "DONE" and not job["success_he"] and not job["running"], job
    assert devlock.holder(devlock.lock_path(str(w.tmp / "run"), devlock.key_for("COM4"))) is None
    c.journal.append = real
    wrote = w.radio.counts.get(WRITE)
    c.start("recover" if wrote else "update", dev, w.sha2, w.sha2[-8:])
    assert finish(c)["state"] == "DONE", c.status()["job"]


def test_no_room_no_port(w, monkeypatch):
    from m17link_updater import engine
    monkeypatch.setattr(engine, "MIN_FREE", 1 << 62)
    job = w.run()
    assert (job.state, job.error["code"], w.radio.sessions) == ("ABORTED", "disk_full", 0)


def unknown_app(w):
    other = sim.fixture_app(w.radio.st, seed=77, size=50000)
    pm = w.radio.images["progmem"]
    w.radio.images["progmem"] = pm[:layout.APP_BASE] + layout.pad_app(other) + pm[layout.CODEC_SLOT:]
    return layout.pad_app(other)


def test_a_program_this_computer_does_not_know_is_said_and_is_not_the_way_back(w):
    c, dev = controller(w), w.record["device_id"]
    c.start("update", dev, w.sha1, w.sha1[-8:])
    assert finish(c)["warning_he"] is None                              # the radio holds a version from the store
    c.start("update", dev, w.sha2, w.sha2[-8:])
    assert finish(c)["warning_he"] is None
    before = w.registry.get(dev)["previous_app"]["sha256"]
    other = unknown_app(w)                                              # another computer was here
    c.start("update", dev, w.sha2, w.sha2[-8:])
    assert finish(c)["warning_he"] == texts_he.UNKNOWN_PROGRAM
    record = w.registry.get(dev)
    assert record["previous_app"]["sha256"] == before
    assert library.read(str(w.data), record, layout.sha256(other)) == other      # kept all the same


def test_a_backup_is_read_back_before_it_is_announced(w):
    other = unknown_app(w)
    path = w.data / "images" / w.record["device_id"] / (layout.sha256(other) + ".app-region.bin")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\0" * 100)
    job = w.run()
    assert job.state == "DONE" and path.read_bytes() == other
    assert w.run("recover", "before").state == "DONE"
