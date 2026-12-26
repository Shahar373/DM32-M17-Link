# SPDX-License-Identifier: MIT
"""SIMULATION (a pty, real second processes, never a radio). Two programs do not get one port where the lock file
misses it: another folder, another name, a deleted lock file (S8-32)."""
from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

pytest.importorskip("serial")
from m17link import devlock  # noqa: E402

pytestmark = pytest.mark.skipif(os.name != "posix", reason="a pty and flock")
SDK = str(Path(__file__).parents[3] / "host" / "sdk" / "python")
PROGRAM = textwrap.dedent("""
    import sys
    from m17link import portlock
    portlock.GATEWAY_LOCK_DIRS = ()                     # this computer's own gateways do not take part
    from m17link.transport import SerialTransport
    t = SerialTransport(sys.argv[1])
    try:
        t.open()
    except OSError as e:
        print("REFUSED", e, flush=True)
        sys.exit(0)
    print("HELD", flush=True)
    sys.stdin.read()
""")


@pytest.fixture
def cable():
    import pty
    import tty
    m, s = pty.openpty()
    tty.setraw(s)
    yield os.ttyname(s)
    os.close(m)
    os.close(s)


@pytest.fixture
def program():
    started = []

    def start(port, run_dir):
        env = dict(os.environ, M17LINK_RUN_DIR=str(run_dir), PYTHONPATH=SDK)
        p = subprocess.Popen([sys.executable, "-c", PROGRAM, str(port)], env=env, stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, text=True)
        started.append(p)
        return p.stdout.readline().split()[0]

    yield start
    for p in started:
        p.kill()
        p.wait()


def test_two_lock_folders(cable, program, tmp_path):
    assert program(cable, tmp_path / "a") == "HELD"
    assert program(cable, tmp_path / "b") == "REFUSED"


def test_a_link_outside_dev(cable, program, tmp_path):
    os.symlink(cable, tmp_path / "radio")
    assert devlock.key_for(str(tmp_path / "radio")) == devlock.key_for(cable)
    assert program(cable, tmp_path / "run") == "HELD"
    assert program(tmp_path / "radio", tmp_path / "run") == "REFUSED"


def test_the_lock_file_deleted_under_its_holder(cable, program, tmp_path):
    assert program(cable, tmp_path / "run") == "HELD"
    for f in (tmp_path / "run").glob("*.lock"):
        f.unlink()
    assert program(cable, tmp_path / "run") == "REFUSED"


def test_a_folder_made_only_later(cable, program, tmp_path):
    assert program(cable, tmp_path / "first") == "HELD"
    (tmp_path / "later").mkdir()
    assert program(cable, tmp_path / "later") == "REFUSED"


def test_a_lock_on_a_file_that_is_gone_is_not_a_lock(tmp_path, monkeypatch):
    """The file is deleted between opening it and locking it: the lock taken is on nothing, so it is taken again."""
    real, once = devlock._lock, []

    def lock_after_it_is_gone(fd, shared=False):
        if not once:
            once.append(1)
            os.unlink(devlock.lock_path(str(tmp_path), "k"))
        real(fd, shared)

    monkeypatch.setattr(devlock, "_lock", lock_after_it_is_gone)
    lk = devlock.DeviceLock(str(tmp_path), "k", "one").acquire()
    try:
        assert os.fstat(lk.fd).st_ino == os.stat(lk.path).st_ino
    finally:
        lk.release()
