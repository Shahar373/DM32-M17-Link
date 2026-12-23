# SPDX-License-Identifier: MIT
"""Runs fp3_gw_scenarios.py against a reviewed worktree and keeps each result for the session. The native library comes from
M17LINK_LIB, else the worktree's own build/, else it is built once in a temporary directory (never inside the worktree)."""
import functools
import glob
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

import pytest

HERE = pathlib.Path(__file__).resolve().parent


@functools.lru_cache(None)
def native_lib(tree: str) -> str:
    env = os.environ.get("M17LINK_LIB")
    if env and os.path.exists(env):
        return env
    for p in glob.glob(f"{tree}/build/**/libm17link.so", recursive=True):
        return p
    if not shutil.which("cmake"):
        pytest.skip("no libm17link.so (set M17LINK_LIB) and no cmake")
    b = tempfile.mkdtemp(prefix="fp3gw-lib-")
    for c in (["cmake", "-S", tree, "-B", b, "-DCMAKE_BUILD_TYPE=Release"],
              ["cmake", "--build", b, "--target", "m17link_core"]):
        subprocess.run(c, check=True, capture_output=True, timeout=300)
    return glob.glob(f"{b}/**/libm17link.so", recursive=True)[0]


@functools.lru_cache(None)
def scenario(tree: str, name: str, config: str = "") -> dict:
    """{"ok": True, ...result} or {"ok": False, "log": ...}; never raises, so a broken harness cannot pass as a finding:
    test_scenario_ran (unmarked) fails for it."""
    with tempfile.TemporaryDirectory(prefix="fp3gw-") as tmp:
        if config:
            pathlib.Path(tmp, "c.toml").write_text(config)
        env = {**os.environ, "M17LINK_LIB": native_lib(tree), "PYTHONDONTWRITEBYTECODE": "1"}
        r = subprocess.run([sys.executable, str(HERE / "fp3_gw_scenarios.py"), tree, tmp, name], capture_output=True,
                           text=True, timeout=120, env=env, cwd=tmp)
    lines = [x for x in r.stdout.splitlines() if x.startswith("RESULT ")]
    if r.returncode or not lines:
        return {"ok": False, "log": (r.stdout + r.stderr)[-3000:]}
    return {"ok": True, **json.loads(lines[-1][7:])}
