# SPDX-License-Identifier: MIT
"""HOST. What this prototype must not touch: firmware profiles, the DATA ONLY receiver, real radios, and its own documents' numbers."""
import re
import subprocess
import sys

from conftest import ROOT
from m17link_hd import rawif

BUILD = (ROOT / "firmware/scripts/build_profiles.sh").read_text()


def test_the_data_only_receiver_is_enabled_nowhere_new():
    """Profiles that switch it on were there before HD DATA; the current FP2 image switches it off."""
    on = re.findall(r"^\t([\w-]+)\)[^\n]*CONFIG_M17LINK_DATAONLY=y(?!/)", BUILD, re.M)
    assert sorted(on) == ["m17link-preview-rc21", "m17link-preview-reliable-dataonly"]
    assert re.search(r"m17link-preview-rc2-fp2\)[^\n]*DATAONLY=y/CONFIG_M17LINK_DATAONLY=n/", BUILD)
    assert "#define M17L_DATAONLY 0" in (ROOT / "firmware/apps/m17l_aplmin.h").read_text()


def test_no_firmware_file_knows_hd_data():
    for f in (ROOT / "firmware").rglob("*"):
        if "_work" in f.parts or not f.is_file() or f.suffix not in (".c", ".h", ".sh", ".py", ".patch", ".mk", ".txt", ".json", ""):
            continue
        assert not re.search(rb"hdmin|HD_RAW|HDRAW|m17link_hd", f.read_bytes()), f


def test_real_transmission_needs_a_code_change():
    src = (ROOT / "hddata/m17link_hd/rawif.py").read_text()
    assert src.count("HOST_RADIO_TX_ENABLED = False") == 1 and rawif.HOST_RADIO_TX_ENABLED is False
    assert not re.search(r"environ|getenv", src)


def test_demo_runs():
    env = {"PYTHONPATH": f"{ROOT / 'hddata'}:{ROOT / 'host/sdk/python'}", "PATH": "/usr/bin:/bin", "PYTHONIOENCODING": "utf-8"}
    r = subprocess.run([sys.executable, "-m", "m17link_hd", "--link", "weak"], env=env, capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0 and "DELIVERED" in r.stdout and "received whole: True" in r.stdout, r.stderr


def test_the_comparison_tables_are_the_result_files():
    r = subprocess.run([sys.executable, str(ROOT / "hddata/bench/tables.py")], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
