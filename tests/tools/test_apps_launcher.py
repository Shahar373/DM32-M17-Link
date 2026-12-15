"""Phase 16.2F: the application launcher (tools/apps/m17link_apps.py) and its Windows .bat files.
HOST/SIMULATION only: the services run as offline demos on 127.0.0.1."""
import json
import os
import re
import subprocess
import sys

import pytest

import importlib.util

# the services need FastAPI and uvicorn: installed in the apps and windows-apps jobs, not in the C-focused linux job
SERVICES_INSTALLED = all(importlib.util.find_spec(m) for m in ("fastapi", "uvicorn"))
needs_services = pytest.mark.skipif(not SERVICES_INSTALLED, reason="FastAPI/uvicorn not installed (apps jobs run this)")

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
TOOL = os.path.join(ROOT, "tools", "apps", "m17link_apps.py")
WIN = os.path.join(ROOT, "windows")


@pytest.fixture(params=["plain", "with space", "נתונים M17"])
def data_env(request, tmp_path):
    d = tmp_path / request.param
    env = dict(os.environ, M17LINK_DATA=str(d), M17LINK_NO_VENV="1", PYTHONUTF8="1")
    env.pop("M17LINK_STUDIO_DATA", None)
    env.pop("M17LINK_VENV", None)
    return d, env


def run(env, *args, timeout=180):
    return subprocess.run([sys.executable, TOOL, *args], env=env, capture_output=True, text=True,
                          encoding="utf-8", timeout=timeout)


def test_verify_json_reports_every_check(data_env):
    d, env = data_env
    r = run(env, "verify", "--json", "--no-ports")
    items = json.loads(r.stdout)
    names = {c["check"] for c in items}
    assert {"Python version", "64-bit Python", "Data folder writable", "Virtual environment",
            "Service packages (FastAPI, uvicorn, websockets)", "Receive-only defaults"} <= names
    assert next(c for c in items if c["check"] == "Data folder writable")["level"] == "OK"
    assert r.returncode == (1 if any(c["level"] == "FAIL" for c in items) else 0)
    assert d.is_dir()


def test_install_dry_run_uses_an_isolated_venv_under_the_data_folder(data_env):
    d, env = data_env
    r = run(env, "install", "--dry-run")
    assert r.returncode == 0, r.stdout + r.stderr
    assert str(d / "venv-apps") in r.stdout
    assert "-m venv" in r.stdout and "PySide6" in r.stdout
    assert "--user" not in r.stdout and "sudo" not in r.stdout
    assert not (d / "venv-apps").exists()


def test_install_offline_from_wheels_folder(data_env, tmp_path):
    _, env = data_env
    r = run(env, "install", "--dry-run", "--no-studio", "--wheels", str(tmp_path / "wheels"))
    assert "--no-index" in r.stdout and "PySide6" not in r.stdout


@needs_services
def test_headless_simulation_starts_checks_and_stops(data_env):
    d, env = data_env
    r = run(env, "simulation", "--headless", "--check", "--timeout", "120")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "RESULT: PASS" in r.stdout and "SIMULATION" in r.stdout
    owners = list((d / "Studio" / "run").glob("*.owner.json"))
    assert owners == []                                        # stopped cleanly: no owner records left


def test_support_report_and_folders(data_env):
    d, env = data_env
    r = run(env, "support-report")
    assert r.returncode == 0, r.stderr
    assert list((d / "Studio" / "reports").glob("*.zip"))
    r = run(env, "logs", "--print-only")
    assert r.stdout.strip() == str(d / "Studio" / "logs")
    r = run(env, "data", "--print-only")
    assert r.stdout.strip() == str(d)


def test_windows_launchers_are_crlf_and_call_real_commands():
    tool = open(TOOL, encoding="utf-8").read()
    bats = [f for f in os.listdir(WIN) if f.endswith(".bat")]
    assert {"VERIFY.bat", "INSTALL.bat", "STUDIO.bat", "SIMULATION.bat", "STATION_MAP.bat", "HOME_STATION.bat",
            "DIAGNOSTICS.bat", "RUN_TESTS.bat", "OPEN_DATA.bat", "OPEN_LOGS.bat", "SUPPORT_REPORT.bat",
            "_m17apps_env.bat"} <= set(bats)
    for f in bats:
        raw = open(os.path.join(WIN, f), "rb").read()
        assert b"\r\n" in raw and b"\n" not in raw.replace(b"\r\n", b""), f"{f}: CRLF line ends"
        text = raw.decode("ascii")                               # cmd.exe reads .bat files in the OEM code page
        assert "runas" not in text.lower() and "COM" not in re.sub(r"rem .*", "", text)
        m = re.search(r'm17link_apps\.py" ([a-z\-]+)', text)
        if f != "_m17apps_env.bat":
            assert m and f'"{m.group(1)}"' in tool, f
            assert '"%M17_ROOT%tools\\apps\\m17link_apps.py"' in text   # quoted: paths with spaces
