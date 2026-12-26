# SPDX-License-Identifier: MIT
"""S1-11: every lock folder that must be locked is locked, or nothing is opened and nothing is written (C3 rule 3: a folder
that cannot be locked counts as held). Real lock files, real processes, real file permissions; the gateway is the model of
test_lease. SIMULATION."""
import contextlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

import pytest

from m17link import devlock
from m17link_updater import lease
from m17link_updater.errors import UpdateError
from test_lease import PORT, Model
from test_outcomes import Scene

KEY = devlock.key_for(PORT)


def owner(folder):
    return (devlock.holder(devlock.lock_path(str(folder), KEY)) or {}).get("owner")


def refused(managed, code="lock_folder_unusable"):
    with pytest.raises(UpdateError) as e:
        managed.acquire(PORT, "x")
    assert e.value.code == code, e.value
    return e.value


def unusable(tmp_path, kind):
    if kind == "missing":
        return tmp_path / "gone"
    if kind == "a file":
        (tmp_path / "plain").write_text("")
        return tmp_path / "plain"
    (tmp_path / "plain").write_text("")
    return tmp_path / "plain" / "run"                      # it cannot even be asked about


@pytest.mark.parametrize("which", ["the gateway's own folder", "an extra folder"])
@pytest.mark.parametrize("kind", ["missing", "a file", "below a file"])
def test_a_named_folder_that_cannot_be_locked_ends_the_handover(tmp_path, which, kind):
    bad, good = unusable(tmp_path, kind), tmp_path / "phase10"
    good.mkdir()
    m = Model(tmp_path / "locks")
    if which == "an extra folder":
        m.extra = (str(good), str(bad))                    # one lock is already taken when the bad one is reached
    else:
        shutil.rmtree(m.dir)
        m.dir = str(bad)
    error = refused(lease.GatewayLease(m, str(tmp_path / "data"), []))
    assert str(bad) in error.detail and error.gateway == "restored"
    assert "resume" in m.calls and m.state_ == "gateway"
    assert owner(good) is None and not (tmp_path / "gone").exists()


def test_a_configured_folder_is_left_out_only_when_it_certainly_does_not_exist(tmp_path):
    m = Model(tmp_path / "locks")
    lease.GatewayLease(m, str(tmp_path / "data"), [str(tmp_path / "gone")]).acquire(PORT, "x").release()
    assert not (tmp_path / "gone").exists()
    refused(lease.GatewayLease(m, str(tmp_path / "data"), [str(unusable(tmp_path, "below a file"))]))
    with pytest.raises(UpdateError, match="lock_folder_unusable"):
        lease.LocalLease(str(tmp_path / "mine"), [str(tmp_path / "plain" / "run")]).acquire(PORT, "x")
    assert owner(tmp_path / "mine") is None


def test_the_phase_10_folder_is_locked_without_being_named(tmp_path, monkeypatch):
    phase10 = tmp_path / "phase10"
    phase10.mkdir()
    monkeypatch.setattr(lease, "PHASE10_LOCK_DIR", str(phase10))
    monkeypatch.setattr(lease, "GATEWAY_LOCK_DIRS", (str(phase10),), raising=False)
    with contextlib.suppress(ImportError):
        from m17link import portlock
        monkeypatch.setattr(portlock, "GATEWAY_LOCK_DIRS", (str(phase10),))
    for managed in (lease.LocalLease(str(tmp_path / "mine")), lease.GatewayLease(Model(tmp_path / "locks"), str(tmp_path / "data"))):
        held = managed.acquire(PORT, "x")
        assert owner(phase10) == ("m17link-updater" if os.name == "posix" else None)
        held.release()
        assert owner(phase10) is None


@pytest.mark.skipif(os.name != "posix", reason="POSIX symbolic links")
@pytest.mark.parametrize("below", [False, True])
def test_a_broken_link_is_not_a_folder_that_is_not_there(tmp_path, below):
    link = tmp_path / "link"
    link.symlink_to(tmp_path / "not-mounted")
    folder = str(link / "run" if below else link)
    m = Model(tmp_path / "locks")
    for managed in (lease.LocalLease(str(tmp_path / "mine"), [folder]),
                    lease.GatewayLease(m, str(tmp_path / "data"), [folder])):
        assert folder in refused(managed).detail
    assert owner(tmp_path / "mine") is None and owner(m.dir) is None and not (tmp_path / "not-mounted").exists()


LEGACY = """
import sys
from m17link import devlock
lock = devlock.DeviceLock(sys.argv[1], sys.argv[2], "m17link-gateway").acquire()
print("held", flush=True)
sys.stdin.read()
"""


@pytest.fixture
def legacy(tmp_path):
    """A Phase 10 gateway: another process that holds the port's lock in its own folder."""
    (tmp_path / "phase10").mkdir()
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(sys.path))
    p = subprocess.Popen([sys.executable, "-c", LEGACY, str(tmp_path / "phase10"), KEY], env=env, text=True,
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    assert p.stdout.readline().strip() == "held"
    yield tmp_path / "phase10", p
    p.kill()
    p.wait(10)


def test_a_competing_phase_10_gateway(tmp_path, legacy):
    phase10, process = legacy
    m = Model(tmp_path / "locks")
    m.extra = (str(phase10),)
    gl = lease.GatewayLease(m, str(tmp_path / "data"), [])
    assert "m17link-gateway" in refused(gl, "port_busy").detail and owner(m.dir) is None
    process.kill()
    process.wait(10)
    gl.acquire(PORT, "x").release()


@pytest.mark.parametrize("kind", ["missing", "below a file", "held"])
def test_the_update_opens_no_port(tmp_path, rf_root, monkeypatch, legacy, kind):
    x = Scene(tmp_path, rf_root, monkeypatch)
    x.m.extra = (str(legacy[0] if kind == "held" else unusable(tmp_path, kind)),)
    before = dict(x.w.radio.images)
    job = x.run()
    assert (job.state, job.next, job.error["code"]) == ("ABORTED", "none", "port_busy" if kind == "held" else "lock_folder_unusable")
    assert x.w.radio.sessions == 0 and x.w.radio.images == before and owner(x.m.dir) is None
    assert (job.facts["gateway"], job.facts["flash"], job.facts["recovery_required"]) == ("restored", "not_written", False)


def unprivileged(fn):
    """What ``fn()`` answers where file permissions bind: here, or as nobody in a child when the tests run as root."""
    if os.geteuid() != 0:
        return fn()
    r, w = os.pipe()
    pid = os.fork()
    if pid == 0:
        try:
            os.setgid(65534)
            os.setuid(65534)
            os.write(w, json.dumps(fn()).encode())
        finally:
            os._exit(0)
    os.close(w)
    with os.fdopen(r) as f:
        out = f.read()
    os.waitpid(pid, 0)
    return json.loads(out)


@pytest.mark.skipif(os.name != "posix", reason="POSIX file permissions")
@pytest.mark.parametrize("what", ["no way into the parent", "no way into the folder", "nothing may be created",
                                  "another user's lock file"])
def test_permission_failures(what):
    base = tempfile.mkdtemp(prefix="m17-s111-")            # pytest's own folder is closed to other users
    try:
        os.chmod(base, 0o777)
        first, parent = os.path.join(base, "first"), os.path.join(base, "parent")
        folder = os.path.join(parent, "run")
        for d in (first, parent, folder):
            os.mkdir(d)
            os.chmod(d, 0o777)
        if what == "no way into the parent":
            os.chmod(parent, 0)
        elif what == "no way into the folder":
            os.chmod(folder, 0)
        elif what == "nothing may be created":
            os.chmod(folder, 0o555)
        else:
            lock = devlock.lock_path(folder, KEY)
            with open(lock, "w", encoding="utf-8"):
                pass
            os.chmod(lock, 0o400 if os.geteuid() else 0o600)

        def attempt():
            m = Model(os.path.join(base, "locks"))
            m.extra = (first, folder)
            try:
                lease.GatewayLease(m, os.path.join(base, "data"), []).acquire(PORT, "x")
            except UpdateError as e:
                return [e.code, e.detail, m.state_, owner(first), owner(m.dir)]
            return ["taken"]
        out = unprivileged(attempt)
        assert out[0] == "lock_folder_unusable" and folder in out[1] and "Permission denied" in out[1], out
        assert out[2:] == ["gateway", None, None]          # given back, and the locks already taken are free
    finally:
        os.chmod(parent, 0o777)
        os.chmod(folder, 0o777)
        shutil.rmtree(base, ignore_errors=True)
