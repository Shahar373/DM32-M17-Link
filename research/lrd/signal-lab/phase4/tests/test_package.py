# SPDX-License-Identifier: MIT
"""The laboratory's ZIP: made from these sources, complete without this repository, and without anything for the air"""
import os
import subprocess
import sys
import zipfile
from pathlib import Path

LAB = Path(__file__).resolve().parents[1] / "windows-lab"
ZIP = LAB / "LRD-LAB-4.zip"


def test_zip_is_what_the_sources_give():
    r = subprocess.run([sys.executable, str(LAB / "make_package.py"), "--check"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_alone_on_a_computer(tmp_path):
    with zipfile.ZipFile(ZIP) as z:
        z.extractall(tmp_path)
    d = tmp_path / "LRD-LAB"
    for p in d.glob("*.bat"):
        b = p.read_bytes()
        assert b.count(b"\n") == b.count(b"\r\n") and b.isascii(), p.name
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}

    def run(*a):
        r = subprocess.run([sys.executable, *a], cwd=d, env=env, capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr
    code, out = run("app/lab.py", "check")
    assert code == 0 and "Ready." in out, out
    before, after = (f"docs/load-example-SYNTHETIC-{x}.txt" for x in ("before", "after"))
    code, out = run("app/lrd_times.py", before, after)
    assert code == 0 and "18.75" in out, out                # 3 ms and 3 ms in every block of 32
    assert run("app/lrd_times.py", after, before)[0] == 1
    (d / "app/lrd_times.py").write_text("")
    code, out = run("app/lab.py", "check")
    assert code == 1 and "app/lrd_times.py" in out


def test_nothing_for_a_device_a_connection_or_a_radio():
    with zipfile.ZipFile(ZIP) as z:
        names = z.namelist()
        code = "".join(z.read(n).decode() for n in names if n.endswith(".py"))
    for w in ("import serial", "import usb", "SoapySDR", "import requests", "urllib.request", "import socket"):
        assert w not in code
    assert not [n for n in names if n.lower().endswith((".bin", ".elf", ".hex", ".dfu", ".exe", ".dll", ".patch"))]
