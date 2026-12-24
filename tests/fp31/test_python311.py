# SPDX-License-Identifier: MIT
"""Every Python file can be read by the Python that runs this test. CI runs it with 3.11, the oldest version in use (Raspberry Pi OS 12)."""
import subprocess
import sys
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_every_python_file_compiles():
    names = subprocess.run(["git", "ls-files", "*.py"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.splitlines()
    assert len(names) > 500
    bad = []
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for n in names:
            try:
                compile((ROOT / n).read_bytes(), n, "exec")
            except SyntaxError as e:
                bad.append(f"{n}:{e.lineno}: {e.msg}")
    assert not bad, f"Python {sys.version_info[0]}.{sys.version_info[1]}: {bad}"
