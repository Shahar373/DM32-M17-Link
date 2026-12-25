# SPDX-License-Identifier: MIT
"""windows/STUDIO_FP31.bat goes through the central launcher, which starts the FP3.1 Studio."""
import importlib.util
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


def test_update_command_says_when_the_updater_is_absent_or_incomplete(monkeypatch, capsys, tmp_path):
    spec = importlib.util.spec_from_file_location("m17link_apps_update", ROOT / "tools" / "apps" / "m17link_apps.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    ran = []
    monkeypatch.setattr(tool.subprocess, "run", lambda *a, **kw: ran.append((a[0], kw.get("env"))) or type("R", (), {"returncode": 0})())
    monkeypatch.setattr(tool, "ROOT", str(tmp_path))                       # a copy without the updater folder
    assert tool.cmd_update(None) == 2 and "not part of this copy" in capsys.readouterr().out and not ran
    (tmp_path / "updater" / "m17link_updater").mkdir(parents=True)
    (tmp_path / "updater" / "m17link_updater" / "__main__.py").write_text("")
    monkeypatch.setattr(tool, "importable", lambda m: m != "serial")
    assert tool.cmd_update(None) == 2 and "serial" in capsys.readouterr().out and not ran
    monkeypatch.setattr(tool, "importable", lambda m: True)
    monkeypatch.delenv("M17LINK_RF_TOOL", raising=False)
    assert tool.cmd_update(None) == 0 and "a8941a69" in capsys.readouterr().out
    assert ran[0][0][1:] == ["-m", "m17link_updater", "gui"]
    assert str(tmp_path / "updater") in ran[0][1]["PYTHONPATH"]
