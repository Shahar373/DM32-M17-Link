# SPDX-License-Identifier: MIT
"""windows/STUDIO_FP31.bat goes through the central launcher, which starts the FP3.1 Studio."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def test_the_launcher_command_starts_the_demo_and_stops(tmp_path):
    pytest.importorskip("fastapi")
    pytest.importorskip("uvicorn")
    if not (ROOT / "build" / "studio-web" / "index.html").is_file():
        pytest.skip("the screens were not built")
    env = dict(os.environ, M17LINK_DATA=str(tmp_path / "נתונים עם רווח"), M17LINK_NO_VENV="1", PYTHONUTF8="1")
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "apps" / "m17link_apps.py"), "radio-manager", "--demo",
                        "--check"], env=env, capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert r.returncode == 0 and "OK" in r.stdout, r.stdout + r.stderr
