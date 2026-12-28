# SPDX-License-Identifier: MIT
"""The laboratory's ZIP: made from these sources, and complete without this repository"""
import os
import subprocess
import sys
import zipfile
from pathlib import Path

LAB = Path(__file__).resolve().parents[1] / "windows-lab"


def test_zip_is_what_the_sources_give():
    r = subprocess.run([sys.executable, str(LAB / "make_package.py"), "--check"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_alone_on_a_computer(tmp_path):
    with zipfile.ZipFile(LAB / "LRD-LAB.zip") as z:
        z.extractall(tmp_path)
    d = tmp_path / "LRD-LAB"
    for n in ("START_LAB.bat", "CHECK_RECORDING.bat"):
        b = (d / n).read_bytes()
        assert b.count(b"\n") == b.count(b"\r\n") and b.isascii()
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    r = subprocess.run([sys.executable, "app/lab.py", "check"], cwd=d, env=env, capture_output=True, text=True)
    assert r.returncode == 0 and "Ready." in r.stdout, r.stdout + r.stderr
    (d / "configs" / "dm32.json").write_text("{}")
    r = subprocess.run([sys.executable, "app/lab.py", "check"], cwd=d, env=env, capture_output=True, text=True)
    assert r.returncode == 1 and "configs/dm32.json" in r.stdout


def test_nothing_that_opens_a_device_or_a_connection():
    with zipfile.ZipFile(LAB / "LRD-LAB.zip") as z:
        code = "".join(z.read(n).decode() for n in z.namelist() if n.endswith(".py"))
    for w in ("import serial", "import usb", "SoapySDR", "import requests", "urllib.request", "import socket"):
        assert w not in code
