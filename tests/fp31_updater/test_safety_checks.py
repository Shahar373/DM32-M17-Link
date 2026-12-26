# SPDX-License-Identifier: MIT
"""One test for each safety check that could be removed without another test noticing (S8-46). SIMULATION."""
import os
import shutil

import pytest

from m17link_updater import journal, layout, library, store, tool
from m17link_updater.errors import UpdateError
from world import World


@pytest.fixture
def w(tmp_path, rf_root):
    return World(tmp_path, rf_root)


def changed_while_verifying(w, at):
    """A byte of the program flash is not what it was, outside what the job writes."""
    real = w.engine._emit

    def emit(job, type_, journal=True):
        real(job, type_, journal)
        if job.state == "VERIFYING":
            pm = w.radio.images["progmem"]
            w.radio.images["progmem"] = pm[:at] + bytes([pm[at] ^ 1]) + pm[at + 1:]
    w.engine._emit = emit


@pytest.mark.parametrize("at,part", [(100, "bootloader"), (layout.CODEC_SLOT + 100, "codec slot")])
def test_the_read_back_compares_what_must_not_have_changed(w, at, part):
    changed_while_verifying(w, at)
    job = w.run()
    assert (job.state, job.error["code"], job.facts["flash"]) == ("FAILED", "readback_mismatch", "mismatch")
    assert part in job.error["detail"]


def test_a_cancel_that_arrives_just_before_the_first_write_stops_it(w):
    real = w.leases.acquire

    def acquire(*a, **kw):
        lease = real(*a, **kw)
        confirm = lease.confirm

        def cancel_then_confirm():
            confirm()
            job = next(iter(w.engine.jobs.values()))
            if job.state == "BACKED_UP":
                job.cancel_flag.set()
        lease.confirm = cancel_then_confirm
        return lease
    w.leases.acquire = acquire
    job = w.run()
    assert (job.state, job.error["code"]) == ("ABORTED", "cancelled") and not w.radio.counts.get(0x0E)


def test_the_data_format_of_the_radios_record_is_compared_before_the_port(w):
    record = w.registry.get(w.record["device_id"])
    record["data_format"] = "another"
    w.registry.save(record)
    job = w.run()
    assert (job.state, job.error["code"], w.radio.sessions) == ("ABORTED", "data_format_change", 0)


def test_a_changed_stock_image_is_not_written(w, tmp_path):
    shutil.rmtree(tmp_path / "kit")
    w.registry.import_kit(w.radio.kit_folder(str(tmp_path / "kit"), stock=True), "B", codec_valid=w.tool.codec_slot_valid)
    record = w.registry.get(w.record["device_id"])
    path = w.registry.stock_path(record)
    with open(path, "r+b") as f:
        f.seek(100)
        byte = f.read(1)
        f.seek(100)
        f.write(bytes([byte[0] ^ 1]))
    job = w.run("restore_stock")
    assert (job.state, job.error["code"], w.radio.sessions) == ("ABORTED", "integrity_mismatch", 0)


def test_a_check_does_not_settle_a_flash_that_was_not_verified(w):
    w.radio.fault = (0x0E, 2, "power")
    assert w.run().state == "UNKNOWN"
    w.radio.fault = None
    job = w.run("check")
    assert (job.state, job.error["code"]) == ("ABORTED", "recovery_required")


def test_a_recovery_image_for_another_board_is_refused(w, monkeypatch):
    assert w.run().state == "DONE"
    monkeypatch.setattr(w.tool.modules()[0], "image_board_check", lambda image, board: "made for another board")
    before = dict(w.radio.images)
    job = w.run("recover", "before")
    assert (job.state, job.error["code"]) == ("ABORTED", "incompatible") and w.radio.images == before


def test_a_saved_image_that_changed_is_not_written_back(w):
    assert w.run().state == "DONE"
    record = w.registry.get(w.record["device_id"])
    path = library._path(str(w.data), record, record["previous_app"]["sha256"])
    with open(path, "r+b") as f:
        f.write(b"\0")
    job = w.run("recover", "before")
    assert (job.state, job.error["code"]) == ("ABORTED", "integrity_mismatch")


@pytest.mark.parametrize("what", ["journal", "approval"])
def test_the_record_is_on_the_disk_when_it_is_called_written(tmp_path, monkeypatch, what):
    """At the moment of fsync the line is already in the file: flushed, and then made durable."""
    sizes, real = [], os.fsync
    monkeypatch.setattr(os, "fsync", lambda fd: (sizes.append(os.fstat(fd).st_size), real(fd))[1])
    if what == "journal":
        journal.Journal(str(tmp_path)).append("job", "update.state", {"state": "CREATED"})
    else:
        store.Store(str(tmp_path))._append("approvals.jsonl", {"sha256": "x"})
    assert sizes and sizes[0] > 0


def test_an_approval_is_for_one_radio(w):
    assert w.store.authorized(w.sha2, w.record["device_id"])
    assert not w.store.authorized(w.sha2, "another-radio")


def test_an_artifact_filed_under_another_hash_is_not_loaded(w):
    other = "0" * 64
    shutil.copytree(w.data / "artifacts" / w.sha2, w.data / "artifacts" / other)
    with pytest.raises(UpdateError, match="integrity_mismatch"):
        w.store.load(other)


def test_a_version_is_offered_as_previous_only_while_it_is_approved(w):
    assert w.run().state == "DONE"
    dev = w.record["device_id"]
    assert w.store.installed_versions(dev) == [w.sha2]
    (w.data / "approvals.jsonl").write_text("")
    assert w.store.installed_versions(dev) == []


def test_a_loader_older_than_protocol_7_writes_nothing(w, monkeypatch):
    radio = w.tool.modules()[0].Radio
    real = radio.configure

    def configure(self, board):
        real(self, board)
        self.sector_op = False
    monkeypatch.setattr(radio, "configure", configure)
    job = w.run()
    assert (job.state, job.error["code"]) == ("ABORTED", "tool_error") and "protocol 7" in job.error["detail"]


def test_an_image_larger_than_the_application_area_is_never_sent(w):
    session = tool.Session(w.tool, w.radio.port("COM4"))
    with pytest.raises(UpdateError, match="incompatible"):
        session.write_app(b"\xff" * (layout.PROGMEM - layout.APP_BASE + 1))
    assert not session.writing and session.stats["tx_bytes"] == 0


def test_a_short_read_is_not_taken_for_the_whole(w, monkeypatch):
    session = tool.Session(w.tool, w.radio.port("COM4"))
    monkeypatch.setattr(session.radio, "dump", lambda buf, *a, **k: buf.write(b"x" * 10))
    with pytest.raises(UpdateError, match="tool_error"):
        session.read("progmem", 0, 4096)
