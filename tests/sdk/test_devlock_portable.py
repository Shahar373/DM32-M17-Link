# SPDX-License-Identifier: MIT
"""Phase 16.2 (K16): the shared device lock on every platform. On Linux it exercises flock; on the Windows CI runner
(job windows-apps) the msvcrt byte lock. Nothing here opens a device: the keys are names only."""
import os
import subprocess
import sys
import time

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SDK = os.path.join(ROOT, "host", "sdk", "python")
if SDK not in sys.path:
    sys.path.insert(0, SDK)

from m17link import devlock as L  # noqa: E402

CHILD = r"""
import sys
sys.path.insert(0, sys.argv[1])
from m17link import devlock as L
lk = L.DeviceLock(sys.argv[2], sys.argv[3], "child-owner").acquire()
print("held", flush=True)
sys.stdin.readline()          # hold until the parent closes stdin or kills us
"""


def _child(run_dir, key):
    p = subprocess.Popen([sys.executable, "-c", CHILD, SDK, run_dir, key], stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, text=True)
    assert p.stdout.readline().strip() == "held"
    return p


@pytest.fixture(params=["plain", "with space", "נתונים M17"])
def run_dir(tmp_path, request):
    d = tmp_path / request.param / "run"
    return str(d)


def test_exclusive_in_one_process_and_owner_record(run_dir):
    a = L.DeviceLock(run_dir, "sdrconnect-127.0.0.1-5454", "first").acquire()
    try:
        with pytest.raises(L.DeviceBusy) as e:
            L.DeviceLock(run_dir, "sdrconnect-127.0.0.1-5454", "second").acquire()
        assert f"{os.getpid()} first" in str(e.value)
        with open(a.path, "rb") as f:
            raw = f.read()
        assert raw == f"{os.getpid()} first\n".encode()          # no CR LF on Windows
    finally:
        a.release()
    b = L.DeviceLock(run_dir, "sdrconnect-127.0.0.1-5454", "second").acquire()
    b.release()


def test_other_process_holds_then_dies(run_dir):
    key = "soapy-driver_sdrplay"
    p = _child(run_dir, key)
    try:
        with pytest.raises(L.DeviceBusy) as e:
            L.DeviceLock(run_dir, key, "parent").acquire()
        assert f"{p.pid} child-owner" in str(e.value)
        h = L.holder(L.lock_path(run_dir, key))
        assert h and h["pid"] == p.pid and h["owner"] == "child-owner"
        assert [x["key"] for x in L.held_locks([run_dir])] == [key]
    finally:
        p.kill()
        p.wait()
    lk = L.DeviceLock(run_dir, key, "parent").acquire(wait_s=10)   # the OS released the dead owner's lock
    try:
        assert L.holder(lk.path)["pid"] in (os.getpid(), None)   # a process does not see its own lock as busy
    finally:
        lk.release()
    assert L.holder(L.lock_path(run_dir, key)) is None


def test_clean_release_lets_another_process_in(run_dir):
    key = "ttyACM0"
    p = _child(run_dir, key)
    p.stdin.close()                  # the child exits normally
    p.wait(15)
    L.DeviceLock(run_dir, key, "next").acquire(wait_s=10).release()


def test_wait_gives_up_with_the_holder(run_dir):
    key = "busy"
    p = _child(run_dir, key)
    try:
        t0 = time.monotonic()
        with pytest.raises(L.DeviceBusy):
            L.DeviceLock(run_dir, key, "parent").acquire(wait_s=0.5)
        assert 0.4 <= time.monotonic() - t0 < 5
    finally:
        p.kill()
        p.wait()


def test_keys_are_file_name_safe():
    k = L.key_for("sdrconnect", host="pc name", port=5454, name="RSP1B \\ דגם")
    assert all(c.isalnum() or c in "_.-" for c in k) and k.startswith("sdrconnect-pc_name-5454-")
    assert L.key_for("soapy", args="driver=sdrplay,serial=1234") == "soapy-driver_sdrplay_serial_1234"


def test_default_run_dir_unicode_home(monkeypatch, tmp_path):
    monkeypatch.setenv("M17LINK_RUN_DIR", str(tmp_path / "שחר" / "run"))
    d = L.default_run_dir()
    lk = L.DeviceLock(d, "x", "o").acquire()
    lk.release()
    assert os.path.isdir(d)
