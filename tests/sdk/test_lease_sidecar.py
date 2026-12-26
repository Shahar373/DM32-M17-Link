# SPDX-License-Identifier: MIT
"""m17link.lease (fp31.lease v1): the sidecar describes, the lock decides."""
import json

import os

import pytest

from m17link import lease
from m17link.devlock import DeviceBusy, DeviceLock, key_for


def test_hold_port_locks_describes_and_cleans_up(tmp_path):
    d, port = str(tmp_path), "/dev/ttyFAKE1"
    with lease.hold_port(port, "updater", "firmware update", run_dir=d, generation=7):
        info = lease.read_sidecar(d, key_for(port))
        assert info["owner"] == "updater" and info["generation"] == 7 and info["schema"] == "fp31.lease"
        with pytest.raises(DeviceBusy, match="m17link-updater"):
            DeviceLock(d, key_for(port), "other").acquire()
    assert lease.read_sidecar(d, key_for(port)) is None
    DeviceLock(d, key_for(port), "other").acquire().release()


def test_a_busy_port_is_not_described_by_the_loser(tmp_path):
    d, port = str(tmp_path), "/dev/ttyFAKE1"
    with lease.hold_port(port, "cps", "read", run_dir=d):
        with pytest.raises(DeviceBusy):
            with lease.hold_port(port, "studio", "x", run_dir=d, wait_s=0):
                pass
        assert lease.read_sidecar(d, key_for(port))["owner"] == "cps"


def test_unknown_owner_and_newer_sidecar_are_refused(tmp_path):
    with pytest.raises(ValueError):
        with lease.hold_port("/dev/x", "somebody", "", run_dir=str(tmp_path)):
            pass
    (tmp_path / "m17link-k.lease.json").write_text(json.dumps({"schema": "fp31.lease", "version": 2}))
    assert lease.read_sidecar(str(tmp_path), "k") is None


def test_extra_lock_dirs_are_all_or_nothing(tmp_path):
    """FP3.1 S4-1: a Phase 10 gateway locks in its own directory; a requester must hold that lock too."""
    main, legacy, other = str(tmp_path / "run"), str(tmp_path / "phase10"), str(tmp_path / "third")
    key = key_for("/dev/ttyFAKE1")
    os.mkdir(legacy)                                  # a gateway names directories that are there; none is made up
    os.mkdir(other)
    with lease.hold_port("/dev/ttyFAKE1", "updater", "u", run_dir=main, extra_lock_dirs=[legacy, main, legacy]):
        for d in (main, legacy):
            with pytest.raises(DeviceBusy):
                DeviceLock(d, key, "x").acquire()
    for d in (main, legacy):
        DeviceLock(d, key, "x").acquire().release()
    busy = DeviceLock(other, key, "m17link-gateway").acquire()
    try:
        with pytest.raises(DeviceBusy, match="m17link-gateway"):
            with lease.hold_port("/dev/ttyFAKE1", "cps", "c", run_dir=main, extra_lock_dirs=[legacy, other], wait_s=0):
                pytest.fail("the port must not be given")
        for d in (main, legacy):                      # nothing is left locked after a refusal
            DeviceLock(d, key, "x").acquire().release()
    finally:
        busy.release()
