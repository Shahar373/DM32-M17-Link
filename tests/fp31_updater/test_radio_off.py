# SPDX-License-Identifier: MIT
"""S8-41: the port is not opened, and nothing is sent, before a person says the radio is off. SIMULATION."""
import shutil
import time

import pytest

from m17link_updater import texts_he
from m17link_updater.errors import UpdateError
from test_controller import controller, finish
from world import World

OPENS = ("update", "recover", "restore_stock", "identify", "config_backup")


@pytest.fixture
def w(tmp_path, rf_root):
    return World(tmp_path, rf_root)


def watched(w):
    """A controller, and the list of what happened on the port."""
    seen = []
    c = controller(w)
    real = c.engine.port_factory

    def port(path):
        seen.append("open")
        p = real(path)
        write = p.write
        p.write = lambda data: (seen.append("byte"), write(data))[1]
        return p
    c.engine.port_factory = port
    return c, seen


def asked(c):
    end = time.monotonic() + 10
    while c.current_job.user_action != "radio_off":
        assert c.busy() and time.monotonic() < end, c.current_job.data()
        time.sleep(0.01)
    return c.current_job


def start(c, w, kind):
    dev = w.record["device_id"]
    if kind == "update":
        c.start(kind, dev, w.sha2, w.sha2[-8:])
    elif kind == "recover":
        c.start(kind, dev, w.sha1, w.sha1[-8:])
    elif kind == "restore_stock":
        c.start(kind, dev, None, w.record["stock_app_sha256"][-8:])
    else:
        c.start(kind, dev)


@pytest.mark.parametrize("kind", OPENS)
def test_nothing_is_opened_until_the_radio_is_said_to_be_off(w, kind, tmp_path):
    if kind == "restore_stock":                     # this needs a backup that holds the maker's image
        shutil.rmtree(tmp_path / "kit")
        w.registry.import_kit(w.radio.kit_folder(str(tmp_path / "kit"), stock=True), "B", codec_valid=w.tool.codec_slot_valid)
        w.record = w.registry.get(w.record["device_id"])
    c, seen = watched(w)
    start(c, w, kind)
    job = asked(c)
    time.sleep(0.3)
    s = c.status()["job"]
    assert seen == [] and s["waiting_off"] and s["action_he"] == texts_he.ACTIONS["radio_off"] and s["can_cancel"]
    c.radio_off(job.id)
    finish(c)
    assert seen[0] == "open" and "byte" in seen and c.current_job.state == "DONE", c.current_job.data()


@pytest.mark.parametrize("answer", ["not off", "cancel", "silence"])
def test_no_confirmation_ends_as_not_started(w, answer):
    c, seen = watched(w)
    c.engine.off_wait_s = 0.3 if answer == "silence" else 10
    before = dict(w.radio.images)
    start(c, w, "update")
    if answer != "silence":
        job = asked(c)
        c.radio_off(job.id, False) if answer == "not off" else c.cancel(job.id)
    c.wait(10)
    job = c.current_job
    assert seen == [] and w.radio.images == before and w.radio.sessions == 0
    assert (job.state, job.next, job.error["outcome"]) == ("ABORTED", "none", "not_started")
    assert job.error["code"] == ("not_confirmed_off" if answer == "silence" else "cancelled")
    finish(c)
    start(c, w, "update")                           # the cable and the lock were given back
    finish(c)
    assert c.current_job.state == "DONE"


def test_the_answer_is_taken_only_while_it_is_asked(w):
    c, _ = watched(w)
    start(c, w, "identify")
    job = asked(c)
    c.radio_off(job.id)
    finish(c)
    with pytest.raises(UpdateError, match="bad_request"):
        c.radio_off(job.id)


def test_a_check_asks_for_no_such_thing(w):
    c, _ = watched(w)
    c.engine.restart_wait_s = 0.1
    start(c, w, "update")
    finish(c, None)
    c.engine.restart_wait_s = 10
    actions = []
    c.engine.emit_cb = lambda t, d: actions.append(d["user_action"])
    c.start("check", w.record["device_id"])
    finish(c)
    assert "radio_off" not in actions and c.current_job.state == "DONE"
