# SPDX-License-Identifier: MIT
"""Phase 19A messenger view model (firmware/apps/m17l_conv.c): runs the C host tests through make. HOST only."""
import os
import pathlib
import shutil
import subprocess

import pytest

HERE = pathlib.Path(__file__).resolve().parent


def test_m17l_conv_host():
    if shutil.which("make") is None or shutil.which("cc") is None:
        if os.environ.get("M17LINK_REQUIRE_SIM") == "1":
            pytest.fail("M17LINK_REQUIRE_SIM=1: needs make and a C compiler")
        pytest.skip("needs make and a C compiler")
    r = subprocess.run(["make", "-s", "-C", str(HERE), "run"], capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-3000:]
    lines = [l for l in r.stdout.splitlines() if l.startswith("m17l_conv:")]
    assert len(lines) == 3 and all(l.endswith(" 0 failed") for l in lines), r.stdout
