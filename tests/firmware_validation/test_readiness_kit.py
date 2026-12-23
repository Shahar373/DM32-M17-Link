# SPDX-License-Identifier: MIT
"""make_readiness_kit.sh packs only images of the commit that its REVISIONS.txt names (review finding ST-06). HOST: it copies made-up files."""
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "firmware/scripts/make_readiness_kit.sh"
if os.name == "nt" or not shutil.which("sh") or not (ROOT / ".git").exists():
    pytest.skip("a POSIX shell and a git checkout are needed", allow_module_level=True)
PIN = re.search(r"^RF_PR_SHA=(\w{8})", (ROOT / "firmware/upstream.lock").read_text(), re.M)[1]
REPO = "Shahar373/DM32-M17-Link"


def commit_time():
    return subprocess.run(["git", "log", "-1", "--format=%ct"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()


def pack(tmp_path, *profiles, pin=PIN + "-dirty", when=None, repo=REPO, image=None):
    b = tmp_path / "tree/build/m17link-old"
    b.mkdir(parents=True)
    when = when or commit_time()
    (b / "version").write_text(f"{pin}  {when} fork {repo}\n")
    (b / "rfoundry_dm32.bin").write_bytes((image or f"code\0{pin}\0{repo}\0").encode())
    env = dict(os.environ, M17LINK_FW_TREE=str(tmp_path / "tree"), OUT_DIR=str(tmp_path / "out/kit"))
    p = subprocess.run(["sh", str(SCRIPT), *profiles], capture_output=True, text=True, env=env)
    return p.returncode, (tmp_path / "out/kit.zip").exists(), p.stderr


def test_an_image_of_this_commit_is_packed(tmp_path):
    assert pack(tmp_path, "old")[:2] == (0, True)


@pytest.mark.parametrize("wrong", [{"when": "1500000000"}, {"pin": "0123abcd-dirty"}, {"repo": "another/repo"}, {"image": "nothing of ours"}], ids=str)
def test_another_image_is_refused(tmp_path, wrong):
    code, kit, err = pack(tmp_path, "old", **wrong)
    assert code and not kit and "not built from this commit" in err


def test_a_missing_profile_that_was_asked_for_is_an_error(tmp_path):
    code, kit, err = pack(tmp_path, "old", "m17-voice")
    assert code and not kit and "m17-voice was asked for" in err
