# SPDX-License-Identifier: MIT
"""A working radio whose package this computer never had, and a new version that does not start (S8-60). SIMULATION."""
import shutil

import pytest

from m17link_updater import layout, texts_he
from m17link_updater.errors import UpdateError
from test_controller import controller, finish
from world import World


@pytest.fixture
def w(tmp_path, rf_root):
    return World(tmp_path, rf_root)


def test_the_saved_program_is_offered_by_its_own_name_and_nothing_else(w):
    shutil.rmtree(w.data / "artifacts" / w.sha1)
    c, dev = controller(w), w.record["device_id"]
    was = bytes(w.app_region())
    assert c.status()["device"]["first_update_he"] == texts_he.FIRST_UPDATE
    c.start("update", dev, w.sha2, w.sha2[-8:])
    finish(c, False)
    s = c.status()
    d = s["device"]
    assert d["first_update_he"] is None
    assert d["recovery_confirm"] is None and d["before_confirm"] is None          # never "last that worked" (S8-44)
    assert d["saved_confirm"] == layout.sha256(was)[-8:] and d["saved_warning_he"] == texts_he.SAVED_WARNING
    with pytest.raises(UpdateError, match="confirmation_mismatch"):
        c.start("recover", dev, "saved", w.sha2[-8:])
    for plain in (None, "before"):
        job = w.run("recover", plain)
        assert job.error["code"] == "no_recovery_image"
    c.start("recover", dev, "saved", d["saved_confirm"])
    assert finish(c)["state"] == "DONE" and bytes(w.app_region()) == was


def test_a_known_program_is_not_offered_as_saved(w):
    c, dev = controller(w), w.record["device_id"]
    c.start("update", dev, w.sha2, w.sha2[-8:])
    finish(c, False)
    d = c.status()["device"]
    assert d["saved_confirm"] is None and d["saved_warning_he"] is None and d["before_confirm"]


@pytest.mark.parametrize("what", ["the saved program", "a later version"])
def test_the_offer_ends_once_something_was_seen_to_work(w, what):
    shutil.rmtree(w.data / "artifacts" / w.sha1)
    c, dev = controller(w), w.record["device_id"]
    c.start("update", dev, w.sha2, w.sha2[-8:])
    finish(c, False)
    saved = c.status()["device"]["saved_confirm"]
    assert saved
    if what == "the saved program":
        c.start("recover", dev, "saved", saved)
    else:
        c.start("recover", dev, w.sha2, w.sha2[-8:])
    assert finish(c)["state"] == "DONE"
    d = c.status()["device"]
    assert d["saved_confirm"] is None and d["saved_warning_he"] is None and d["recovery_confirm"]
