# SPDX-License-Identifier: MIT
"""S1-12, contracts revision 3: the installation and the gateway are two answers, on every screen; and no manual cable
return passes over an unresolved start, identity or ownership. The gateway is the model of test_lease. SIMULATION."""
import pytest

from m17link_updater import lease, service
from m17link_updater import texts_he as he
from m17link_updater.errors import UpdateError
from test_controller import switched_off
from test_lease import lost
from test_outcomes import Scene, answer, silent
from world import World

KEYS = ["installation", "flash", "boot", "identity", "gateway"]
ASKS_FOR_A_WRITE = ("שחזור", "צרוב שוב.", "התקן שוב")


def controller(x, **kw):
    c = service.Controller(str(x.w.data), tool=x.w.tool, port="/dev/ttyFAKE9", port_factory=x.w.radio.port, leases=x.w.leases,
                           post_check=x.w.answer, restart_wait_s=20, power_wait_s=10, only_label="B", **kw)
    return c


def run(c, x, kind="update", sha=None, ok=True):
    sha = sha or (x.w.sha2 if kind == "update" else None)
    c.start(kind, x.w.record["device_id"], sha, sha and sha[-8:])
    while c.busy():
        switched_off(c)
        if c.current_job.state == "WAIT_RESTART" and not c.current_job.restarted.is_set() and ok is not None:
            c.restarted(c.current_job.id, ok)
        c.thread.join(0.02)
    return c.status()


def said(status):
    """Every Hebrew sentence the two screens show about the job."""
    j = status["job"]
    return [t for t in (j["state_he"], j["success_he"], j["installed_he"], j["error_he"], j["recovery_he"], j["gateway_next_he"],
                        status["needs_recovery_he"], *(n["text_he"] for n in j["lines"])) if t]


def states(status):
    assert [n["key"] for n in status["job"]["lines"]] == KEYS
    return [n["state"] for n in status["job"]["lines"]]


def scene(tmp_path, rf_root, monkeypatch, **kw):
    x = Scene(tmp_path, rf_root, monkeypatch, **kw)
    return x, controller(x)


def test_success(tmp_path, rf_root, monkeypatch):
    x, c = scene(tmp_path, rf_root, monkeypatch)
    s = run(c, x)
    assert states(s) == ["installed", "verified", "confirmed", "verified", "restored"]
    assert s["job"]["success_he"] == he.SUCCESS and s["job"]["installed_he"] is None and s["job"]["gateway_next"] == "none"
    assert not s["can_give_back"] and s["offer_recovery"]


@pytest.mark.parametrize("how,gateway,after", [("radio away", "not_restored", "resume"), ("resume refused", "not_restored", "resume"),
                                               ("gateway gone", "unknown", "check_gateway")])
def test_installed_and_the_gateway_is_not_back(tmp_path, rf_root, monkeypatch, how, gateway, after):
    x, c = scene(tmp_path, rf_root, monkeypatch)
    if how == "radio away":
        x.m.radio_now = ("reconnecting", False)
    elif how == "resume refused":
        x.m.faults["resume"] = [("before", lease.GatewayError("port_busy", "somebody has it", True, 409))] * 3
    else:
        x.w.radio.on_request = lambda op, n: op == 0x0E and n == 1 and x.m.faults.update(
            {k: [("before", lost())] * 10**6 for k in ("state", "resume", "radio")})
    s = run(c, x)
    job = s["job"]
    assert states(s) == ["installed", "verified", "confirmed", "verified", gateway]
    assert job["firmware_installed"] and not job["success"] and job["gateway_next"] == after and job["next"] == "none"
    assert job["installed_he"] == he.INSTALLED_GATEWAY_BEHIND and job["error_he"] is None and not job["recovery_he"]
    assert not s["needs_recovery"] and not s["offer_recovery"]          # nothing on the screen offers to write again
    without_the_denials = [t.replace("לא צריך לצרוב שוב.", "").replace("אין צורך לצרוב שוב.", "") for t in said(s)]
    assert not [t for t in without_the_denials for w in ASKS_FOR_A_WRITE if w in t]
    assert s["can_give_back"]
    # the cable is given back without a byte to the radio, and the job learns where the gateway is now
    sessions = x.w.radio.sessions
    x.m.faults, x.m.radio_now = {}, ("connected", False)
    assert c.give_back(x.w.record["device_id"]) == {"gateway": "restored"}
    s = c.status()
    assert states(s)[-1] == "restored" and s["job"]["success"] and not s["can_give_back"] and x.w.radio.sessions == sessions


@pytest.mark.parametrize("why", ["no restart answer", "no GET_INFO", "no callsign", "other callsign", "did not start"])
def test_no_manual_return_past_an_unresolved_installation(tmp_path, rf_root, monkeypatch, why):
    x, c = scene(tmp_path, rf_root, monkeypatch)
    ok = True
    if why == "no restart answer":
        c.engine.restart_wait_s, ok = 0.1, None
    elif why == "no GET_INFO":
        c.engine.post_check = silent
    elif why == "no callsign":
        c.engine.post_check = lambda port: answer(callsign=None)
    elif why == "other callsign":
        c.engine.post_check = lambda port: answer(callsign="OTHER1")
    else:
        ok = False
    s = run(c, x, ok=ok)
    job = s["job"]
    assert not job["firmware_installed"] and job["gateway_next"] == "wait_for_radio" and job["installed_he"] is None
    assert s["needs_recovery"] and not s["can_give_back"] and states(s)[0] in ("unknown", "failed")
    before = x.m.calls.count("resume")
    with pytest.raises(UpdateError, match="recovery_required" if why == "did not start" else "check_required"):
        c.give_back(x.w.record["device_id"])
    assert x.m.calls.count("resume") == before and x.m.state_ != "gateway"


def test_an_unconfirmed_start_asks_for_a_check_and_not_for_a_recovery(tmp_path, rf_root, monkeypatch):
    x, c = scene(tmp_path, rf_root, monkeypatch)
    c.engine.restart_wait_s = 0.1
    s = run(c, x, ok=None)
    assert s["needs_recovery_he"] == he.UNCONFIRMED_BLOCKS and s["can_check"] and s["job"]["next"] == "check"


def test_before_the_lease_the_gateway_is_unknown(tmp_path, rf_root, monkeypatch):
    x, c = scene(tmp_path, rf_root, monkeypatch)
    x.m.faults["contract"] = [("before", lost())]
    s = run(c, x)
    assert states(s) == ["not_written", "not_written", "not_applicable", "not_written", "unknown"]
    assert s["job"]["gateway_next"] == "check_gateway" and not s["job"]["firmware_installed"]


def test_only_the_generation_that_was_taken_is_given_back(tmp_path, rf_root, monkeypatch):
    x, c = scene(tmp_path, rf_root, monkeypatch)
    x.m.faults["resume"] = [("before", lease.GatewayError("port_busy", "somebody has it", True, 409))] * 3
    run(c, x)
    x.m.generation += 1                                   # another updater took the cable since, under its own lease
    before = x.m.calls.count("resume")
    assert c.give_back(x.w.record["device_id"]) == {"gateway": "not_restored"} and x.m.calls.count("resume") == before


def test_standalone_has_no_gateway_line_to_act_on(tmp_path, rf_root, monkeypatch):
    x, c = scene(tmp_path, rf_root, monkeypatch, managed=False)
    s = run(c, x)
    assert states(s) == ["installed", "verified", "confirmed", "verified", "not_applicable"]
    assert s["job"]["gateway_next"] == "none" and not s["can_give_back"]
