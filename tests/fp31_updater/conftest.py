# SPDX-License-Identifier: MIT
"""The updater against the pinned flasher's own simulated radio (SIMULATION). Needs a RadioFoundry checkout at
tool_pin.json's commit: M17LINK_RF_TOOL, or firmware/_work/pr when it holds that revision."""
import os
import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
for p in (ROOT / "updater", ROOT / "host" / "sdk" / "python"):
    sys.path.insert(0, str(p))

from m17link_updater import tool as tool_mod        # noqa: E402


def _checkout(tmp):
    given = os.environ.get("M17LINK_RF_TOOL")
    if given:
        return given
    repo = ROOT / "firmware" / "_work" / "pr"
    pin = tool_mod.load_pin()
    if not (repo / ".git").exists():
        return None
    for name in pin["files"]:
        r = subprocess.run(["git", "-C", str(repo), "show", f"{pin['commit']}:{name}"], capture_output=True)
        if r.returncode:
            return None
        p = tmp.joinpath(*name.split("/"))
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(r.stdout)
    return str(tmp)


@pytest.fixture(scope="session")
def rf_root(tmp_path_factory):
    root = _checkout(tmp_path_factory.mktemp("rf"))
    if not root:
        pytest.skip("no RadioFoundry checkout at the pinned revision (set M17LINK_RF_TOOL)")
    return root
