# SPDX-License-Identifier: MIT
"""[REAL Gateway code, read only] The system-QA command ``sdr/corpus/compare_backends.py`` as a test: the SDR path and the Gateway's
DM32 host path must give the same Gateway frame for the same corpus case, except for the listed, explained differences.
Skipped without M17LINK_VGW_DIR; a FAILURE with M17LINK_REQUIRE_REAL=1. SYNTHETIC / SIMULATION."""
import os
import pathlib
import subprocess
import sys

from .test_gateway_vgw_real import GW  # noqa: F401  (applies the skip / require-real rule of this folder)

SCRIPT = pathlib.Path(__file__).resolve().parents[2] / "corpus" / "compare_backends.py"


def test_sdr_and_dm32_host_path_agree_on_the_corpus():
    r = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True, env=os.environ.copy(), timeout=300)
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-1500:]
    assert "OK: 19 cases" in r.stdout
