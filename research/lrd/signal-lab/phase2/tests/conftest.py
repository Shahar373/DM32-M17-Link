# SPDX-License-Identifier: MIT
import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parent / "native")]
S1 = "3accdc3b9ddf9dd413f2d864cfa3db5a7ec9dc2d"             # LRD-S1's branch when LRD-CAPTURE-V1 was published


@pytest.fixture(scope="session")
def s1(tmp_path_factory):
    """S1's capture-v1 folder as it is in the pinned commit, read-only, in a temporary place -> (its lrdcap module, the folder)"""
    git = lambda *a: subprocess.run(["git", "-C", str(HERE), *a], capture_output=True)          # noqa: E731
    top = "research/lrd/hardware/capture-v1/"
    if git("cat-file", "-e", S1).returncode:
        git("fetch", "--quiet", "--depth", "1", "origin", S1)
    r = git("ls-tree", "-r", "--full-tree", "--name-only", S1, top)
    if r.returncode or not r.stdout:
        pytest.skip(f"commit {S1[:12]} of LRD-S1 cannot be reached from here")
    d = tmp_path_factory.mktemp("s1")
    for n in r.stdout.decode().split("\n"):
        if n:
            p = d / n[len(top):]
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(git("show", f"{S1}:{n}").stdout)
    q = importlib.util.spec_from_file_location("s1_lrdcap", d / "lrdcap.py")
    m = importlib.util.module_from_spec(q)
    q.loader.exec_module(m)
    return m, d


@pytest.fixture(scope="session")
def demo(tmp_path_factory):
    from lrdlab import synth
    return synth.make(tmp_path_factory.mktemp("demo"))
