# SPDX-License-Identifier: MIT
"""Phase 18A: builds research/storage (host, SIMULATION) and runs its C tests through ctest."""
import os
import shutil
import subprocess

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


@pytest.mark.skipif(shutil.which("cmake") is None or shutil.which("ctest") is None, reason="cmake not installed")
def test_storage_c_suite(tmp_path):
    b = tmp_path / "build"
    subprocess.run(["cmake", "-S", os.path.join(ROOT, "research", "storage"), "-B", str(b),
                    "-DCMAKE_BUILD_TYPE=Release"], check=True, capture_output=True)
    subprocess.run(["cmake", "--build", str(b), "-j4"], check=True, capture_output=True)
    r = subprocess.run(["ctest", "--output-on-failure"], cwd=str(b), capture_output=True, text=True)
    assert r.returncode == 0, r.stdout[-4000:] + r.stderr[-2000:]
    assert "100% tests passed" in r.stdout
