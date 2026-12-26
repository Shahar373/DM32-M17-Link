# SPDX-License-Identifier: MIT
"""The controller, the Hebrew view, the Pi spool, the sources, the build step and the Windows window (SIMULATION)."""
import json
import os
import re

import pytest

from m17link_updater import build, engine, errors, layout, service, sim, sources, spool, texts_he, view
from m17link_updater.errors import UpdateError
from world import World


def controller(w, **kw):
    kw.setdefault("restart_wait_s", 5)
    c = service.Controller(str(w.data), tool=w.tool, port="COM4", port_factory=w.radio.port, leases=w.leases, post_check=w.answer,
                           power_wait_s=10, **kw)
    return c


@pytest.fixture
def w(tmp_path, rf_root):
    return World(tmp_path, rf_root)


def switched_off(c, job=None):
    """The operator, asked whether the radio is off, says it is."""
    job = job or c.current_job
    if job.user_action == "radio_off" and not job.off_answered.is_set():
        try:
            c.radio_off(job.id)
        except UpdateError:
            pass


def finish(c, works=True):
    while c.busy():                                     # the operator: switches off and restarts the radio and says so
        switched_off(c)
        if works is not None and c.current_job.state == "WAIT_RESTART" and not c.current_job.restarted.is_set():
            try:
                c.restarted(c.current_job.id, works)
            except UpdateError:
                pass
        c.thread.join(0.02)
    c.wait(30)
    return c.status()["job"]


def test_the_second_confirmation_names_the_digest(w):
    c = controller(w)
    dev = w.record["device_id"]
    with pytest.raises(UpdateError, match="confirmation_mismatch"):
        c.start("update", dev, w.sha2, "11111111")
    c.start("update", dev, w.sha2, w.sha2[-8:])
    job = finish(c)
    assert job["state"] == "DONE" and job["sectors_written"] == 5 and job["success_he"] == texts_he.SUCCESS and job["facts"]["flash"] == "verified"
    s = c.status()
    assert s["device"]["current"]["sha256"] == w.sha2 and s["device"]["has_backup"] and not s["needs_recovery"]
    assert [a["previous"] for a in s["artifacts"]].count(True) == 1


def test_the_pi_sees_radio_b_only(tmp_path, rf_root):
    w = World(tmp_path, rf_root, label="A")
    c = controller(w, only_label="B")
    assert c.status()["devices"] == []
    with pytest.raises(UpdateError, match="unknown_device"):
        c.start("identify", w.record["device_id"])


def test_data_folder_inside_the_repository_is_refused():
    with pytest.raises(UpdateError):
        service.Controller(os.path.join(os.path.dirname(__file__), "data"))


def test_every_code_and_state_has_hebrew():
    src = ""
    root = os.path.dirname(errors.__file__)
    for n in os.listdir(root):
        if n.endswith(".py"):
            src += open(os.path.join(root, n), encoding="utf-8").read()
    codes = set(re.findall(r'UpdateError\(\s*"([a-z_]+)"', src)) | set(re.findall(r'code = "([a-z_]+)"', src))
    assert codes - set(texts_he.ERRORS) == set()
    assert set(engine.KINDS) == set(texts_he.KINDS)
    for t in list(texts_he.STATES.values()) + list(texts_he.ERRORS.values()) + list(texts_he.ACTIONS.values()):
        assert re.search("[\u0590-\u05ff]", t)
    assert "zzz" in texts_he.error("zzz")


@pytest.mark.parametrize("job,advice", [
    ({"state": "UNKNOWN", "next": "recover"}, "recover"), ({"state": "UNKNOWN", "next": "check"}, "check"),
    ({"state": "FAILED", "next": "operator"}, "operator"),
    ({"state": "ABORTED"}, "untouched"), ({"state": "ABORTED", "error": {"code": "radio_no_answer"}}, "no_answer"),
    ({"state": "DONE"}, "none")])
def test_recovery_advice(job, advice):
    assert view.recovery(job) == advice


# ---- the Pi: gateway <-> updater service through files --------------------------------------------------
def pair(w, tmp_path, clock=None):
    import time
    server = spool.Server(str(tmp_path / "spool"), controller(w), clock or time.time)
    server.step()
    return server, spool.Client(str(tmp_path / "spool"), clock or time.time)


def ask(server, client, action, **kw):
    import threading
    out = {}
    t = threading.Thread(target=lambda: out.update(client.request(action, **kw)))
    t.start()
    while t.is_alive():
        server.step()
        t.join(0.05)
    return out


def test_update_requested_from_the_web(w, tmp_path):
    server, client = pair(w, tmp_path)
    assert client.status()["online"]
    bad = ask(server, client, "start", kind="update", device_id=w.record["device_id"], sha256=w.sha2, confirm="x")
    assert bad["ok"] is False and bad["error"]["code"] == "confirmation_mismatch" and bad["error_he"]
    ok = ask(server, client, "start", kind="update", device_id=w.record["device_id"], sha256=w.sha2, confirm=w.sha2[-8:])
    assert ok["ok"] and ok["job_id"]
    assert finish(server.ctl)["state"] == "DONE"
    server.step()
    assert client.status()["job"]["state"] == "DONE"
    stock = ask(server, client, "start", kind="restore_stock", device_id=w.record["device_id"])
    assert stock["error"]["code"] == "bad_request"


def test_nothing_queued_before_a_restart_is_executed(w, tmp_path):
    server, client = pair(w, tmp_path)
    req = tmp_path / "spool" / "requests" / "abc.json"
    body = {"id": "abc", "at": 0, "action": "start", "kind": "update", "device_id": w.record["device_id"], "sha256": w.sha2,
            "confirm": w.sha2[-8:]}
    req.write_text(json.dumps(body))                                # old: written while the service was down
    spool.Server(str(tmp_path / "spool"), server.ctl)
    assert not req.exists()
    req.write_text(json.dumps(body))                                # stale timestamp: discarded
    server.step()
    assert not server.ctl.busy() and not server.ctl.journal.jobs()
    assert spool.Client(str(tmp_path / "nowhere")).status() == {"online": False}
    with pytest.raises(UpdateError):
        spool.Client(str(tmp_path / "nowhere")).request("cancel", job_id="x")


def test_gateway_restart_does_not_touch_a_running_job(w, tmp_path):
    server, client = pair(w, tmp_path)
    ask(server, client, "start", kind="identify", device_id=w.record["device_id"])
    again = spool.Client(str(tmp_path / "spool"))                   # the gateway process is new, the job is not its own
    assert finish(server.ctl)["state"] == "DONE"
    server.step()
    assert again.status()["job"]["state"] == "DONE"


# ---- sources and build ----------------------------------------------------------------------------------
def test_inbox_adds_good_packages_and_names_bad_ones(w, tmp_path):
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    (inbox / "broken.zip").write_bytes(b"no")
    added, refused = sources.LocalInbox(str(inbox)).fetch(w.store)
    assert added == [] and refused == {"broken.zip": "package_corrupt"}
    with pytest.raises(UpdateError, match="source_disabled"):
        sources.GitHubReleases().fetch(w.store)


def test_build_pins_the_commit_and_labels_experimental(w, tmp_path):
    app = sim.fixture_app(w.radio.st, seed=31, size=4000)
    commit, calls = "a" * 40, []

    def run(args, cwd, env=None):
        calls.append(args)
        if args[1] == "rev-parse":
            return commit + "\n"
        if "--vars" in args:
            return "CONFIG_M17LINK_KISS=y CONFIG_M17LINK_APPS=y M17LINK_PROFILE=m17link-fp3-full\n"
        if args[0] == "sh":
            d = os.path.join(args[2], "1", "pr", "build", "m17link-" + args[3])
            os.makedirs(d)
            open(os.path.join(d, "rfoundry_dm32.bin"), "wb").write(app)
        return ""
    sha = build.build(str(tmp_path / "repo"), "some-branch", "m17link-fp3-full", str(tmp_path / "work"), w.store, run=run)
    man = w.store.load(sha)[0]
    assert (man["commit"], man["branch_requested"], man["label"], man["reproduced"]) == (commit, "some-branch", "experimental", True)
    assert not w.store.authorized(sha, w.record["device_id"])        # building authorizes nothing
    assert any(c[:3] == ["git", "worktree", "add"] and c[-1] == commit for c in calls)
    for ref, profile in (("--upload-pack=x", "m17link-fp3-full"), ("main", "other")):
        with pytest.raises(UpdateError, match="bad_request"):
            build.build(str(tmp_path / "repo"), ref, profile, str(tmp_path / "w2"), w.store, run=run)


# ---- the Windows window ----------------------------------------------------------------------------------
def test_window_runs_an_update(w, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    from m17link_updater.qtui import UpdatePanel
    app = QApplication.instance() or QApplication([])
    c = controller(w)
    p = UpdatePanel(c)
    p.timer.stop()
    assert p.layoutDirection() == Qt.RightToLeft
    p.target.setCurrentIndex(p.target.findData(w.sha2))
    assert p.start.isEnabled() and not p.approve.isEnabled()
    p.ask_digits = lambda *a: pytest.fail("an approved update asks for no digits")
    p.confirm_start = lambda title, text, button: w.record["callsign"] in button and w.sha2 in text
    p.start.click()
    finish(c)
    p.refresh()
    assert texts_he.STATES["DONE"] in p.state.text() and texts_he.SUCCESS in p.final.text()
    if os.environ.get("M17LINK_SHOT"):
        p.resize(760, 720)
        p.grab().save(os.environ["M17LINK_SHOT"])
    app.processEvents()


def test_window_names_the_folder_it_cannot_lock(w, monkeypatch, tmp_path):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)
    from PySide6.QtWidgets import QApplication
    from m17link_updater.qtui import UpdatePanel
    app = QApplication.instance() or QApplication([])
    (tmp_path / "plain").write_text("")
    w.leases.extra = [str(tmp_path / "plain" / "gateway")]
    c = controller(w)
    c.start("update", w.record["device_id"], w.sha2, w.sha2[-8:])
    finish(c)
    p = UpdatePanel(c)
    p.timer.stop()
    p.refresh()
    assert texts_he.error("lock_folder_unusable") in p.error.text() and str(tmp_path / "plain" / "gateway") in p.error.text()
    app.processEvents()


def test_an_unconfirmed_start_blocks_updates_until_a_check(w):
    c = controller(w, restart_wait_s=0.2)
    dev = w.record["device_id"]
    c.start("update", dev, w.sha2, w.sha2[-8:])
    finish(c, None)
    s = c.status()
    assert (s["job"]["state"], s["job"]["error_code"], s["job"]["next"]) == ("UNKNOWN", "boot_unconfirmed", "check")
    assert s["job"]["state_he"] == texts_he.VERIFIED_UNCONFIRMED and s["needs_recovery"] and s["can_check"]
    assert s["device"]["unconfirmed_he"] and not s["job"]["success"]
    c.start("update", dev, w.sha1, w.sha1[-8:])
    finish(c, None)
    assert c.status()["job"]["error_code"] == "unresolved_job"
    c.engine.restart_wait_s = 5
    c.start("check", dev)
    assert finish(c)["state"] == "DONE"
    s = c.status()
    assert s["job"]["success"] and not s["needs_recovery"] and s["device"]["unconfirmed_he"] is None
    assert w.store.installed_versions(dev) == [w.sha2]
    c.start("check", dev)
    finish(c, None)
    assert c.status()["job"]["error_code"] == "nothing_to_check"


def test_a_radio_that_did_not_start_keeps_the_way_back_to_what_worked(w):
    c = controller(w)
    dev = w.record["device_id"]
    c.start("update", dev, w.sha1, w.sha1[-8:])
    assert finish(c)["state"] == "DONE"
    c.start("update", dev, w.sha2, w.sha2[-8:])
    assert finish(c, works=False)["error_code"] == "radio_did_not_start"
    working = c.status()["device"]["recovery_confirm"]
    c.start("update", dev, w.sha2, w.sha2[-8:])         # again: what never started does not become the way back
    finish(c, works=False)
    assert c.status()["device"]["recovery_confirm"] == working
    c.start("recover", dev, None, working)
    assert finish(c)["state"] == "DONE" and w.app_region() == layout.pad_app(w.v1)
