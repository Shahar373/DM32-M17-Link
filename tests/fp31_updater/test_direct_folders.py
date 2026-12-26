# SPDX-License-Identifier: MIT
"""S8-30: with no gateway managing the cable, the updater locks in every directory a program on this computer locks in
(``m17link.portlock``), with the default ``LocalLease()``. The gateways' folders stand in for /run/m17link and the Phase 10
folder; the other user is real when the tests run as root. SIMULATION: real lock files, no port."""
import os
import shutil
import tempfile

import pytest

from m17link import devlock
from m17link_updater import lease
from m17link_updater.errors import UpdateError
from test_lease import PORT
from test_lock_folders import KEY, owner, unprivileged


@pytest.fixture
def computer(monkeypatch):
    """The vehicle gateway's folder and the updater's own default, where a second user can reach them."""
    base = tempfile.mkdtemp(prefix="m17-s830-")
    os.chmod(base, 0o777)
    gateway, own = os.path.join(base, "run-m17link"), os.path.join(base, "own")
    monkeypatch.setenv("M17LINK_RUN_DIR", own)
    dirs = (gateway, os.path.join(base, "phase10"))
    monkeypatch.setattr(lease, "GATEWAY_LOCK_DIRS", dirs, raising=False)
    try:
        from m17link import portlock
        monkeypatch.setattr(portlock, "GATEWAY_LOCK_DIRS", dirs)
    except ImportError:
        pass
    yield gateway, own
    if os.path.isdir(gateway):
        os.chmod(gateway, 0o777)
    shutil.rmtree(base, ignore_errors=True)


def take():
    try:
        held = lease.LocalLease().acquire(PORT, "x")
    except UpdateError as e:
        return [e.code, e.detail]
    held.release()
    return ["taken"]


def made(folder, mode=0o777):
    os.mkdir(folder)
    os.chmod(folder, mode)


@pytest.mark.skipif(os.name != "posix", reason="POSIX gateway folders")
@pytest.mark.parametrize("readable", [True, False])
def test_the_gateway_holds_first(computer, readable):
    gateway, own = computer
    made(gateway)
    held = devlock.DeviceLock(gateway, KEY, "m17link-gateway").acquire()
    try:
        os.chmod(devlock.lock_path(gateway, KEY), 0o666 if readable else 0o600)
        out = take() if readable else unprivileged(take)     # its lock file is closed to the other user
        assert out[0] in (("port_busy",) if readable else ("port_busy", "lock_folder_unusable")), out
        assert owner(own) is None
    finally:
        held.release()


@pytest.mark.skipif(os.name != "posix", reason="POSIX gateway folders")
def test_the_updater_holds_first(computer):
    gateway, own = computer
    made(gateway)
    held = lease.LocalLease().acquire(PORT, "x")
    try:
        with pytest.raises(devlock.DeviceBusy):
            devlock.DeviceLock(gateway, KEY, "m17link-gateway").acquire()
    finally:
        held.release()
    devlock.DeviceLock(gateway, KEY, "m17link-gateway").acquire().release()


@pytest.mark.skipif(os.name != "posix", reason="POSIX file permissions")
@pytest.mark.parametrize("mode", [0o555, 0])
def test_a_gateway_folder_that_is_there_and_closed_to_us(computer, mode):
    gateway, own = computer
    made(gateway, mode)
    out = unprivileged(take)
    assert out[0] == "lock_folder_unusable" and gateway in out[1], out
    assert owner(own) is None


def test_no_gateway_folder(computer):
    gateway, own = computer
    assert take() == ["taken"] and owner(own) is None and not os.path.exists(gateway)
