# SPDX-License-Identifier: MIT
"""Builds the reviewed C sources into the session's temporary folder (never into the worktree)."""
import ctypes
import subprocess

import pytest

WARN = ["-std=gnu11", "-O1", "-g", "-Wall", "-Wno-unused-parameter"]


@pytest.fixture(scope="session")
def cc(tmp_path_factory):
    out = tmp_path_factory.mktemp("fw_host")

    def build(name, sources, includes, defines=(), shared=True, sanitize=False, cxx="gcc"):
        dst = out / (name + (".so" if shared else ""))
        cmd = [cxx, *WARN, *(["-shared", "-fPIC"] if shared else []),
               *(["-fsanitize=address,undefined", "-fno-sanitize-recover=all"] if sanitize else []),
               *[f"-D{d}" for d in defines], *[f"-I{i}" for i in includes], *map(str, sources), "-lm", "-o", str(dst)]
        r = subprocess.run(cmd, capture_output=True, text=True)
        assert r.returncode == 0, r.stderr[-4000:]
        return ctypes.CDLL(str(dst)) if shared else dst
    return build


def run(exe, *args, timeout=60):
    return subprocess.run([str(exe), *map(str, args)], capture_output=True, text=True, timeout=timeout)
