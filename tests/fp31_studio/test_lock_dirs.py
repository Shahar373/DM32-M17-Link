# SPDX-License-Identifier: MIT
"""Direct mode across processes: a program that locks in another directory still excludes us, and the other way
round. Real file locks, a port name that is never opened."""
import os
import subprocess
import sys

import pytest

from m17link import devlock
from m17link.domain import lease
from m17link_studio.port_guard import GuardedRegistry
from m17link.ports import PortBusy, PortRegistry

PORT = "COM98"
CHILD = ("import sys,time\nfrom m17link.devlock import DeviceLock,DeviceBusy\n"
         "try:\n DeviceLock(sys.argv[1],sys.argv[2],'m17link-gateway').acquire()\n"
         "except DeviceBusy:\n print('busy',flush=True); sys.exit()\nprint('held',flush=True); time.sleep(120)\n")


def child(directory):
    p = subprocess.Popen([sys.executable, "-c", CHILD, str(directory), devlock.key_for(PORT)],
                         stdout=subprocess.PIPE, text=True,
                         env={**os.environ, "PYTHONPATH": os.path.dirname(os.path.dirname(devlock.__file__))})
    return p, p.stdout.readline().strip()


@pytest.fixture
def dirs(tmp_path, monkeypatch):
    own, service = tmp_path / "temp-of-this-user", tmp_path / "run-of-the-service"
    service.mkdir()
    monkeypatch.setenv("M17LINK_RUN_DIR", str(own))
    monkeypatch.setattr(lease, "KNOWN_LOCK_DIRS", (str(service), str(tmp_path / "not-installed")))
    return own, service


def test_a_holder_in_the_services_directory_stops_studio_and_cps(dirs):
    _, service = dirs
    p, said = child(service)
    try:
        assert said == "held"
        with pytest.raises(lease.LeaseError):
            lease.SerialLease(PORT, "x").acquire()
        with pytest.raises(PortBusy):
            GuardedRegistry(tabs=PortRegistry()).claim(PORT, "messenger")
    finally:
        p.kill()
        p.wait(10)
    with lease.SerialLease(PORT, "x", wait_s=5):          # the dead holder's lock is gone with it
        pass


def test_our_lease_is_held_in_every_directory(dirs):
    own, service = dirs
    with lease.SerialLease(PORT, "x") as held:
        assert held.dirs == [str(own), str(service)]
        for d in held.dirs:
            p, said = child(d)
            p.wait(10)
            assert said == "busy"


def test_the_same_windows_port_has_one_lock():
    assert lease.canonical_port("\\\\.\\com7") == lease.canonical_port(" COM7 ") == "COM7"
