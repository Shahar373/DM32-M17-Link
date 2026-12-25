# SPDX-License-Identifier: MIT
"""Every transition of the gateway hand-over with faults injected, against a small model of the gateway's answers. The
real S4 application is exercised in test_s4_integration.py. HOST."""
import io
import json
import os
import socket
import urllib.error

import pytest

from m17link import devlock, lease as sdk_lease
from m17link_updater import lease, postcheck
from m17link_updater.errors import UpdateError

PORT = "/dev/ttyFAKE9"


class Model:
    """faults[name] = [("before"|"after", GatewayError)], consumed one per call."""

    def __init__(self, run_dir):
        self.dir, self.state_, self.generation, self.owner, self.faults, self.calls = str(run_dir), "gateway", 4, "gateway", {}, []
        os.makedirs(self.dir, exist_ok=True)         # the gateway has locked in it: it exists

    revision, extra, radio_now = 2, (), ("connected", False)

    def snap(self):
        state, by = self.state_, None
        held = devlock.holder(devlock.lock_path(self.dir, devlock.key_for(PORT)))
        if held and state in ("released", "returned", "held"):
            state, by = "held", {"owner": held["owner"], "pid": held["pid"]}
        return {"schema": "fp31.lease", "version": 1, "available": True, "why_not": "", "state": state, "held_by": by,
                "generation": self.generation, "owner": self.owner, "port": PORT, "key": devlock.key_for(PORT),
                "lock_dir": self.dir, "extra_lock_dirs": list(self.extra)}

    def contract(self):
        return self._call("contract", lambda: None) and self.revision

    def radio(self):
        self._call("radio", lambda: None)
        return self.radio_now

    def _call(self, name, effect):
        self.calls.append(name)
        when, err = self.faults.get(name, [(None, None)]).pop(0) if self.faults.get(name) else (None, None)
        if when == "before":
            raise err
        effect()
        if when == "after":
            raise err
        return self.snap()

    def state(self):
        return self._call("state", lambda: None)

    def release(self, purpose):
        def effect():
            if self.state_ != "gateway":
                raise lease.GatewayError("lease_busy", "no", True, 409)
            self.state_, self.owner, self.generation = "released", "updater", self.generation + 1
        out = self._call("release", effect)
        return dict(out, state="released" if self.state_ == "released" else self.state_, held_by=None)

    def _back(self, generation):
        if generation != self.generation:
            raise lease.GatewayError("stale_lease", "no", True, 409)
        self.state_, self.owner = "gateway", "gateway"

    def resume(self, generation):
        return self._call("resume", lambda: self._back(generation))

    def cancel(self, generation):
        return self._call("cancel", lambda: self._back(generation))


def lost(code="gateway_unreachable"):
    return lease.GatewayError(code, "timed out", False)


def refused(code, status=409):
    return lease.GatewayError(code, "no", True, status)


@pytest.fixture
def m(tmp_path):
    return Model(tmp_path / "locks")


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(lease, "CONFIRM_S", 0.05)
    monkeypatch.setattr(lease, "RESTORE_WAIT_S", 0.05)


@pytest.fixture
def gl(m, tmp_path):
    return lease.GatewayLease(m, str(tmp_path / "data"), sleep=lambda s: None)


def locked(m):
    return devlock.holder(devlock.lock_path(m.dir, devlock.key_for(PORT))) is not None


def fails(gl, code):
    with pytest.raises(UpdateError) as e:
        gl.acquire(PORT, "firmware update")
    assert e.value.code == code and e.value.outcome == "not_started"
    return e.value


def test_hand_over_and_return(m, gl):
    held = gl.acquire(PORT, "firmware update")
    assert held.port == PORT and locked(m) and m.state_ == "released" and gl.holds_gateway()
    held.confirm()
    assert held.release(resume=True) == "restored"
    assert m.state_ == "gateway" and not locked(m) and not gl.holds_gateway()


@pytest.mark.parametrize("err", [refused("gateway_auth", 401), refused("handover_unsupported", 404), lost(),
                                 lost("gateway_bad_answer"), refused("gateway_unreachable", None)])
def test_no_answer_about_the_state_means_nothing_is_asked_and_nothing_opened(m, gl, err):
    m.faults["state"] = [("before", err)]
    fails(gl, err.code)
    assert "release" not in m.calls and not locked(m)


@pytest.mark.parametrize("code", ["stop_unconfirmed", "tx_active", "port_busy", "lease_busy", "cancelled"])
def test_a_refusal_is_final(m, gl, code):
    m.faults["release"] = [("before", refused(code))]
    fails(gl, "handover_refused" if code == "cancelled" else code)           # the gateway's own code reaches the operator
    assert not locked(m) and not gl.holds_gateway() and m.state_ == "gateway"


def test_answer_lost_after_the_release_happened_is_cancelled(m, gl):
    m.faults["release"] = [("after", lost())]
    e = fails(gl, "handover_uncertain")
    assert "cancelled" in e.detail and m.state_ == "gateway" and "cancel" in m.calls and not gl.holds_gateway()


def test_answer_lost_and_gateway_gone_is_remembered_and_taken_up_later(m, gl):
    m.faults["release"] = [("after", lost())]
    m.faults["state"] = [(None, None)] + [("before", lost())] * 3
    e = fails(gl, "handover_uncertain")
    assert "not known" in e.detail and m.state_ == "released" and gl.holds_gateway()
    held = gl.acquire(PORT, "again")                # the gateway is back: the lease is recognised as ours
    assert m.calls.count("release") == 1 and held.release() == "restored"


def test_release_that_answers_nonsense_is_treated_as_lost(m, gl):
    m.release = lambda purpose: m._call("release", lambda: None)        # says "gateway" as if released
    fails(gl, "handover_uncertain")


def test_local_lock_failure_after_release_gives_the_cable_back(m, gl):
    other = devlock.DeviceLock(m.dir, devlock.key_for(PORT), "somebody").acquire()
    e = fails(gl, "port_busy")
    assert "restored" in e.detail and m.state_ == "gateway"
    other.release()


def test_lease_ended_between_release_and_claim(m, gl):
    release = m.release

    def release_then_operator_takes_it_back(purpose):
        out = release(purpose)
        m.faults["state"] = [("before", refused("gateway_error", 500))]
        return out
    m.release = release_then_operator_takes_it_back
    fails(gl, "handover_lost")
    assert not locked(m)


def test_another_programs_lease_is_not_touched(m, gl):
    m.state_, m.owner, m.generation = "held", "cps", 9
    fails(gl, "lease_busy")
    assert m.calls == ["contract", "state"]


def test_an_updater_lease_of_unknown_origin_is_not_adopted(m, gl):
    m.state_, m.owner = "returned", "updater"
    fails(gl, "lease_busy")


def test_kept_lease_is_adopted_and_never_resumed_by_a_failed_claim(m, gl):
    assert gl.acquire(PORT, "x").release(resume=False) == "not_restored" and m.state_ == "released"
    m.state_ = "returned"
    other = devlock.DeviceLock(m.dir, devlock.key_for(PORT), "somebody").acquire()
    fails(gl, "lease_busy")                     # the gateway sees a holder: not ours to take up, and nothing is resumed
    assert "resume" not in m.calls
    other.release()
    assert gl.acquire(PORT, "recover").release() == "restored"


def test_port_that_is_not_the_gateways(m, gl):
    with pytest.raises(UpdateError, match="port_mismatch"):
        gl.acquire("/dev/ttyOTHER", "x")
    assert m.calls == ["contract", "state"]


@pytest.mark.parametrize("faults,outcome", [
    ({"resume": [("before", refused("port_busy"))] * 3}, "not_restored"),
    ({"resume": [("after", lost())]}, "restored"),
    ({"resume": [("before", lost())] * 3, "state": [("before", lost())] * 3}, "unknown"),
    ({"resume": [("before", refused("gateway_auth", 401))]}, "not_restored"),
    ({"resume": [("before", refused("lease_busy"))]}, "restored"),
    ({"state": [("before", lost())] * 10**6}, "unknown")])
def test_resume_outcomes(m, gl, faults, outcome):
    held = gl.acquire(PORT, "x")
    m.faults = {k: list(v) for k, v in faults.items()}
    assert held.release(resume=True) == outcome
    assert not locked(m)


@pytest.mark.parametrize("radio", [("reconnecting", False), ("connected", True), ("connected", None)])
def test_an_accepted_resume_is_not_yet_a_restored_gateway(m, gl, radio):
    held = gl.acquire(PORT, "x")
    m.radio_now = radio
    assert held.release(resume=True) == "not_restored" and m.state_ == "gateway"


def test_stale_generation_on_resume(m, gl):
    held = gl.acquire(PORT, "x")
    m.generation += 2
    assert held.release() == "not_restored"


@pytest.mark.parametrize("revision", [0, 1])
def test_a_gateway_below_contracts_2_is_asked_for_nothing(m, gl, revision):
    m.revision = revision
    fails(gl, "gateway_too_old")
    assert "release" not in m.calls and not locked(m)


@pytest.mark.parametrize("field", ["port", "key", "lock_dir", "extra_lock_dirs"])
def test_a_grant_that_does_not_name_everything_is_not_a_grant(m, gl, field):
    release = m.release

    def short(purpose):
        out = release(purpose)
        del out[field]
        return out
    m.release = short
    fails(gl, "gateway_bad_answer")
    assert not locked(m) and m.state_ == "gateway"


def test_every_named_and_configured_directory_is_locked_with_the_generation(m, tmp_path):
    phase10, mine = tmp_path / "phase10", tmp_path / "mine"
    phase10.mkdir(), mine.mkdir()
    m.extra = (str(phase10),)
    gl = lease.GatewayLease(m, str(tmp_path / "data"), [str(mine), str(tmp_path / "not-on-this-machine")])
    held = gl.acquire(PORT, "x")
    for d in (m.dir, str(phase10), str(mine)):
        assert devlock.holder(devlock.lock_path(d, devlock.key_for(PORT)))["owner"] == "m17link-updater"
        assert sdk_lease.read_sidecar(d, devlock.key_for(PORT))["generation"] == m.generation
    assert not (tmp_path / "not-on-this-machine").exists()
    held.release()


def test_confirmation_before_the_first_write(m, gl):
    held = gl.acquire(PORT, "x")
    m.generation += 1
    with pytest.raises(UpdateError, match="handover_lost"):
        held.confirm()
    held.release(resume=False)


def test_restore_by_the_operator(m, gl):
    gl.acquire(PORT, "x").release(resume=False)
    assert gl.restore() == "restored" and m.state_ == "gateway" and gl.restore() == "restored"
    m.state_, m.owner = "released", "cps"
    assert gl.restore() == "not_restored"


# ---- the HTTP client: what is certain and what is not -------------------------------------------------
def opener(result):
    def open_(req, timeout):
        if isinstance(result, BaseException):
            raise result
        return io.BytesIO(result)
    return open_


def http(status, body=b'{"error": "x", "detail": "y"}'):
    return urllib.error.HTTPError("u", status, "no", {}, io.BytesIO(body))


GOOD = {"schema": "fp31.lease", "version": 1, "state": "released", "generation": 2}


@pytest.mark.parametrize("result,code,definite", [
    (urllib.error.URLError(ConnectionRefusedError()), "gateway_unreachable", True),
    (urllib.error.URLError(socket.timeout()), "gateway_unreachable", False),
    (socket.timeout("read timed out"), "gateway_unreachable", False),
    (ConnectionResetError(), "gateway_unreachable", False),
    (http(401), "gateway_auth", True), (http(403), "gateway_auth", True), (http(404), "handover_unsupported", True),
    (http(409), "x", True), (http(429), "x", True), (http(500), "x", False), (http(502, b"<html>"), "gateway_error", False),
    (b"<html>", "gateway_bad_answer", False), (b"[]", "gateway_bad_answer", False),
    (json.dumps({**GOOD, "generation": None}).encode(), "gateway_bad_answer", False),
    (json.dumps({**GOOD, "version": 2}).encode(), "gateway_bad_answer", False)])
def test_classification(result, code, definite):
    c = lease.GatewayClient("http://127.0.0.1:8480", "t", opener=opener(result))
    with pytest.raises(lease.GatewayError) as e:
        c.release("x")
    assert (e.value.code, e.value.definite) == (code, definite)


def test_the_body_is_the_one_the_gateway_requires():
    sent = []

    def open_(req, timeout):
        sent.append((req.get_method(), req.full_url, json.loads(req.data), req.headers["Authorization"], timeout))
        return io.BytesIO(json.dumps(GOOD).encode())
    lease.GatewayClient("http://127.0.0.1:8480", "t", opener=open_).release("firmware update")
    assert sent == [("POST", "http://127.0.0.1:8480/api/v1/radio/lease/release",
                     {"owner": "updater", "purpose": "firmware update", "claim_within_s": 120, "resume_if_unclaimed": False},
                     "Bearer t", lease.RELEASE_TIMEOUT_S)]


@pytest.mark.parametrize("url,token", [("http://pi.local:8480", "t"), ("file:///x", "t"), ("http://127.0.0.1", "")])
def test_the_token_is_not_sent_in_clear_over_a_network(url, token):
    with pytest.raises(UpdateError):
        lease.GatewayClient(url, token)


def test_direct_mode_uses_the_lock_alone(tmp_path):
    a = lease.LocalLease(str(tmp_path)).acquire(PORT, "x")
    with pytest.raises(UpdateError, match="port_busy"):
        lease.LocalLease(str(tmp_path)).acquire(PORT, "y")
    assert a.release() == "not_applicable"


def test_agent_needs_an_explicit_mode(capsys):
    from m17link_updater.__main__ import main
    with pytest.raises(SystemExit):
        main(["agent", "--spool", "x"])
    assert "--standalone" in capsys.readouterr().err


def test_get_info_against_the_simulated_tnc():
    from m17link.transport import SimTransport
    info = postcheck.kiss_info("sim", transport=SimTransport())
    assert info["capabilities"] and info["profile"] is not None
    assert postcheck.judge(info, {"callsign": info["callsign"] or "X"}, {"capabilities": []})[0] == (
        "verified" if info["callsign"] else "unknown")


def test_the_client_as_the_coordinators_participants_use_it(tmp_path):
    """tests/fp31_integration/participants.py: no state folder, and the lease is called to give the cable back."""
    m = Model(tmp_path / "locks")
    held = lease.GatewayLease(m).acquire(PORT, "test")
    assert m.calls.count("release") == 1
    held()
    assert "resume" in m.calls and m.state_ == "gateway"
