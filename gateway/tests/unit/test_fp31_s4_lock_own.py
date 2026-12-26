# SPDX-License-Identifier: MIT
"""SIMULATION. A process knows the locks it holds from its own table, never from what a lock file says (S8-34)."""
from __future__ import annotations

import os
import signal
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from m17link import devlock, portlock

pytestmark = pytest.mark.skipif(os.name != "posix", reason="SIGSTOP")
SDK = str(Path(__file__).parents[3] / "host" / "sdk" / "python")
PORT = "/dev/ttyS8X34"
# takes the lock and stops between flock() and writing its record: the file still names whoever had it before
OTHER = textwrap.dedent("""
    import os, signal, sys
    from m17link import devlock as d
    write = d._write
    def stopped(fd, text):
        os.kill(os.getpid(), signal.SIGSTOP)
        write(fd, text)
    d._write = stopped
    d.DeviceLock(sys.argv[1], d.key_for(sys.argv[2]), "m17link-updater").acquire()
    print("HELD", flush=True)
    sys.stdin.read()
""")


def test_a_stale_record_of_ours_is_not_our_lock(tmp_path, monkeypatch):
    monkeypatch.setenv("M17LINK_RUN_DIR", str(tmp_path))
    monkeypatch.setattr(portlock, "GATEWAY_LOCK_DIRS", ())
    portlock.give_port(portlock.take_port(PORT))               # the file now holds this process's record
    p = subprocess.Popen([sys.executable, "-c", OTHER, str(tmp_path), PORT], env=dict(os.environ, PYTHONPATH=SDK),
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        os.waitpid(p.pid, os.WUNTRACED)
        with pytest.raises(portlock.LockUnavailable):
            portlock.take_port(PORT)
    finally:
        p.send_signal(signal.SIGCONT)
        p.kill()
        p.wait()


def test_a_lock_taken_by_hand_is_still_ours(tmp_path, monkeypatch):
    """hold_port, a lease: the port opens in the process that holds it."""
    monkeypatch.setenv("M17LINK_RUN_DIR", str(tmp_path))
    monkeypatch.setattr(portlock, "GATEWAY_LOCK_DIRS", ())
    lk = devlock.DeviceLock(str(tmp_path), devlock.key_for(PORT), "m17link-updater").acquire()
    try:
        portlock.give_port(portlock.take_port(PORT))
        assert lk.fd is not None
    finally:
        lk.release()
    held = portlock.take_port(PORT)                            # released: it is taken anew
    assert held
    portlock.give_port(held)
