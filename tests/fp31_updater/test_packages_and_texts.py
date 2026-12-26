# SPDX-License-Identifier: MIT
"""Packages that are wrong, packages of FP3.1, what an approval covers, what a result claims, and closing the window
(S8-47, 48, 49, 51, 52, 57). SIMULATION."""
import json
import os
import shutil
import subprocess
import zipfile

import pytest

from m17link_updater import build, facts, sim, texts_he, view
from m17link_updater.errors import UpdateError
from m17link_updater.sources import LocalInbox
from m17link_updater.store import Store
from test_controller import controller, finish
from world import World

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


@pytest.fixture
def w(tmp_path, rf_root):
    return World(tmp_path, rf_root)


def package(path, man, app):
    with zipfile.ZipFile(path, "w") as f:
        f.writestr("manifest.json", json.dumps(man))
        f.writestr("app.bin", app)


BAD = [("name", None), ("name", 7), ("reproduced", None), ("commit", 5), ("label", []), ("profile", ""),
       ("capabilities", [-1]), ("capabilities", ["9"]), ("capabilities", "9"), ("capabilities", [True]), ("capabilities", [999]),
       ("get_info", "no"), ("expected_info", [1]), ("compatible", {"board": "dm32", "program_flash_jedec": [1],
                                                                    "data_flash_jedec": ["ef4018"], "data_format": "fp3"})]


@pytest.mark.parametrize("field,value", BAD, ids=[f"{k}-{i}" for i, (k, _) in enumerate(BAD)])
def test_a_package_with_a_field_that_cannot_be_read_is_refused(w, tmp_path, field, value):
    man, app = sim.artifact(sim.fixture_app(w.radio.st, seed=12, size=900), 9)
    if value is None:
        del man[field]
    else:
        man[field] = value
    (tmp_path / "in").mkdir()
    package(tmp_path / "in" / "p.zip", man, app)
    added, refused = LocalInbox(str(tmp_path / "in")).fetch(w.store)     # what the agent does with it
    assert added == [] and refused == {"p.zip": "package_corrupt"}
    assert controller(w).status()["artifacts"]


@pytest.mark.parametrize("profile", ["m17link-dedicated", "m17link-engineering"])
def test_fp31_is_built_packaged_and_carried_to_another_computer(w, tmp_path, profile):
    app = sim.fixture_app(w.radio.st, seed=31, size=1200)

    def run(args, cwd, env=None):
        if args[1] == "rev-parse":
            return "a" * 40 + "\n"
        if "--vars" in args:                    # the repository's real profile
            return subprocess.run(["sh", os.path.join(ROOT, "firmware/scripts/build_profiles.sh"), "--vars", profile],
                                  check=True, capture_output=True, text=True).stdout
        if args[0] == "sh":
            d = os.path.join(args[2], "1", "pr", "build", "m17link-" + args[3])
            os.makedirs(d)
            with open(os.path.join(d, "rfoundry_dm32.bin"), "wb") as f:
                f.write(app)
        return ""
    sha = build.build(str(tmp_path / "repo"), "HEAD", profile, str(tmp_path / "work"), w.store, run=run)
    man = w.store.load(sha)[0]
    assert man["capabilities"] == [8, 9, 10, 11, 12, 13, 14, 16, 21] and man["profile"] == profile
    assert f"M17LINK_PROFILE={profile}" in man["make_variables"]
    out = w.store.export(sha, str(tmp_path / "p.zip"))
    other = Store(str(tmp_path / "pi"))
    assert other.add_package(out) == sha and other.load(sha) == w.store.load(sha)
    assert not other.authorized(sha, w.record["device_id"])


def test_a_capability_is_claimed_only_with_the_flag_that_brings_it():
    assert build.capabilities("M17LINK_PROFILE=x") == [8]
    assert build.capabilities("M17LINK_PROFILE=x CONFIG_M17LINK_ROLE_AUTO=y CONFIG_M17LINK_GW_META=y") == [8, 10]
    with pytest.raises(UpdateError, match="build_failed"):
        build.capabilities("")


def test_the_approval_is_of_the_manifest_too(w):
    dev = w.record["device_id"]
    assert w.store.authorized(w.sha2, dev)
    path = w.data / "artifacts" / w.sha2 / "manifest.json"
    man = json.loads(path.read_text())
    man["get_info"] = False
    path.write_text(json.dumps(man))
    assert not w.store.authorized(w.sha2, dev)
    assert w.run().error["code"] == "not_authorized"
    shown = next(a for a in controller(w).status()["artifacts"] if a["sha256"] == w.sha2)
    assert shown["no_answer_he"] == texts_he.NO_ANSWER_ASKED
    w.store.authorize(w.sha2, dev, w.sha2[-8:])
    assert w.run().state == "DONE"


def test_success_says_only_what_was_asked(w, tmp_path):
    c, dev = controller(w), w.record["device_id"]
    c.start("update", dev, w.sha2, w.sha2[-8:])
    job = finish(c)
    assert job["success_he"] == texts_he.SUCCESS
    assert next(x for x in job["lines"] if x["key"] == "identity")["text_he"] == texts_he.CALLSIGN_ONLY
    shutil.rmtree(tmp_path / "kit")
    w.registry.import_kit(w.radio.kit_folder(str(tmp_path / "kit"), stock=True), "B", codec_valid=w.tool.codec_slot_valid)
    c.start("restore_stock", dev, None, w.registry.get(dev)["stock_app_sha256"][-8:])
    assert finish(c)["success_he"] == texts_he.SUCCESS_UNASKED


def test_a_started_radio_that_is_not_identified_is_not_said_to_have_failed_to_start(w):
    real = w.answer
    w.answer = lambda p: dict(real(p), callsign=None)
    c = controller(w)
    c.start("update", w.record["device_id"], w.sha2, w.sha2[-8:])
    job = finish(c)
    assert (job["state"], job["facts"]["boot"]) == ("UNKNOWN", "confirmed") and job["state_he"] == texts_he.STARTED_UNIDENTIFIED


def test_a_cancelled_action_speaks_for_itself_only(w):
    w.radio.fault = (0x0E, 2, "power")
    assert w.run().state == "UNKNOWN"
    w.radio.fault = None
    real = w.engine._emit

    def emit(job, type_, journal=True):
        real(job, type_, journal)
        if job.state == "WAIT_POWER":
            job.cancel_flag.set()
    w.engine._emit = emit
    job = w.run("recover")
    assert job.state == "ABORTED" and job.error["detail"] == "cancelled by the operator; this action wrote nothing"


def test_the_advice_without_an_open_record_is_the_jobs_own():
    """radio_advice is about the journal's open installation; with none, the job's own facts decide."""
    summary = {"job_id": "j", "kind": "update", "state": "UNKNOWN", "facts": dict(facts.initial(False), flash="unknown"),
               "next": "recover"}
    assert view.job(summary)["recovery"] == "recover"
    assert view.job(dict(summary, state="ABORTED", next="none", facts=facts.initial(False)))["recovery"] == "untouched"


def test_the_window_is_not_closed_while_the_radio_is_in_use(w, monkeypatch):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication, QMessageBox, QVBoxLayout, QWidget

    from m17link_updater.qtui import UpdatePanel
    app = QApplication.instance() or QApplication([])
    said = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: said.append(a[2]))
    for embedded in (False, True):
        c = controller(w)
        panel = UpdatePanel(c)
        panel.timer.stop()
        top = panel
        if embedded:                            # inside Studio's window
            top = QWidget()
            QVBoxLayout(top).addWidget(panel)
        top.show()
        app.processEvents()
        c.start("identify", w.record["device_id"])
        assert not top.close() and top.isVisible() and said[-1] == texts_he.BUSY_DO_NOT_CLOSE
        finish(c)
        assert top.close()
