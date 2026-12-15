# SPDX-License-Identifier: MIT
"""Phase 19A screens in RadioFoundry's host simulator (SIMULATION): the assertion flows of
tools/messenger-simulator/messenger_sim.py, in English and Hebrew. Each flow also checks that no UI action sent a
packet (expect:m17a_sends equals the sends of the flow's own setup) and that the layout check finds nothing.
Skipped when no RadioFoundry tree with overlay 0900 is present (M17LINK_FW_TREE, default firmware/_work/pr), unless
M17LINK_REQUIRE_SIM=1, which makes that a failure (CI)."""
import os
import pathlib
import shutil
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
TREE = pathlib.Path(os.environ.get("M17LINK_FW_TREE", ROOT / "firmware" / "_work" / "pr"))
SIM = TREE / "tests" / "host" / "sim" / "m17l_apps_sim.c"


def _tree_ready() -> bool:
    return SIM.exists() and "m17a_chats_expect" in SIM.read_text(errors="replace")


# Phase 16.4: CI sets M17LINK_REQUIRE_SIM=1, so a missing tree or tool is a failure there, never a silent skip
REQUIRE = os.environ.get("M17LINK_REQUIRE_SIM") == "1"


def test_phase19a_ui_flows():
    if shutil.which("make") is None or not _tree_ready():
        why = f"needs make and a RadioFoundry tree with overlay 0900 at {TREE} (firmware/scripts/build_profiles.sh --prepare)"
        if REQUIRE:
            pytest.fail("M17LINK_REQUIRE_SIM=1: " + why)
        pytest.skip(why)
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "messenger-simulator" / "messenger_sim.py"),
                        "--tree", str(TREE), "flows"], capture_output=True, text=True, errors="replace", timeout=1800)
    assert r.returncode == 0, r.stdout[-4000:] + r.stderr[-2000:]
    assert r.stdout.strip().endswith("# flows: 0 failed"), r.stdout[-2000:]
    passed = [l for l in r.stdout.splitlines() if l.startswith("PASS")]
    assert len(passed) >= 80, f"only {len(passed)} flows ran"
