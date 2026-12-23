# SPDX-License-Identifier: MIT
import os
import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
KITDIR = ROOT / "tools" / "fp3-kit"
sys.path.insert(0, str(KITDIR))
RF = pathlib.Path(os.environ.get("M17LINK_FW_TREE", ROOT / "firmware/_work/pr"))
NEED = ("56417e3ea1660122d5911e94bd4f761efbc46b74", "a8941a69a2bf0f6846bae4a0739b6e55ff9772f4")
HAVE = (RF / ".git").exists() and all(subprocess.run(["git", "-C", str(RF), "cat-file", "-e", c + "^{commit}"], capture_output=True).returncode == 0 for c in NEED)


@pytest.fixture(scope="session")
def rf():
    if not HAVE:
        pytest.skip("RadioFoundry at both pinned revisions is not here (firmware/scripts/fetch_radiofoundry.sh)")
    return RF


@pytest.fixture(scope="session")
def kit_zip(rf, tmp_path_factory):
    return make("rx-only", rf, tmp_path_factory)


@pytest.fixture(scope="session")
def trx_zip(rf, tmp_path_factory):
    return make("bidirectional", rf, tmp_path_factory)


def make(kind, rf, tmp_path_factory):
    z = tmp_path_factory.mktemp("zip") / f"{kind}.zip"
    r = subprocess.run([sys.executable, str(KITDIR / "make_fp3_kit.py"), kind, "--fixture", "--rf-repo", str(rf), "--out", str(z)], capture_output=True, encoding="utf-8", errors="replace")
    assert r.returncode == 0, r.stdout + r.stderr
    return z
