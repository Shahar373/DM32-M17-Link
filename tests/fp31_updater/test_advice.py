# SPDX-License-Identifier: MIT
"""S8-40: what the screens advise is about the radio, not about the last thing that was tried on it. An action that ended
before writing, over an installation that is still open, never says the radio was not written or will start. SIMULATION."""
import pytest

from m17link_updater import texts_he
from test_controller import controller, finish
from world import World

WRITE = 0x0E
CLAIMS = ("המכשיר לא נכתב", "יעלה כרגיל")


@pytest.fixture
def half(tmp_path, rf_root):
    """A radio whose application was cut off in the middle of a write."""
    w = World(tmp_path, rf_root)
    c, dev = controller(w), w.record["device_id"]
    w.radio.fault = (WRITE, 2, "power")
    c.start("update", dev, w.sha2, w.sha2[-8:])
    assert finish(c)["recovery"] == "recover"
    w.radio.fault = None
    return w, c, dev


def said(s):
    j = s["job"]
    return " | ".join(t for t in (j["state_he"], j["recovery_he"], j["error_he"], j["gateway_next_he"], s["needs_recovery_he"],
                                  *(n["text_he"] for n in j["lines"])) if t)


def cancel_at_power(c):
    c.engine.emit_cb = lambda t, d: d["state"] == "WAIT_POWER" and c.engine.jobs[d["job_id"]].cancel_flag.set()


@pytest.mark.parametrize("then", ["recover cancelled", "identify", "check", "update refused"])
def test_an_action_that_wrote_nothing_does_not_speak_for_the_radio(half, then):
    w, c, dev = half
    if then == "recover cancelled":
        cancel_at_power(c)
        c.start("recover", dev, w.sha2, w.sha2[-8:])
    elif then == "identify":
        c.start("identify", dev)
    elif then == "check":
        c.start("check", dev)
    else:
        c.start("update", dev, w.sha2, w.sha2[-8:])
    finish(c)
    s = c.status()
    assert s["needs_recovery"] and s["job"]["recovery"] == "recover" and s["job"]["recovery_he"] == texts_he.RECOVERY["recover"]
    assert not [x for x in CLAIMS if x in said(s)], said(s)


def test_nothing_open_nothing_written(tmp_path, rf_root):
    w = World(tmp_path, rf_root)
    c, dev = controller(w), w.record["device_id"]
    cancel_at_power(c)
    c.start("update", dev, w.sha2, w.sha2[-8:])
    finish(c)
    s = c.status()
    assert s["job"]["state"] == "ABORTED" and s["job"]["recovery"] == "untouched" and not s["needs_recovery"]
    assert not [x for x in CLAIMS if x in said(s)], said(s)
