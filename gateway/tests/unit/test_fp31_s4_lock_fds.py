# SPDX-License-Identifier: MIT
"""SIMULATION (no port is opened). hold_port names its locks' descriptors, so that a client process given them keeps
the locks as long as it lives (S8-55)."""
from __future__ import annotations

import os
import signal
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

from m17link import devlock

pytestmark = pytest.mark.skipif(os.name != "posix", reason="pass_fds")
SDK = str(Path(__file__).parents[3] / "host" / "sdk" / "python")
TOOL = textwrap.dedent("""
    import subprocess, sys, time
    from m17link import lease
    with lease.hold_port("/dev/ttyS8X55", "diagnostic", "t", run_dir=sys.argv[1], extra_lock_dirs=(sys.argv[2],)) as lock:
        client = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], pass_fds=lock.fds)
        print(client.pid, len(lock.fds), flush=True)
        time.sleep(60)
""")


def test_a_client_that_was_given_the_descriptors_keeps_every_lock(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    b.mkdir()
    tool = subprocess.Popen([sys.executable, "-c", TOOL, str(a), str(b)], env=dict(os.environ, PYTHONPATH=SDK),
                            stdout=subprocess.PIPE, text=True)
    client, count = map(int, tool.stdout.readline().split())
    paths = [devlock.lock_path(str(d), "ttyS8X55") for d in (a, b)]
    try:
        assert count == 2
        tool.kill()
        tool.wait()
        assert all(devlock.holder(p) for p in paths), "the client writes without a lock"
    finally:
        os.kill(client, signal.SIGKILL)
    end = time.monotonic() + 5
    while any(devlock.holder(p) for p in paths) and time.monotonic() < end:
        time.sleep(0.05)
    assert not any(devlock.holder(p) for p in paths)
