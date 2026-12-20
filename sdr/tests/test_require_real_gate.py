# SPDX-License-Identifier: MIT
"""The composite integration environment must not be able to pass by silently skipping the real-implementation tests
(``M17LINK_REQUIRE_REAL=1``). This test runs pytest in a subprocess on the real-Gateway module without the checkout path."""
import os
import pathlib
import subprocess
import sys

MOD = pathlib.Path(__file__).parent / "offline_integration" / "test_gateway_vgw_real.py"
ROOT = pathlib.Path(__file__).resolve().parents[2]


def run(env_extra):
    env = {k: v for k, v in os.environ.items() if k not in ("M17LINK_VGW_DIR", "M17LINK_REQUIRE_REAL")} | env_extra
    return subprocess.run([sys.executable, "-m", "pytest", "-q", "-rs", "-p", "no:cacheprovider", str(MOD)], cwd=ROOT, env=env,
                          capture_output=True, text=True, timeout=100)


def test_without_the_gateway_checkout_the_default_skips_visibly():
    r = run({})
    assert r.returncode == 5 and "skipped" in r.stdout and "M17LINK_VGW_DIR" in r.stdout   # 5: nothing ran (visible, not green)


def test_with_require_real_a_missing_gateway_checkout_is_a_failure_not_a_skip():
    r = run({"M17LINK_REQUIRE_REAL": "1"})
    assert r.returncode != 0 and "M17LINK_REQUIRE_REAL=1" in (r.stdout + r.stderr)
    assert "passed" not in r.stdout
