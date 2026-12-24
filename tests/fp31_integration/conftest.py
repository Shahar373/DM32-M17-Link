# SPDX-License-Identifier: MIT
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for p in ("host/sdk/python", "gateway/vgw", "gateway"):
    sys.path.insert(0, str(ROOT / p))
sys.path.insert(0, str(HERE))
import rig  # noqa: E402


@pytest.fixture
def cable():
    c = rig.Cable()
    yield c
    c.close()


@pytest.fixture
def dirs(tmp_path):
    out = (tmp_path / "run", tmp_path / "phase10")
    for d in out:
        d.mkdir()
    return out


@pytest.fixture
def program(cable, dirs):
    """Start a participant; whatever is left at the end is killed."""
    all_ = []

    def start(name, extra=None):
        all_.append(rig.Program(name, cable.port, dirs, extra))
        return all_[-1]
    yield start
    for p in all_:
        p.kill()


@pytest.fixture
def gateway(cable, dirs, tmp_path):
    g = rig.Gateway(tmp_path, cable.connect_radio(), dirs)
    yield g
    g.stop()
